# Gate Smart Trader Local 7.2（Python）

Windows 本地实时监控助手。使用 Gate 公共 USDT 永续行情作为主数据源，AiCoin 桌面窗口仅用于辅助查看与截图。

## 运行
```bat
python -m pip install -r requirements.txt
run.bat
```

默认 Gate API：`https://gate-smart-trader.pages.dev/api/market`  
AiCoin API：`https://gate-smart-trader.pages.dev/api/aicoin`

## Local 7.2 功能
- Gate 全市场 USDT 永续合约 ticker 轮询，默认每 15 秒更新。
- 按 24h 成交额筛选前 3 个合约，每 180 秒获取 15m 与 1h K线并计算策略评分；K线请求串行执行，至少间隔 2.5 秒。
- 策略条件：EMA20/EMA50、MACD柱体、RSI、近20根K线突破、成交量放大；1h趋势作为过滤条件。
- 评分达到 85 分才产生候选信号；提示参考入场、止损、TP1、TP2和风险预算。
- 对信号参考价持续监控止损/止盈触发，并提供桌面提醒。
- 固定每 5 分钟执行一轮：先截取并成功保存 AiCoin 主窗口截图，再启动本轮行情分析；若截图失败则跳过本轮分析，避免把旧截图误当成当前盘面。截图时自动隐藏本地助手，避免助手窗口遮挡K线并被截入。
- 截图保存到 `%LOCALAPPDATA%\\GateSmartTrader\\captures`，同时保留 `latest.png` 和带时间戳的历史截图；目录超过 250 MB 或历史截图超过 120 张时，自动删除最旧的历史截图。
- 每 5 分钟生成 BTC、ETH 和 AiCoin 窗口标题识别出的当前合约分析报告，保存到 `%LOCALAPPDATA%\\GateSmartTrader\\reports`。报告使用 Gate 的 15m/1h K线计算技术评分；这里的“每5分钟”指分析调度频率，并不表示策略只使用5m K线。
- API通过Windows curl.exe + HTTP/1.1访问，保留系统TLS证书验证；遇到429或短暂超时会按15/30秒退避重试。

## 重要限制
- 这是持续轮询监控，不是逐笔WebSocket或毫秒级行情。
- 当前只扫描成交额排名靠前的最多3个USDT永续合约，不是每个合约都运行完整多周期策略。
- 信号和持仓监控是本地模拟参考，不连接Gate账户、不知道你的真实持仓、不自动下单，也不能替代交易所止损单。
- 目前止损/止盈触发依据ticker最新价；策略评分基于最近拉取的K线，需用户在Gate核对。
- AiCoin免费版目前只使用可用的coins/ticker/candles权限；多空比、大单和爆仓数据受套餐限制。
- Gate API字段或网络接口变化时，需根据日志调整解析；首次运行请检查是否成功收到ticker与K线。
- 85分是规则评分阈值，不代表85%胜率。策略未经充分历史与实盘验证，不保证收益。
- 单笔风险预算默认1.5 USDT、杠杆上限显示为5x；仓位数值是估算，不含全部手续费、资金费率与滑点，需自行复核。

## 截图
手动点击截图按钮可立即截图；启动实时监控后每 5 分钟也会自动截图。截图目录为 `%LOCALAPPDATA%\\GateSmartTrader\\captures`，包含 `latest.png` 和历史时间戳图片。目录超过 250 MB 或历史图片超过 120 张时，自动从最旧图片开始清理。分析报告位于 `%LOCALAPPDATA%\\GateSmartTrader\\reports`。AiCoin窗口应保持打开、未最小化，并尽量让当前合约显示在窗口标题中。截图会自动归档，但本版本不具备视觉模型读图能力；分析报告来自 Gate K线数据，不应误认为已自动识别截图中的指标或盘口。
