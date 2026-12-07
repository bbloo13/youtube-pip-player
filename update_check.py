"""새 버전 알림 (다른 위젯들의 updateCheck.js 와 같은 동작을 tkinter 로).

켤 때(20초 뒤)와 켜 둔 동안 3시간마다 `git fetch` 로 GitHub 에 새 커밋이 있는지 보고,
있으면 창 아래(모자라면 위)에 앱 디자인 그대로의 작은 팝업을 띄운다. [업데이트]를 누를 때만 받는다.
- 인터넷이 없거나 실패하면 조용히 넘어간다. 로그인 창은 띄우지 않는다.
- [나중에]를 누른 버전은 기억해서 다시 띄우지 않는다(더 새 버전이 오면 다시 뜬다).
- 이 PC에 커밋 안 한 변경이나 올리지 않은 커밋이 있으면 받지 않고 이유만 보여 준다(`git pull --ff-only` 만 쓴다).
- requirements.txt 가 바뀌었으면 pip install 후 다시 시작한다.
"""
import json
import os
import re
import subprocess
import sys
import threading
import tkinter as tk

FIRST_DELAY_MS = 20 * 1000
INTERVAL_MS = 3 * 60 * 60 * 1000
NO_WINDOW = 0x08000000      # 콘솔 창이 깜빡이지 않게


class UpdateCheck:
    def __init__(self, root, repo_dir, state_file, version, theme, make_button, on_restart, app_name=""):
        """theme: bg, border, fg, dim, accent, font, font_b, font_title, font_small
        make_button(parent, text, command, primary) -> 위젯(앱의 단추 모양)
        on_restart(): 받은 뒤 앱을 새로 띄우고 지금 것을 닫는다"""
        self.root, self.repo, self.state_file, self.version = root, repo_dir, state_file, version
        self.t, self.make_button, self.on_restart, self.app_name = theme, make_button, on_restart, app_name
        self.popup = None
        self.busy = False
        self.info = None
        root.after(FIRST_DELAY_MS, self.check)

    # ------------------------------------------------------------ git
    def _git(self, *args, timeout=30):
        env = dict(os.environ, GIT_TERMINAL_PROMPT="0", GCM_INTERACTIVE="never")
        r = subprocess.run(["git", *args], cwd=self.repo, capture_output=True, text=True, encoding="utf-8",
                           errors="replace", timeout=timeout, env=env, creationflags=NO_WINDOW)
        if r.returncode != 0:
            raise RuntimeError((r.stderr or r.stdout).strip()[:200])
        return r.stdout.strip()

    def _state(self):
        try:
            with open(self.state_file, encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            return {}

    def _save_state(self, d):
        try:
            os.makedirs(os.path.dirname(self.state_file), exist_ok=True)
            with open(self.state_file, "w", encoding="utf-8") as f:
                json.dump(d, f)
        except Exception:
            pass

    # ------------------------------------------------------------ 확인
    def check(self):
        self.root.after(INTERVAL_MS, self.check)
        if self.busy or self.popup or not os.path.isdir(os.path.join(self.repo, ".git")):
            return
        threading.Thread(target=self._check_bg, daemon=True).start()

    def _check_bg(self):
        try:
            self._git("fetch", "--quiet", "origin", timeout=60)
            behind = int(self._git("rev-list", "--count", "HEAD..@{u}") or 0)
            if not behind:
                return
            remote = self._git("rev-parse", "@{u}")
            if self._state().get("skipped") == remote:
                return
            m = re.search(r'^VERSION\s*=\s*"([^"]+)"', self._git("show", "@{u}:app.py"), re.M)
            nxt = m.group(1) if m else self._git("log", "-1", "--format=%cs", "@{u}")
            subject = re.sub(r"^v?\d{8}(\.\d+)?:\s*", "", self._git("log", "-1", "--format=%s", "@{u}"))
            self.info = {"remote": remote, "cur": self.version, "next": nxt, "subject": subject}
            self.root.after(0, self._show)
        except Exception:
            pass

    # ------------------------------------------------------------ 팝업
    def _show(self):
        if self.popup or not self.info:
            return
        t, i = self.t, self.info
        d = self.popup = tk.Toplevel(self.root)
        d.overrideredirect(True)
        d.configure(bg=t["bg"])
        try:
            d.attributes("-topmost", bool(self.root.attributes("-topmost")))
        except Exception:
            pass
        box = tk.Frame(d, bg=t["bg"], highlightthickness=1, highlightbackground=t["border"])
        box.pack(fill="both", expand=True)

        top = tk.Frame(box, bg=t["bg"])
        top.pack(fill="x", padx=(14, 10), pady=(12, 0))
        dot = tk.Canvas(top, width=8, height=8, bg=t["bg"], highlightthickness=0)
        dot.create_oval(1, 1, 7, 7, fill=t["accent"], outline=t["accent"])
        dot.pack(side="left", padx=(0, 7))
        title = f"{self.app_name} 새 버전" if self.app_name else "새 버전이 있어요"
        tk.Label(top, text=title, font=t["font_title"], fg=t["fg"], bg=t["bg"]).pack(side="left")
        x = tk.Label(top, text="✕", font=t["font"], fg=t["dim"], bg=t["bg"], cursor="hand2")
        x.pack(side="right")
        x.bind("<Button-1>", lambda e: self._later())

        self.body = tk.Frame(box, bg=t["bg"])
        self.body.pack(fill="x", padx=14, pady=(6, 0))
        ver = tk.Frame(self.body, bg=t["bg"])
        ver.pack(fill="x")
        tk.Label(ver, text=f"{i['cur']} → ", font=t["font"], fg=t["fg"], bg=t["bg"]).pack(side="left")
        tk.Label(ver, text=i["next"], font=t["font_b"], fg=t["accent"], bg=t["bg"]).pack(side="left")
        if i["subject"]:
            s = i["subject"] if len(i["subject"]) <= 34 else i["subject"][:33] + "…"
            tk.Label(self.body, text=s, font=t["font_small"], fg=t["dim"], bg=t["bg"], anchor="w").pack(fill="x", pady=(2, 0))

        self.btns = tk.Frame(box, bg=t["bg"])
        self.btns.pack(fill="x", padx=10, pady=(10, 10))
        self.make_button(self.btns, "업데이트", self._apply, True).pack(side="right")
        self.make_button(self.btns, "나중에", self._later, False).pack(side="right", padx=(0, 6))

        self._fit()
        self.root.bind("<Configure>", lambda e: self._place(), add="+")

    def _fit(self):
        d = self.popup
        d.update_idletasks()
        self._w, self._h = max(280, d.winfo_reqwidth()), d.winfo_reqheight()
        self._place()
        self._round()

    def _place(self):
        d = self.popup
        if not d or not d.winfo_exists():
            return
        r = self.root
        w, h = self._w, self._h
        sw, sh = r.winfo_screenwidth(), r.winfo_screenheight()
        x = r.winfo_rootx() + r.winfo_width() - w
        y = r.winfo_rooty() + r.winfo_height() + 6           # 기본: 창 아래, 오른쪽 끝 맞춤
        if y + h > sh - 48:
            y = r.winfo_rooty() - h - 6                        # 아래가 모자라면 위
        if y < 0:
            y = r.winfo_rooty() + 44                           # 둘 다 모자라면 창 안쪽 위
        x = min(max(0, x), sw - w)
        d.geometry(f"{w}x{h}+{x}+{y}")

    def _round(self):
        try:
            import ctypes
            hwnd = ctypes.windll.user32.GetParent(self.popup.winfo_id()) or self.popup.winfo_id()
            pref = ctypes.c_int(2)      # DWMWCP_ROUND (Windows 11)
            ctypes.windll.dwmapi.DwmSetWindowAttribute(hwnd, 33, ctypes.byref(pref), ctypes.sizeof(pref))
        except Exception:
            pass

    def _message(self, text, closable):
        t = self.t
        for w in self.body.winfo_children() + self.btns.winfo_children():
            w.destroy()
        tk.Label(self.body, text=text, font=t["font"], fg=t["dim"], bg=t["bg"], anchor="w", justify="left",
                 wraplength=250).pack(fill="x")
        if closable:
            self.make_button(self.btns, "닫기", self._close, False).pack(side="right")
        self._fit()

    def _close(self):
        if self.popup and self.popup.winfo_exists():
            self.popup.destroy()
        self.popup = None

    def _later(self):
        if self.info:
            st = self._state()
            st["skipped"] = self.info["remote"]
            self._save_state(st)
        self._close()

    def _apply(self):
        if self.busy:
            return
        self.busy = True
        self._message("받는 중…", False)
        threading.Thread(target=self._apply_bg, daemon=True).start()

    def _apply_bg(self):
        def say(text, closable=True):
            self.root.after(0, lambda: self._message(text, closable))
        try:
            dirty = self._git("status", "--porcelain", "--untracked-files=no")
            ahead = int(self._git("rev-list", "--count", "@{u}..HEAD") or 0)
            if dirty or ahead:
                say("이 PC에 커밋하지 않은 변경이 있어 업데이트하지 않았습니다." if dirty
                    else "이 PC에만 있는 커밋이 있어 업데이트하지 않았습니다.")
                self.busy = False
                return
            before = self._git("rev-parse", "HEAD")
            self._git("pull", "--ff-only", "--quiet", timeout=120)
            changed = self._git("diff", "--name-only", before, "HEAD").splitlines()
            if "requirements.txt" in changed:
                say("패키지 설치 중…", False)
                r = subprocess.run([sys.executable, "-m", "pip", "install", "-q", "-r", "requirements.txt"],
                                   cwd=self.repo, capture_output=True, timeout=600, creationflags=NO_WINDOW)
                if r.returncode != 0:
                    say("받았지만 패키지 설치에 실패했습니다. pip install -r requirements.txt 를 실행한 뒤 다시 켜 주세요.")
                    self.busy = False
                    return
            say("다시 시작하는 중…", False)
            self.root.after(600, self.on_restart)
        except Exception:
            say("업데이트하지 못했습니다. 인터넷 연결을 확인해 주세요.")
            self.busy = False
