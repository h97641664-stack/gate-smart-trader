from __future__ import annotations

import ctypes
from ctypes import wintypes
import json
import math
import os
import re
import subprocess
import threading
import time
import winsound
from datetime import datetime
from pathlib import Path
from urllib.parse import urlencode
import tkinter as tk
from tkinter import ttk, messagebox

import pygetwindow as gw
import pyautogui
from PIL import Image, ImageTk
from qwen_vision import QwenVisionClient, QwenVisionError

GATE_API = "https://gate-smart-trader.pages.dev/api/market"
AICOIN_API = "https://gate-smart-trader.pages.dev/api/aicoin"
APP_DIR = Path.home() / "AppData" / "Local" / "GateSmartTrader"
CAPTURE_DIR = APP_DIR / "captures"
TICKER_INTERVAL = 15
SCAN_INTERVAL = 180
MAX_CANDLES = 120
MAX_SYMBOLS = 3
REQUEST_GAP = 2.5
RETRY_429_DELAYS = (15, 30)
RISK_USDT = 1.5
MAX_LEVERAGE = 5
COOLDOWN_SECONDS = 1800
REVIEW_INTERVAL = 300
CAPTURE_MAX_BYTES = 250 * 1024 * 1024
CAPTURE_MAX_FILES = 120


def _window_process_name(hwnd: int) -> str:
    user32, kernel32 = ctypes.windll.user32, ctypes.windll.kernel32
    pid = wintypes.DWORD()
    user32.GetWindowThreadProcessId(wintypes.HWND(hwnd), ctypes.byref(pid))
    if not pid.value:
        return ""
    handle = kernel32.OpenProcess(0x1000, False, pid.value)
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


def ema(values, period):
    if len(values) < period:
        return []
    k = 2 / (period + 1)
    out = [sum(values[:period]) / period]
    for value in values[period:]:
        out.append(value * k + out[-1] * (1-k))
    return out


def rsi(values, period=14):
    if len(values) < period + 1:
        return None
    changes = [values[i] - values[i-1] for i in range(1, len(values))]
    gains = [max(x, 0) for x in changes[-period:]]
    losses = [max(-x, 0) for x in changes[-period:]]
    avg_gain, avg_loss = sum(gains)/period, sum(losses)/period
    if avg_loss == 0:
        return 100.0
    return 100 - 100 / (1 + avg_gain/avg_loss)


def macd_hist(values):
    e12, e26 = ema(values, 12), ema(values, 26)
    if not e12 or not e26:
        return None
    # Align the EMA series by their original candle indices.
    aligned12 = [None] * (len(values)-len(e12)) + e12
    aligned26 = [None] * (len(values)-len(e26)) + e26
    line = [a-b for a,b in zip(aligned12, aligned26) if a is not None and b is not None]
    signal = ema(line, 9)
    return line[-1] - signal[-1] if signal else None


def parse_candles(payload):
    rows = payload.get("data", payload) if isinstance(payload, dict) else payload
    if isinstance(rows, dict):
        rows = rows.get("candlesticks", rows.get("list", []))
    result = []
    if not isinstance(rows, list):
        return result
    for row in rows:
        try:
            if isinstance(row, dict):
                t = int(float(row.get("t", row.get("timestamp", row.get("time", 0)))))
                o = float(row.get("o", row.get("open")))
                h = float(row.get("h", row.get("high")))
                low = float(row.get("l", row.get("low")))
                c = float(row.get("c", row.get("close")))
                v = float(row.get("v", row.get("volume", 0)))
            else:
                # Gate futures candlestick array: [timestamp, volume, close, high, low, open]
                t, v, c, h, low, o = row[:6]
                t, o, h, low, c, v = int(float(t)), float(o), float(h), float(low), float(c), float(v)
            if min(o, h, low, c) <= 0:
                continue
            result.append({"t": t, "o": o, "h": h, "l": low, "c": c, "v": v})
        except (TypeError, ValueError, KeyError):
            continue
    result.sort(key=lambda x: x["t"])
    return result[-MAX_CANDLES:]


def analyse(candles15, candles60):
    if len(candles15) < 60 or len(candles60) < 60:
        return None
    closes = [x["c"] for x in candles15]
    closes1h = [x["c"] for x in candles60]
    e20, e50 = ema(closes,20), ema(closes,50)
    e20h, e50h = ema(closes1h,20), ema(closes1h,50)
    if not e20 or not e50 or not e20h or not e50h:
        return None
    last = candles15[-1]
    avgvol = sum(x["v"] for x in candles15[-21:-1]) / 20
    vol_ratio = last["v"] / avgvol if avgvol > 0 else 0
    r = rsi(closes)
    mh = macd_hist(closes)
    tr_values = [max(x["h"]-x["l"], abs(x["h"]-candles15[i-1]["c"]), abs(x["l"]-candles15[i-1]["c"])) for i,x in enumerate(candles15[1:],1)]
    atr = sum(tr_values[-14:])/14 if len(tr_values) >= 14 else (last["h"]-last["l"])
    prev_high = max(x["h"] for x in candles15[-21:-1])
    prev_low = min(x["l"] for x in candles15[-21:-1])
    long_score = 0
    short_score = 0
    if e20[-1] > e50[-1]: long_score += 25
    if e20[-1] < e50[-1]: short_score += 25
    if e20h[-1] > e50h[-1]: long_score += 20
    if e20h[-1] < e50h[-1]: short_score += 20
    if mh is not None and mh > 0: long_score += 15
    if mh is not None and mh < 0: short_score += 15
    if r is not None and 50 <= r <= 68: long_score += 15
    if r is not None and 32 <= r <= 50: short_score += 15
    if last["c"] > prev_high: long_score += 15
    if last["c"] < prev_low: short_score += 15
    if vol_ratio >= 1.25:
        if last["c"] > last["o"]: long_score += 10
        if last["c"] < last["o"]: short_score += 10
    side = "LONG" if long_score >= 85 and long_score > short_score else ("SHORT" if short_score >= 85 and short_score > long_score else None)
    if not side or atr <= 0:
        return {"side": None, "long": long_score, "short": short_score, "price": last["c"], "rsi": r, "vol": vol_ratio}
    entry = last["c"]
    stop = entry - 1.5*atr if side == "LONG" else entry + 1.5*atr
    risk = abs(entry-stop)
    tp1 = entry + 1.5*risk if side == "LONG" else entry - 1.5*risk
    tp2 = entry + 2*risk if side == "LONG" else entry - 2*risk
    return {"side":side,"score":max(long_score,short_score),"long":long_score,"short":short_score,
            "price":entry,"stop":stop,"tp1":tp1,"tp2":tp2,"rsi":r,"vol":vol_ratio,"atr":atr}


class LocalWatcher(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("Gate Smart Trader Local 7.3 · Qwen本地视觉盯盘")
        self.geometry("1450x900")
        self.minsize(1120, 720)
        self.configure(bg="#0b1220")
        self.api_url = tk.StringVar(value=GATE_API)
        self.qwen_api_url = tk.StringVar(value="http://127.0.0.1:8686/v1")
        self.qwen_model_var = tk.StringVar(value="")
        self.qwen_enabled_var = tk.BooleanVar(value=True)
        self.qwen_model_box = None
        self.latest_capture_path = None
        self.api_base = GATE_API
        self.status_var = tk.StringVar(value="尚未连接")
        self.window_var = tk.StringVar(value="正在查找 AiCoin…")
        self.capture_var = tk.StringVar(value="截图：待机")
        self.monitor_var = tk.StringVar(value="监控未启动")
        self._photo = None
        self.aicoin_window = None
        self.running = False
        self.worker = None
        self.last_scan = 0
        self.last_ticker = 0
        self.tickers = {}
        self.signals = {}
        self.cooldowns = {}
        self.alerts = []
        self.last_request_at = 0.0
        self.request_lock = threading.Lock()
        self.review_job = None
        self.last_review = 0.0
        self.selected_contract = None
        self._build_ui()
        self.log("Local 7.3 启动：本地量化分析 + LocModel Qwen视觉复核；每5分钟截图分析；只提醒，不自动下单。请先点击‘读取模型’选择Qwen模型。")
        self.after(500, self.find_aicoin_window)

    def _build_ui(self):
        style = ttk.Style(self); style.theme_use("clam")
        style.configure("TButton", padding=7)
        style.configure("Treeview", background="#101b2d", foreground="#e2e8f0", fieldbackground="#101b2d", rowheight=28)
        style.configure("Treeview.Heading", background="#1d2d45", foreground="white")
        top = tk.Frame(self,bg="#111c2e",padx=10,pady=10); top.pack(fill="x")
        tk.Label(top,text="Gate API",bg="#111c2e",fg="white").pack(side="left")
        tk.Entry(top,textvariable=self.api_url,width=55,bg="#17243a",fg="white",insertbackground="white",relief="flat").pack(side="left",padx=7,ipady=5)
        ttk.Button(top,text="连接检测",command=self.check_api).pack(side="left",padx=3)
        ttk.Button(top,text="启动实时监控",command=self.start_monitor).pack(side="left",padx=3)
        ttk.Button(top,text="停止监控",command=self.stop_monitor).pack(side="left",padx=3)
        ttk.Button(top,text="查找 AiCoin",command=self.find_aicoin_window).pack(side="left",padx=3)
        ttk.Button(top,text="截图（自动隐藏本软件）",command=self.capture_window).pack(side="left",padx=3)
        ttk.Button(top,text="截图目录",command=self.open_capture_dir).pack(side="left",padx=3)

        qbar=tk.Frame(self,bg="#111c2e",padx=10,pady=0);qbar.pack(fill="x",pady=(0,9))
        tk.Label(qbar,text="Qwen API",bg="#111c2e",fg="white").pack(side="left")
        tk.Entry(qbar,textvariable=self.qwen_api_url,width=34,bg="#17243a",fg="white",insertbackground="white",relief="flat").pack(side="left",padx=6,ipady=4)
        tk.Label(qbar,text="模型",bg="#111c2e",fg="white").pack(side="left",padx=(8,2))
        self.qwen_model_box=ttk.Combobox(qbar,textvariable=self.qwen_model_var,width=30,state="readonly")
        self.qwen_model_box.pack(side="left",padx=4)
        ttk.Button(qbar,text="读取模型",command=self.refresh_qwen_models).pack(side="left",padx=3)
        ttk.Button(qbar,text="测试截图分析",command=self.test_qwen_vision).pack(side="left",padx=3)
        ttk.Checkbutton(qbar,text="启用Qwen截图分析",variable=self.qwen_enabled_var).pack(side="left",padx=5)

        state=tk.Frame(self,bg="#162338",padx=10,pady=8);state.pack(fill="x")
        for var in (self.status_var,self.monitor_var,self.window_var,self.capture_var):
            tk.Label(state,textvariable=var,bg="#162338",fg="#dbeafe",anchor="w").pack(side="left",padx=(0,18))

        main=tk.PanedWindow(self,orient="vertical",bg="#0b1220",sashwidth=6);main.pack(fill="both",expand=True,padx=10,pady=10)
        upper=tk.Frame(main,bg="#0d1421");lower=tk.Frame(main,bg="#0f1827",padx=8,pady=7)
        main.add(upper,stretch="always",minsize=350);main.add(lower,minsize=170)
        tk.Label(upper,text="全市场候选与策略信号（15m入场条件 + 1h趋势过滤）",bg="#0d1421",fg="#cbd5e1").pack(anchor="w",pady=(0,6))
        cols=("symbol","last","change","volume","score","side","rsi","state")
        self.table=ttk.Treeview(upper,columns=cols,show="headings",height=12)
        heads={"symbol":"合约","last":"最新价","change":"24h涨跌","volume":"24h成交额","score":"评分","side":"方向","rsi":"RSI","state":"状态"}
        widths={"symbol":150,"last":130,"change":100,"volume":130,"score":75,"side":90,"rsi":75,"state":170}
        for c in cols:self.table.heading(c,text=heads[c]);self.table.column(c,width=widths[c],anchor="center")
        self.table.pack(fill="both",expand=True)
        self.table.tag_configure("long",foreground="#4ade80");self.table.tag_configure("short",foreground="#fb7185")
        self.table.tag_configure("watch",foreground="#fbbf24")
        tk.Label(lower,text="信号 / 持仓模拟监控日志",bg="#0f1827",fg="white").pack(anchor="w")
        self.output=tk.Text(lower,bg="#080e18",fg="#d1d5db",insertbackground="white",wrap="word",relief="flat",font=("Consolas",9),height=9)
        self.output.pack(fill="both",expand=True,pady=(6,0))

    def log(self,text):
        stamp=datetime.now().strftime("%H:%M:%S")
        self.output.insert("end",f"[{stamp}] {text}\n");self.output.see("end")

    def _request(self,base,params):
        if not base.startswith("https://"):raise ValueError("API 必须使用 HTTPS")
        url=base+"?"+urlencode(params)
        # Serialize requests and enforce a minimum gap so concurrent UI checks cannot burst the API.
        with self.request_lock:
            wait=REQUEST_GAP-(time.time()-self.last_request_at)
            if wait>0:time.sleep(wait)
            delays=(0,)+RETRY_429_DELAYS
            last_error=None
            for attempt,delay in enumerate(delays):
                if delay:time.sleep(delay)
                cmd=["curl.exe","--http1.1","--silent","--show-error","--fail","--connect-timeout","12","--max-time","25",url]
                try:
                    result=subprocess.run(cmd,capture_output=True,text=True,encoding="utf-8",errors="replace",timeout=30,
                                          creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0))
                    self.last_request_at=time.time()
                    if result.returncode:
                        detail=(result.stderr or result.stdout or "curl请求失败").strip()
                        last_error=RuntimeError(f"curl退出码{result.returncode}: {detail[:500]}")
                        # Retry only rate-limit and transient timeout/server errors.
                        lower_detail=detail.lower()
                        transient=("429" in detail or "timed out" in lower_detail or
                                   "curl: (7)" in lower_detail or "curl: (35)" in lower_detail or
                                   "curl: (56)" in lower_detail or "recv failure" in lower_detail or
                                   "connection was reset" in lower_detail or "connection reset" in lower_detail)
                        if transient:
                            continue
                        raise last_error
                    try:return json.loads(result.stdout)
                    except json.JSONDecodeError as exc:raise RuntimeError("API返回非JSON: "+result.stdout[:300]) from exc
                except subprocess.TimeoutExpired as exc:
                    self.last_request_at=time.time()
                    last_error=RuntimeError("curl请求超时")
                    if attempt < len(delays)-1:continue
                    raise last_error from exc
            raise last_error or RuntimeError("API请求失败")

    def _gate(self,params):return self._request(self.api_base,params)
    def check_api(self):
        self.api_base = self.api_url.get().strip().rstrip("/")
        def run():
            data=self._gate({"type":"tickers"})
            self.after(0,lambda:self.status_var.set(f"Gate行情连接正常 · 收到 {len(data) if isinstance(data,list) else '未知'} 条"))
            return data
        self._background("Gate连接检测",run)

    def _background(self,label,fn):
        def work():
            try:
                result=fn()
                self.after(0,lambda:self.log(f"{label}完成"))
            except Exception as exc:
                self.after(0,lambda:self.log(f"{label}失败：{type(exc).__name__}: {exc}"))
        threading.Thread(target=work,daemon=True).start()

    def start_monitor(self):
        if self.running:return
        self.api_base = self.api_url.get().strip().rstrip("/")
        self.running=True
        self.monitor_var.set("实时监控运行中 · 15秒行情 / 3分钟策略扫描（限流保护）")
        self.log("实时监控已启动。行情每15秒刷新；最多扫描3个高成交额合约，每3分钟扫描一次；请求串行限流保护已启用。信号需达到85分。")
        self.worker=threading.Thread(target=self.monitor_loop,daemon=True);self.worker.start()
        self.review_job=self.after(1500,self.run_periodic_review)

    def stop_monitor(self):
        self.running=False
        if self.review_job:
            try:self.after_cancel(self.review_job)
            except Exception:pass
            self.review_job=None
        self.monitor_var.set("监控已停止")
        self.log("用户停止实时监控。")

    def run_periodic_review(self):
        self.review_job=None
        if not self.running:return
        # Start analysis only after the screenshot callback confirms the image was saved.
        self.capture_window(on_complete=lambda ok: self._start_review_analysis(ok), silent=True)
        self.last_review=time.time()
        self.review_job=self.after(REVIEW_INTERVAL*1000,self.run_periodic_review)

    def _start_review_analysis(self, capture_ok):
        if not self.running:
            return
        if not capture_ok:
            self.log("本轮截图未成功，跳过自动分析，避免把旧截图误认为当前盘面。")
            return
        model=self.qwen_model_var.get().strip()
        qwen_enabled=bool(self.qwen_enabled_var.get())
        capture_path=self.latest_capture_path
        qwen_api_url=self.qwen_api_url.get().strip()
        self._background("五分钟三币种分析",lambda:self.analyse_watchlist(capture_path,model,qwen_enabled,qwen_api_url))

    def refresh_qwen_models(self):
        base=self.qwen_api_url.get().strip().rstrip("/")
        def work():
            try:
                models=QwenVisionClient(base).list_models()
                ids=[str(item.get("id","")).strip() for item in models if isinstance(item,dict) and item.get("id")]
                if not ids:
                    raise QwenVisionError("LocModel没有返回可用模型ID")
                def update():
                    self.qwen_model_box["values"]=ids
                    current=self.qwen_model_var.get().strip()
                    if current not in ids:
                        preferred=next((x for x in ids if "qwen" in x.lower()),ids[0])
                        self.qwen_model_var.set(preferred)
                    self.log("LocModel连接成功，模型列表："+", ".join(ids))
                self.after(0,update)
            except Exception as exc:
                self.after(0,lambda e=exc:self.log(f"Qwen连接失败：{type(e).__name__}: {e}"))
        threading.Thread(target=work,daemon=True).start()

    def selected_contract_from_title(self):
        # Use the window reference cached on the UI thread; do not call Tk UI methods here.
        title=(self.aicoin_window.title if self.aicoin_window else "")
        match=re.search(r"([A-Z0-9]{2,20})\s*/\s*USDT",title.upper())
        if match:
            candidate=match.group(1)+"_USDT"
            self.selected_contract=candidate
            return candidate
        return self.selected_contract
    def test_qwen_vision(self):
        model=self.qwen_model_var.get().strip()
        base=self.qwen_api_url.get().strip().rstrip("/")
        if not model:
            messagebox.showwarning("尚未选择模型","请先点击‘读取模型’，然后选择Qwen3.5 4B模型。")
            return
        self.log("开始Qwen视觉接口测试：正在截取AiCoin窗口…")
        self.capture_window(on_complete=lambda ok:self._run_manual_qwen_test(ok,model,base),silent=False)

    def _run_manual_qwen_test(self,capture_ok,model,base):
        if not capture_ok or not self.latest_capture_path:
            self.log("Qwen测试取消：未能取得最新AiCoin截图。")
            return
        capture_path=self.latest_capture_path
        symbol=self.selected_contract_from_title() or "AiCoin当前图表"
        def work():
            try:
                result=QwenVisionClient(base).analyze_chart(capture_path,model,symbol,{})
                details=result.get("analysis",{})
                summary=("Qwen视觉测试成功 | 模型："+model+
                         " | 趋势："+str(details.get("trend","未知"))+
                         " | 倾向："+str(details.get("visual_bias","未知"))+
                         " | 置信度："+str(details.get("confidence","未知"))+
                         " | 总结："+str(details.get("summary","无")))
                self.after(0,lambda msg=summary:self.log(msg))
                if result.get("parse_warning"):
                    self.after(0,lambda:self.log("提示：模型没有返回标准JSON，后续可优化提示词或LocModel兼容设置。"))
            except Exception as exc:
                self.after(0,lambda e=exc:self.log(f"Qwen视觉测试失败：{type(e).__name__}: {e}"))
        threading.Thread(target=work,daemon=True).start()

    def analyse_watchlist(self, capture_path=None, qwen_model="", qwen_enabled=False, qwen_api_url="http://127.0.0.1:8686/v1"):
        selected=self.selected_contract_from_title()
        symbols=["BTC_USDT","ETH_USDT"]
        if selected and selected not in symbols:symbols.append(selected)
        report=[f"===== {datetime.now():%Y-%m-%d %H:%M:%S} 五分钟盯盘报告 =====",
                "分析对象：BTC、ETH"+(f"、当前选择 {selected}" if selected else "；未能从AiCoin窗口标题识别当前币种")]
        quant_results={}
        for symbol in symbols:
            if not self.running:break
            try:
                c15=parse_candles(self._gate({"type":"candles","contract":symbol,"interval":"15m","limit":MAX_CANDLES}))
                c1h=parse_candles(self._gate({"type":"candles","contract":symbol,"interval":"1h","limit":MAX_CANDLES}))
                result=analyse(c15[:-1],c1h[:-1])
                ticker=self.tickers.get(symbol,{})
                price=ticker.get("last") or (c15[-1]["c"] if c15 else 0)
                if not result:
                    report.append(f"{symbol}: K线数量不足或数据无效，跳过，不生成交易建议。")
                    continue
                quant_results[symbol]=result
                long_score=result.get("long",0);short_score=result.get("short",0)
                side=result.get("side")
                advice=("达到做多评分门槛，仍需核对实时价格和止损" if side=="LONG" else
                        "达到做空评分门槛，仍需核对实时价格和止损" if side=="SHORT" else
                        "暂不入场，等待条件进一步确认")
                line=(f"{symbol} | 价格 {self.fmt(price)} | 多头 {long_score}/100 | 空头 {short_score}/100 | "
                      f"RSI {result.get('rsi'):.1f} | 量比 {result.get('vol',0):.2f}x | 建议：{advice}")
                if side:
                    line+=f" | 参考入场 {self.fmt(result['price'])} 止损 {self.fmt(result['stop'])} TP1 {self.fmt(result['tp1'])} TP2 {self.fmt(result['tp2'])}"
                report.append(line)
            except Exception as exc:
                report.append(f"{symbol}: 数据读取失败（{type(exc).__name__}: {exc}），本轮不作判断。")
            time.sleep(REQUEST_GAP)
        if qwen_enabled and capture_path and qwen_model:
            try:
                visual_symbol=selected or "AiCoin当前图表"
                visual_data=quant_results.get(selected or "", {})
                visual=QwenVisionClient(qwen_api_url.strip()).analyze_chart(capture_path,qwen_model,visual_symbol,visual_data)
                details=visual.get("analysis",{})
                report.append("\n===== Qwen3.5 4B 本地视觉分析 =====")
                report.append("图表趋势：{} | 视觉倾向：{} | 置信度：{}".format(details.get("trend","未知"),details.get("visual_bias","未知"),details.get("confidence","未知")))
                report.append("K线结构："+str(details.get("candle_structure","未识别")))
                report.append("均线观察：{} | 成交量：{}".format(details.get("ema_observation","未识别"),details.get("volume_observation","未识别")))
                report.append("MACD：{} | RSI：{}".format(details.get("macd_observation","未识别"),details.get("rsi_observation","未识别")))
                report.append("总结："+str(details.get("summary","无")))
                if details.get("conflicts"):report.append("视觉冲突："+json.dumps(details.get("conflicts"),ensure_ascii=False))
                if details.get("limitations"):report.append("识别限制："+json.dumps(details.get("limitations"),ensure_ascii=False))
                report.append("注意：Qwen只提供视觉复核，不得单独触发交易信号或覆盖量化风险规则。")
            except Exception as exc:
                report.append("Qwen视觉分析失败：{}: {}。本轮保留量化分析，不采用视觉结论。".format(type(exc).__name__,exc))
        elif qwen_enabled:
            report.append("Qwen视觉分析未执行：尚未选择模型或本轮截图路径不可用。")
        else:
            report.append("Qwen视觉分析已关闭；本轮仅使用Gate行情API量化数据。")
        report.append("说明：BTC、ETH和候选合约由Gate K线计算；Qwen只分析AiCoin当前截图对应的图表，不读取真实账户持仓，不自动下单。")
        content="\n".join(report)
        stamp=datetime.now().strftime("%Y%m%d_%H%M%S")
        report_dir=APP_DIR/"reports"
        report_dir.mkdir(parents=True,exist_ok=True)
        (report_dir/f"watch_{stamp}.txt").write_text(content,encoding="utf-8")
        self.after(0,lambda msg=content:self.log(msg))
        return content

    def monitor_loop(self):
        while self.running:
            now=time.time()
            try:
                if now-self.last_ticker>=TICKER_INTERVAL:
                    data=self._gate({"type":"tickers"})
                    self.tickers=self.normalise_tickers(data)
                    self.last_ticker=now
                    self.after(0,self.refresh_table)
                    self.after(0,lambda:self.status_var.set(f"Gate行情正常 · {len(self.tickers)} 个合约 · 更新 {datetime.now():%H:%M:%S}"))
                if now-self.last_scan>=SCAN_INTERVAL and self.tickers:
                    self.scan_candidates()
                    self.last_scan=time.time()
                self.monitor_open_signals()
            except Exception as exc:
                self.after(0,lambda e=exc:self.log(f"监控异常：{type(e).__name__}: {e}"))
            for _ in range(10):
                if not self.running:break
                time.sleep(1)

    def normalise_tickers(self,data):
        if isinstance(data,dict):data=data.get("data",data.get("result",[]))
        result={}
        if not isinstance(data,list):return result
        for row in data:
            try:
                symbol=str(row.get("contract",""))
                if not symbol.endswith("_USDT"):continue
                last=float(row.get("last",0));change=float(row.get("change_percentage",0))
                volume=float(row.get("volume_24h_quote",row.get("volume_24h",0)) or 0)
                if last>0:result[symbol]={"last":last,"change":change,"volume":volume}
            except (ValueError,TypeError,AttributeError):continue
        return result

    def scan_candidates(self):
        ranked=sorted(self.tickers.items(),key=lambda kv:kv[1]["volume"],reverse=True)
        candidates=[x for x in ranked if x[1]["volume"]>0][:MAX_SYMBOLS]
        found={}
        for symbol,ticker in candidates:
            if not self.running:break
            try:
                c15=parse_candles(self._gate({"type":"candles","contract":symbol,"interval":"15m","limit":MAX_CANDLES}))
                c1h=parse_candles(self._gate({"type":"candles","contract":symbol,"interval":"1h","limit":MAX_CANDLES}))
                # Exclude the newest potentially-forming candle to avoid intrabar false triggers.
                result=analyse(c15[:-1],c1h[:-1])
                if result:
                    result["symbol"]=symbol
                    result["ticker"]=ticker
                    found[symbol]=result
                    if result.get("side"):self.raise_signal(result)
            except Exception as exc:
                self.after(0,lambda s=symbol,e=exc:self.log(f"{s} K线读取失败：{e}"))
            time.sleep(REQUEST_GAP)
        self.after(0,lambda:self.apply_scan(found))
        self.after(0,lambda:self.log(f"策略扫描完成：检查 {len(candidates)} 个高成交额合约，发现 {sum(1 for x in found.values() if x.get('side'))} 个达标信号。"))

    def apply_scan(self,found):
        for item in self.table.get_children():self.table.delete(item)
        for symbol,ticker in sorted(self.tickers.items(),key=lambda kv:kv[1]["volume"],reverse=True)[:MAX_SYMBOLS]:
            r=found.get(symbol,{})
            score=max(r.get("long",0),r.get("short",0))
            side=r.get("side","观察")
            state="信号已触发" if r.get("side") else "等待条件"
            tag="long" if side=="LONG" else ("short" if side=="SHORT" else "watch")
            self.table.insert("", "end", values=(symbol, self.fmt(ticker["last"]),f'{ticker["change"]:.2f}%',self.fmt_volume(ticker["volume"]),score,{"LONG":"做多","SHORT":"做空"}.get(side,side),f'{r.get("rsi",0):.1f}' if r.get("rsi") is not None else "--",state),tags=(tag,))

    def refresh_table(self):
        if not self.tickers:return
        # Keep ticker display fresh between strategy scans; signal rows are rebuilt on scan.
        for iid in self.table.get_children():
            vals=list(self.table.item(iid,"values"));symbol=vals[0]
            t=self.tickers.get(symbol)
            if t:
                vals[1]=self.fmt(t["last"]);vals[2]=f'{t["change"]:.2f}%';vals[3]=self.fmt_volume(t["volume"])
                self.table.item(iid,values=vals)

    def raise_signal(self,r):
        symbol,side=r["symbol"],r["side"]
        key=(symbol,side)
        if time.time()-self.cooldowns.get(key,0)<COOLDOWN_SECONDS:return
        self.cooldowns[key]=time.time()
        entry,stop,tp1,tp2=r["price"],r["stop"],r["tp1"],r["tp2"]
        qty=RISK_USDT/abs(entry-stop) if entry!=stop else 0
        notional=qty*entry
        self.signals[symbol]={"side":side,"entry":entry,"stop":stop,"tp1":tp1,"tp2":tp2,"qty":qty,"notional":notional,"opened":time.time(),"tp1_done":False}
        direction="做多" if side=="LONG" else "做空"
        msg=(f"🚨 {symbol} {direction}候选 · {r['score']}分\n"
             f"参考价 {self.fmt(entry)} | 止损 {self.fmt(stop)}\n"
             f"TP1 {self.fmt(tp1)} | TP2 {self.fmt(tp2)}\n"
             f"风险预算 {RISK_USDT:.2f} USDT | 估算名义仓位 {notional:.2f} USDT（杠杆上限{MAX_LEVERAGE}x）\n"
             f"RSI {r['rsi']:.1f} | 成交量/均量 {r['vol']:.2f}x\n"
             "这是策略候选提醒，不是交易所持仓，也不会自动下单。")
        self.after(0,lambda m=msg:self.log(m))
        self.after(0,lambda:self.desktop_alert(f"{symbol} {direction}候选",msg))
    def desktop_alert(self,title,msg):
        try:
            winsound.MessageBeep(winsound.MB_ICONEXCLAMATION)
            messagebox.showinfo(title,msg)
        except Exception:pass

    def monitor_open_signals(self):
        for symbol,trade in list(self.signals.items()):
            ticker=self.tickers.get(symbol)
            if not ticker:continue
            price=ticker["last"];side=trade["side"]
            stop_hit=price<=trade["stop"] if side=="LONG" else price>=trade["stop"]
            tp2_hit=price>=trade["tp2"] if side=="LONG" else price<=trade["tp2"]
            tp1_hit=price>=trade["tp1"] if side=="LONG" else price<=trade["tp1"]
            if stop_hit or tp2_hit:
                reason="触及止损参考价" if stop_hit else "触及TP2参考价"
                self.after(0,lambda s=symbol,r=reason:self.log(f"🔔 {s} 模拟信号结束：{r}。请自行核对交易所实际持仓。"))
                del self.signals[symbol]
            elif tp1_hit and not trade["tp1_done"]:
                trade["tp1_done"]=True
                self.after(0,lambda s=symbol:self.log(f"🔔 {s} 触及TP1参考价；可评估分批止盈/止损移至保本。请核对实际持仓。"))

    @staticmethod
    def fmt(x):
        if not x:return "0"
        ax=abs(x)
        if ax>=1000:return f"{x:,.2f}"
        if ax>=1:return f"{x:.4f}".rstrip("0").rstrip(".")
        return f"{x:.8f}".rstrip("0").rstrip(".")

    @staticmethod
    def fmt_volume(x):
        if x>=1e9:return f"{x/1e9:.2f}B"
        if x>=1e6:return f"{x/1e6:.2f}M"
        if x>=1e3:return f"{x/1e3:.2f}K"
        return f"{x:.0f}"

    def find_aicoin_window(self):
        try:
            windows=[w for w in gw.getAllWindows() if w.title and w.width>=700 and w.height>=500 and not w.isMinimized]
            matches=[]
            for win in windows:
                hwnd=getattr(win,"_hWnd",None)
                if hwnd and _window_process_name(hwnd)=="aicoin.exe":matches.append(win)
            if not matches:matches=[w for w in windows if "aicoin" in w.title.lower()]
            if matches:
                matches.sort(key=lambda w:w.width*w.height,reverse=True)
                self.aicoin_window=matches[0]
                self.window_var.set(f"AiCoin主窗口：{self.aicoin_window.title[:38]}")
                self.log(f"进程识别成功：{self.aicoin_window.title}，尺寸 {self.aicoin_window.width}×{self.aicoin_window.height}")
            else:
                self.aicoin_window=None;self.window_var.set("未找到AiCoin主窗口")
                self.log("未找到AiCoin.exe主窗口。")
        except Exception as exc:self.log(f"窗口检测失败：{exc!r}")

    def capture_window(self, on_complete=None, silent=False):
        self.find_aicoin_window()
        win=self.aicoin_window
        if not win:
            self.capture_var.set("截图失败：未找到AiCoin")
            if not silent:
                messagebox.showwarning("未找到窗口","请打开AiCoin客户端并保持未最小化。")
            if on_complete:
                on_complete(False)
            return
        if win.isMinimized:
            self.capture_var.set("截图暂停：AiCoin已最小化")
            if on_complete:
                on_complete(False)
            return
        self.capture_var.set("截图中：正在隐藏本软件并激活AiCoin…")
        self.withdraw()
        try:win.activate()
        except Exception:pass
        self.after(650,lambda:self._finish_capture(win,on_complete))

    def _finish_capture(self,win,on_complete=None):
        try:
            if win.isMinimized:raise RuntimeError("AiCoin窗口已最小化")
            # The local assistant is withdrawn before screen capture, so it cannot appear in the image.
            screen_w,screen_h=pyautogui.size()
            left,top=max(0,win.left),max(0,win.top)
            right,bottom=min(screen_w,win.left+win.width),min(screen_h,win.top+win.height)
            if right<=left or bottom<=top:raise RuntimeError("AiCoin窗口不在主屏幕可采集区域")
            CAPTURE_DIR.mkdir(parents=True,exist_ok=True)
            shot=pyautogui.screenshot(region=(left,top,right-left,bottom-top))
            stamp=datetime.now().strftime("%Y%m%d_%H%M%S")
            archive=CAPTURE_DIR/f"aicoin_{stamp}.png"
            path=CAPTURE_DIR/"latest.png"
            shot.save(archive)
            shot.save(path)
            self.latest_capture_path=str(path)
            removed=self.cleanup_capture_dir()
            self.capture_var.set(f"截图成功 · {datetime.now():%H:%M:%S}")
            self.log(f"已保存AiCoin窗口截图：{archive}；最新截图：{path}；清理旧截图 {removed} 个")
            capture_ok=True
        except Exception as exc:
            capture_ok=False
            self.capture_var.set("截图失败")
            self.log(f"截图异常：{type(exc).__name__}: {exc}")
        finally:
            self.deiconify()
            self.lift()
            if on_complete:
                on_complete(capture_ok)

    def cleanup_capture_dir(self):
        CAPTURE_DIR.mkdir(parents=True,exist_ok=True)
        files=sorted((p for p in CAPTURE_DIR.glob("aicoin_*.png") if p.is_file()),key=lambda p:p.stat().st_mtime)
        removed=0
        def total_size():
            return sum(p.stat().st_size for p in CAPTURE_DIR.iterdir() if p.is_file())
        while files and (total_size()>CAPTURE_MAX_BYTES or len(files)+1>CAPTURE_MAX_FILES):
            oldest=files.pop(0)
            try:
                oldest.unlink();removed+=1
            except OSError:break
        return removed

    def open_capture_dir(self):
        CAPTURE_DIR.mkdir(parents=True,exist_ok=True);os.startfile(str(CAPTURE_DIR))


if __name__=="__main__":
    APP_DIR.mkdir(parents=True,exist_ok=True)
    LocalWatcher().mainloop()
