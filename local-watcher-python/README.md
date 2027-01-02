# Gate Smart Trader Local 6.1（Python）

Windows 本地助手第一阶段：API连通性、币种列表接口、AiCoin窗口检测与截图。

## 运行

```bat
python -m pip install -r requirements.txt
run.bat
```

默认 API：`https://gate-smart-trader.pages.dev/api/aicoin`。API密钥继续保存在 Cloudflare Pages 环境变量中，本地程序不保存或请求用户的 AiCoin Secret。

## 当前范围

- `type=status` 检测服务端配置与套餐权限。
- `type=coins` 读取币种列表。
- 检查标题包含 AiCoin 的桌面窗口并保存截图到 `%LOCALAPPDATA%\GateSmartTrader\captures\latest.png`。
- HTTPS 保留证书验证；requests 使用系统/环境默认代理发现（当前无代理时直接连接）。
- 当前尚未加入OCR、自动轮询、策略信号和下单功能。窗口遮挡时截图可能包含遮挡内容；窗口最小化时不截图。

## 安全

不读取登录凭证、Cookie 或本地交易所会话，不自动下单，不关闭 TLS 证书验证。API 请求通过现有 Cloudflare 后端转发。
