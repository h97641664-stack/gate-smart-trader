# Gate Smart Trader Local 7.3（Python）

Windows 本地盯盘助手：Gate行情量化分析 + LocModel本地Qwen视觉复核。只提供分析提醒，不自动下单。

## 运行
```bat
python -m pip install -r requirements.txt
run.bat
```

默认 Gate API：`https://gate-smart-trader.pages.dev/api/market`  
默认 LocModel API：`http://127.0.0.1:8686/v1`

## Local 7.3 新增：Qwen视觉接入
- 通过LocModel的OpenAI兼容接口读取`/v1/models`模型列表，用户在界面选择实际模型ID。
- 使用`/v1/chat/completions`多模态消息，将AiCoin截图以JPEG data URL发送给本地Qwen；优先使用SSE流式接收，非流式响应自动兼容回退。
- 截图最长边缩放到768像素，并压缩为JPEG，降低GTX 1660 3GB的图像输入压力。
- 单次输出上限调整为240 tokens，温度0.1；连接超时15秒、生成读取超时最长600秒，减少冗长输出和中途断流。\n- Qwen输出结构化JSON：趋势、周期、可见币种、K线结构、均线观察、成交量、MACD、RSI、支撑阻力、形态、视觉倾向、置信度和识别限制。
- Qwen只分析AiCoin当前截图对应的图表；BTC、ETH及市场候选仍由Gate K线量化模块分析。
- Qwen结论作为视觉复核和解释，不可单独触发交易信号，不得覆盖Python量化结果和风险规则。
- Qwen请求失败或输出格式异常时，保留本轮量化报告，并明确记录视觉分析失败。
- 界面可修改LocModel API地址、读取模型列表、选择模型以及关闭Qwen视觉分析。
- 默认API地址为本机回环地址；局域网地址仅在确有需要时手动填写。不要将本地模型端口暴露到公网。

## Local 7.2原有功能
- Gate全市场USDT永续ticker每15秒更新。
- 按24h成交额筛选最多3个合约，每180秒扫描15m入场条件和1h趋势过滤。
- EMA20/EMA50、MACD、RSI、近20根K线突破、成交量放大；85分规则门槛。
- ATR参考止损、TP1/TP2、风险预算和模拟信号监控。
- 每5分钟先截取AiCoin主窗口，截图成功后才启动本轮分析。
- BTC、ETH和AiCoin标题识别出的当前合约写入本地报告。
- 截图保留latest.png和时间戳历史文件；目录超过250MB或120张历史截图时清理最旧文件。
- API通过Windows curl.exe + HTTP/1.1访问Gate云端行情接口，保留TLS证书验证。

## 重要限制
- Qwen是否支持当前LocModel构建中的图片输入，必须通过实际截图调用验证；`/models`成功不代表视觉接口一定可用。
- 视觉模型可能误读图表、周期、指标和形态；看不清的数值不应作为事实。精确指标由Python从K线计算。
- 当前Qwen使用AiCoin窗口截图，不代表能读取盘口深度或隐藏数据。
- 量化信号为规则评分，不代表胜率；策略尚需独立样本外回测和模拟观察。
- 不读取Gate真实账户持仓，不自动下单。止盈止损监控为本地模拟参考。
- 本版本每5分钟调度分析，但量化周期仍为15m和1h，不等于5m策略。

报告目录：`%LOCALAPPDATA%\GateSmartTrader\reports`  
截图目录：`%LOCALAPPDATA%\GateSmartTrader\captures`
