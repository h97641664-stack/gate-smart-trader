# Gate Smart Trader Local 6.0.1

Windows 本地采集器第一阶段。使用 .NET 8 WinForms，无需安装 Python。

## 当前能力
- 自动查找标题包含 AiCoin 的可见窗口。
- 每 2.5 秒采集一次窗口图像，保存到 `%LOCALAPPDATA%\GateSmartTrader\captures\latest.png`。
- 检查现有 Cloudflare AiCoin API 代理的状态。
- 在 API 可用时测试市场列表接口。
- 不读取账号密码、Cookie 或 API Secret；不自动下单，不生成交易信号。

## 运行
需要 Windows 10/11 x64。发布版为 self-contained single-file EXE，不要求用户安装 .NET Runtime。

## 注意
第一版使用窗口图像采集验证链路；当前尚未加入 OCR、盘口识别和交易策略。客户端被最小化时会暂停采集；窗口被遮挡时截图结果可能受系统图形渲染方式影响。
