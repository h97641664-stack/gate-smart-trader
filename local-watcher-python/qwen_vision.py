from __future__ import annotations

import base64
import io
import json
from pathlib import Path
from typing import Any

import requests
from PIL import Image


class QwenVisionError(RuntimeError):
    pass


class QwenVisionClient:
    """OpenAI-compatible local vision client for LocModel."""

    def __init__(self, base_url: str = "http://127.0.0.1:8686/v1", timeout: int = 600):
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout
        self.session = requests.Session()

    def list_models(self) -> list[dict[str, Any]]:
        try:
            response = self.session.get(self.base_url + "/models", timeout=15)
            response.raise_for_status()
            payload = response.json()
        except requests.RequestException as exc:
            raise QwenVisionError(f"连接LocModel失败：{exc}") from exc
        except ValueError as exc:
            raise QwenVisionError("LocModel /models 返回的不是有效JSON") from exc
        data = payload.get("data", []) if isinstance(payload, dict) else []
        if not isinstance(data, list):
            raise QwenVisionError("模型列表格式不正确")
        return data

    @staticmethod
    def _image_data_url(image_path: str | Path, max_side: int = 768) -> str:
        path = Path(image_path)
        if not path.is_file():
            raise QwenVisionError(f"截图不存在：{path}")
        try:
            with Image.open(path) as source:
                image = source.convert("RGB")
                image.thumbnail((max_side, max_side), Image.Resampling.LANCZOS)
                buffer = io.BytesIO()
                image.save(buffer, format="JPEG", quality=78, optimize=True)
                encoded = base64.b64encode(buffer.getvalue()).decode("ascii")
                return "data:image/jpeg;base64," + encoded
        except Exception as exc:
            raise QwenVisionError(f"截图预处理失败：{exc}") from exc

    def analyze_chart(self, image_path: str | Path, model: str, symbol: str,
                      quant_summary: dict[str, Any] | None = None) -> dict[str, Any]:
        if not model.strip():
            raise QwenVisionError("请先从LocModel模型列表中选择Qwen模型")
        image_url = self._image_data_url(image_path)
        instructions = {
            "role": "system",
            "content": (
                "你是加密货币K线图视觉分析助手。只分析图像中实际可见的信息，不得猜测看不清的价格或指标数值。"
                "无法确认的字段必须写null，并降低confidence。你不负责最终下单决策。"
                "必须返回一个JSON对象，不要使用Markdown代码围栏。字段："
                "trend(上涨/下跌/震荡/无法判断), timeframe(可见周期或null), "
                "visible_symbol(可见交易对或null), candle_structure(简短描述), "
                "ema_observation(简短描述或null), volume_observation(简短描述或null), "
                "macd_observation(简短描述或null), rsi_observation(简短描述或null), "
                "support_resistance(数组), patterns(数组), "
                "visual_bias(偏多/偏空/中性/无法判断), conflicts(数组), "
                "confidence(0到1数字), limitations(数组), summary(不超过120字)。"
                "不要编造ENTRY、STOP、TP价格；不要把视觉判断当成实时行情事实。"
            ),
        }
        user_text = (
            f"当前待分析合约：{symbol}。请观察这张AiCoin完整交易窗口截图，重点分析K线主图、"
            "均线、成交量、MACD和RSI。请指出图表周期（只有看得清时才填写）。"
            "同时检查下列独立量化数据，但不要让数据覆盖你对截图本身的观察："
            + json.dumps(quant_summary or {}, ensure_ascii=False)
        )
        payload = {
            "model": model.strip(),
            "temperature": 0.1,
            "max_tokens": 240,
            "stream": True,
            "messages": [
                instructions,
                {
                    "role": "user",
                    "content": [
                        {"type": "text", "text": user_text},
                        {"type": "image_url", "image_url": {"url": image_url}},
                    ],
                },
            ],
        }
        try:
            response = self.session.post(
                self.base_url + "/chat/completions",
                json=payload,
                timeout=(15, self.timeout),
                stream=True,
            )
            response.raise_for_status()
            content_type = response.headers.get("Content-Type", "").lower()
            if "text/event-stream" in content_type:
                chunks: list[str] = []
                for line in response.iter_lines(decode_unicode=True):
                    if not line:
                        continue
                    if isinstance(line, bytes):
                        line = line.decode("utf-8", errors="replace")
                    line = line.strip()
                    if not line.startswith("data:"):
                        continue
                    data = line[5:].strip()
                    if data == "[DONE]":
                        break
                    try:
                        event = json.loads(data)
                    except ValueError:
                        continue
                    choices = event.get("choices", []) if isinstance(event, dict) else []
                    if not choices:
                        continue
                    delta = choices[0].get("delta", {}) or {}
                    piece = delta.get("content", "")
                    if isinstance(piece, list):
                        piece = "".join(
                            part.get("text", "") for part in piece if isinstance(part, dict)
                        )
                    if isinstance(piece, str) and piece:
                        chunks.append(piece)
                result = {"choices": [{"message": {"content": "".join(chunks)}}]}
            else:
                result = response.json()
        except requests.Timeout as exc:
            raise QwenVisionError("Qwen视觉分析超时，请检查模型是否仍在运行") from exc
        except requests.RequestException as exc:
            detail = ""
            if getattr(exc, "response", None) is not None:
                detail = exc.response.text[:500]
            raise QwenVisionError(f"LocModel聊天接口请求失败：{exc} {detail}") from exc
        except ValueError as exc:
            raise QwenVisionError("LocModel聊天接口返回非JSON内容") from exc

        try:
            text = result["choices"][0]["message"]["content"]
            if isinstance(text, list):
                text = "".join(part.get("text", "") for part in text if isinstance(part, dict))
            text = str(text).strip()
        except (KeyError, IndexError, TypeError) as exc:
            raise QwenVisionError("模型响应结构不符合OpenAI兼容格式") from exc

        cleaned = text.removeprefix("```json").removeprefix("```").removesuffix("```").strip()
        try:
            parsed = json.loads(cleaned)
            if not isinstance(parsed, dict):
                raise ValueError("JSON根节点不是对象")
            return {"analysis": parsed, "raw": text}
        except (ValueError, json.JSONDecodeError):
            return {
                "analysis": {
                    "trend": "无法判断",
                    "visual_bias": "无法判断",
                    "confidence": 0,
                    "limitations": ["模型未按要求返回有效JSON"],
                    "summary": text[:500],
                },
                "raw": text,
                "parse_warning": True,
            }
