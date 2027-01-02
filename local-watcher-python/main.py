from __future__ import annotations

import ctypes
from ctypes import wintypes
import json
import subprocess
import threading
from datetime import datetime
from pathlib import Path
from urllib.parse import urlencode
import tkinter as tk
from tkinter import ttk, messagebox

import pygetwindow as gw
import pyautogui
from PIL import Image, ImageTk

DEFAULT_API = "https://gate-smart-trader.pages.dev/api/aicoin"
APP_DIR = Path.home() / "AppData" / "Local" / "GateSmartTrader"
CAPTURE_DIR = APP_DIR / "captures"


def _window_process_name(hwnd: int) -> str:
    """Return the executable name owning a Windows top-level window."""
    user32 = ctypes.windll.user32
    kernel32 = ctypes.windll.kernel32
    pid = wintypes.DWORD()
    user32.GetWindowThreadProcessId(wintypes.HWND(hwnd), ctypes.byref(pid))
    if not pid.value:
        return ""
    PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
    handle = kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid.value)
    if not handle:
        return ""
    try:
        size = wintypes.DWORD(1024)
        buffer = ctypes.create_unicode_buffer(size.value)
        if kernel32.QueryFullProcessImageNameW(handle, 0, buffer, ctypes.byref(size)):
            return Path(buffer.value).name.lower()
    except Exception:
        pass
    finally:
        kernel32.CloseHandle(handle)
    return ""


class LocalWatcher(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("Gate Smart Trader Local 6.1 · Python 本地助手")
        self.geometry("1280x820")
        self.minsize(1000, 680)
        self.configure(bg="#0b1220")
        self.api_url = tk.StringVar(value=DEFAULT_API)
        self.status_var = tk.StringVar(value="尚未检测 API")
        self.window_var = tk.StringVar(value="正在查找 AiCoin 窗口…")
        self.capture_var = tk.StringVar(value="尚未采集")
        self._photo = None
        self.aicoin_window = None
        self._build_ui()
        self.log("Local 6.1 Python 版启动。API 网络请求使用 Windows curl.exe，保留系统 TLS/证书验证。")
        self.after(500, self.find_aicoin_window)

    def _build_ui(self):
        style = ttk.Style(self)
        style.theme_use("clam")
        style.configure("TButton", padding=7)
        top = tk.Frame(self, bg="#111c2e", padx=12, pady=12)
        top.pack(fill="x")
        tk.Label(top, text="AiCoin API 地址", bg="#111c2e", fg="white").pack(side="left")
        tk.Entry(top, textvariable=self.api_url, width=62, bg="#17243a", fg="white",
                 insertbackground="white", relief="flat").pack(side="left", padx=8, ipady=6)
        for label, command in [
            ("检测 API", self.check_api),
            ("读取币种列表", self.load_coins),
            ("查找 AiCoin 窗口", self.find_aicoin_window),
            ("立即截图", self.capture_window),
            ("打开截图目录", self.open_capture_dir),
        ]:
            ttk.Button(top, text=label, command=command).pack(side="left", padx=3)

        state = tk.Frame(self, bg="#162338", padx=12, pady=9)
        state.pack(fill="x")
        for var in (self.status_var, self.window_var, self.capture_var):
            tk.Label(state, textvariable=var, bg="#162338", fg="#dbeafe",
                     anchor="w").pack(side="left", padx=(0, 24))

        body = tk.PanedWindow(self, orient="horizontal", bg="#0b1220", sashwidth=6)
        body.pack(fill="both", expand=True, padx=10, pady=10)
        left = tk.Frame(body, bg="#0d1421")
        right = tk.Frame(body, bg="#0f1827", padx=8, pady=8)
        body.add(left, stretch="always", minsize=620)
        body.add(right, minsize=300)
        tk.Label(left, text="AiCoin 客户端窗口预览（窗口需保持打开且未最小化）",
                 bg="#0d1421", fg="#cbd5e1").pack(anchor="w", pady=(0, 8))
        self.preview = tk.Label(left, text="等待截图…", bg="#101b2d", fg="#94a3b8")
        self.preview.pack(fill="both", expand=True)
        tk.Label(right, text="运行日志 / API 响应", bg="#0f1827", fg="white").pack(anchor="w")
        self.output = tk.Text(right, bg="#080e18", fg="#d1d5db", insertbackground="white",
                              wrap="word", relief="flat", font=("Consolas", 9))
        self.output.pack(fill="both", expand=True, pady=(8, 0))

    def log(self, text):
        stamp = datetime.now().strftime("%H:%M:%S")
        self.output.insert("end", f"[{stamp}] {text}\n")
        self.output.see("end")

    def _api_get(self, params):
        base = self.api_url.get().strip().rstrip("/")
        if not base.startswith("https://"):
            raise ValueError("API 地址必须使用 https://")
        # Use the same Windows curl.exe transport that was verified successfully in CMD.
        # No -k/--insecure option is used: certificate validation remains enabled.
        query = urlencode(params)
        url = f"{base}?{query}" if query else base
        command = [
            "curl.exe", "--http1.1", "--silent", "--show-error", "--fail",
            "--connect-timeout", "10", "--max-time", "25", url
        ]
        flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        result = subprocess.run(
            command, capture_output=True, text=True, encoding="utf-8",
            errors="replace", timeout=30, creationflags=flags
        )
        if result.returncode != 0:
            detail = (result.stderr or result.stdout or "curl 未返回错误详情").strip()
            raise RuntimeError(f"curl.exe 请求失败（退出码 {result.returncode}）：{detail}")
        try:
            return json.loads(result.stdout)
        except json.JSONDecodeError as exc:
            raise RuntimeError(f"API 返回内容不是有效 JSON：{result.stdout[:500]}") from exc

    def _background(self, label, fn):
        def runner():
            try:
                result = fn()
                self.after(0, lambda: self.log(f"{label}：\n{json.dumps(result, ensure_ascii=False, indent=2)[:12000]}"))
            except Exception as exc:
                self.after(0, lambda: self.log(f"{label} 失败：{type(exc).__name__}: {exc}"))
        threading.Thread(target=runner, daemon=True).start()

    def check_api(self):
        self.status_var.set("API 检测中…")
        def work():
            data = self._api_get({"type": "status"})
            self.after(0, lambda: self.status_var.set(
                f"API 已连接 · {data.get('plan', '未知')} 套餐" if data.get("configured")
                else "API可达，但服务端密钥未配置"))
            return data
        self._background("API状态", work)

    def load_coins(self):
        self._background("币种列表", lambda: self._api_get({"type": "coins"}))

    def find_aicoin_window(self):
        try:
            windows = [w for w in gw.getAllWindows()
                       if w.title and w.width >= 700 and w.height >= 500
                       and not w.isMinimized]
            process_matches = []
            title_matches = []
            for win in windows:
                hwnd = getattr(win, "_hWnd", None)
                process_name = _window_process_name(hwnd) if hwnd else ""
                if process_name == "aicoin.exe":
                    process_matches.append(win)
                elif "aicoin" in win.title.lower():
                    title_matches.append(win)

            # Prefer the large visible window owned by AiCoin.exe, not its small helper window.
            candidates = process_matches or title_matches
            if candidates:
                candidates.sort(key=lambda w: (w.width * w.height, len(w.title)), reverse=True)
                self.aicoin_window = candidates[0]
                source = "进程识别" if process_matches else "标题备用识别"
                self.window_var.set(f"AiCoin 主窗口已找到：{self.aicoin_window.title[:42]}")
                self.log(f"{source}成功：{self.aicoin_window.title}，尺寸 {self.aicoin_window.width}×{self.aicoin_window.height}")
            else:
                self.aicoin_window = None
                self.window_var.set("未找到 AiCoin 主窗口")
                self.log("未找到可见的 AiCoin.exe 主窗口。请确认客户端已打开且未最小化。")
        except Exception as exc:
            self.aicoin_window = None
            self.log(f"窗口检测失败：{exc!r}")

    def capture_window(self):
        self.find_aicoin_window()
        win = getattr(self, "aicoin_window", None)
        if not win:
            messagebox.showwarning("未找到窗口", "请先打开 AiCoin Windows 客户端，并保持窗口未最小化。")
            return
        try:
            if win.isMinimized:
                self.capture_var.set("截图暂停：窗口已最小化")
                return
            # Clip the window rectangle to the visible virtual desktop.
            screen_w, screen_h = pyautogui.size()
            left, top = max(0, win.left), max(0, win.top)
            right, bottom = min(screen_w, win.left + win.width), min(screen_h, win.top + win.height)
            if right <= left or bottom <= top:
                raise RuntimeError("AiCoin 窗口不在当前主屏幕可采集区域")
            CAPTURE_DIR.mkdir(parents=True, exist_ok=True)
            shot = pyautogui.screenshot(region=(left, top, right-left, bottom-top))
            path = CAPTURE_DIR / "latest.png"
            shot.save(path)
            shot.thumbnail((1100, 700))
            self._photo = ImageTk.PhotoImage(shot)
            self.preview.configure(image=self._photo, text="")
            self.capture_var.set(f"截图正常 · {datetime.now():%H:%M:%S}")
            self.log(f"截图已保存：{path}")
        except Exception as exc:
            self.capture_var.set("截图失败")
            self.log(f"截图异常：{type(exc).__name__}: {exc}")

    def open_capture_dir(self):
        CAPTURE_DIR.mkdir(parents=True, exist_ok=True)
        import os
        os.startfile(str(CAPTURE_DIR))


if __name__ == "__main__":
    APP_DIR.mkdir(parents=True, exist_ok=True)
    LocalWatcher().mainloop()
