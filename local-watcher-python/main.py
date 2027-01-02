from __future__ import annotations

import json
import threading
import time
from datetime import datetime
from pathlib import Path
import tkinter as tk
from tkinter import ttk, messagebox

import requests
import pygetwindow as gw
import pyautogui
from PIL import Image, ImageTk

DEFAULT_API = "https://gate-smart-trader.pages.dev/api/aicoin"
APP_DIR = Path.home() / "AppData" / "Local" / "GateSmartTrader"
CAPTURE_DIR = APP_DIR / "captures"


class LocalWatcher(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("Gate Smart Trader Local 6.1 · Python 本地助手")
        self.geometry("1280x820")
        self.minsize(1000, 680)
        self.configure(bg="#0b1220")
        self.session = requests.Session()  # Respect Windows environment proxy settings; TLS verification stays enabled.
        self.session.trust_env = True
        self.api_url = tk.StringVar(value=DEFAULT_API)
        self.status_var = tk.StringVar(value="尚未检测 API")
        self.window_var = tk.StringVar(value="正在查找 AiCoin 窗口…")
        self.capture_var = tk.StringVar(value="尚未采集")
        self._photo = None
        self._build_ui()
        self.log("Local 6.1 Python 版启动。HTTPS 使用 requests 默认证书验证，不关闭 SSL 校验。")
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
        response = self.session.get(base, params=params, timeout=(8, 20), verify=True)
        response.raise_for_status()
        return response.json()

    def _background(self, label, fn):
        def runner():
            try:
                result = fn()
                self.after(0, lambda: self.log(f"{label}：\n{json.dumps(result, ensure_ascii=False, indent=2)[:12000]}"))
            except requests.exceptions.SSLError as exc:
                self.after(0, lambda: self.log(f"{label} SSL/TLS 失败：{exc!r}"))
            except requests.exceptions.RequestException as exc:
                self.after(0, lambda: self.log(f"{label} 网络请求失败：{exc!r}"))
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
            self.log(f"API 状态：\n{json.dumps(data, ensure_ascii=False, indent=2)}")
            return data
        self._background("API状态", work)

    def load_coins(self):
        self._background("币种列表", lambda: self._api_get({"type": "coins"}))

    def find_aicoin_window(self):
        try:
            windows = [w for w in gw.getAllWindows()
                       if w.title and "aicoin" in w.title.lower()
                       and w.width >= 300 and w.height >= 200]
            if windows:
                self.aicoin_window = windows[0]
                self.window_var.set(f"AiCoin 窗口已找到：{self.aicoin_window.title[:45]}")
                self.log(f"找到 AiCoin 窗口：{self.aicoin_window.title}，尺寸 {self.aicoin_window.width}×{self.aicoin_window.height}")
            else:
                self.aicoin_window = None
                self.window_var.set("未找到 AiCoin 窗口")
                self.log("未找到标题包含 AiCoin 的窗口。请确认桌面客户端已打开且未最小化。")
        except Exception as exc:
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
            left, top = max(0, win.left), max(0, win.top)
            right, bottom = win.left + win.width, win.top + win.height
            if right <= left or bottom <= top:
                raise RuntimeError("窗口不在可见桌面区域")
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
