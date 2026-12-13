"""DeepSeek OpenAI 兼容客户端：有限重试，异常与日志均不包含敏感内容。"""

import logging
from time import perf_counter

import httpx

from app.core.config import get_settings

logger = logging.getLogger(__name__)


class LLMError(RuntimeError):
    def __init__(self, code: str, retryable: bool = False):
        super().__init__(code)
        self.code = code
        self.retryable = retryable


class DeepSeekClient:
    def __init__(self, settings=None, transport: httpx.BaseTransport | None = None):
        self.settings = settings or get_settings()
        self.transport = transport

    @property
    def model(self) -> str:
        return self.settings.deepseek_model

    def chat(
        self,
        messages: list[dict],
        tools: list[dict],
        timeout_seconds: float | None = None,
    ) -> dict:
        if not self.settings.deepseek_api_key:
            raise LLMError("api_key_missing")

        timeout = self.settings.deepseek_timeout_seconds
        if timeout_seconds is not None:
            timeout = min(timeout, timeout_seconds)
        if timeout <= 0:
            raise LLMError("timeout")

        url = f"{self.settings.deepseek_base_url.rstrip('/')}/chat/completions"
        payload = {
            "model": self.settings.deepseek_model,
            "messages": messages,
            "tools": tools,
            "tool_choice": "auto",
            "temperature": 0.1,
            "max_tokens": self.settings.ai_max_tokens,
        }
        headers = {
            "Authorization": f"Bearer {self.settings.deepseek_api_key}",
            "Content-Type": "application/json",
        }

        started = perf_counter()
        max_retries = max(int(self.settings.deepseek_max_retries), 0)
        for attempt in range(max_retries + 1):
            try:
                with httpx.Client(timeout=timeout, transport=self.transport) as client:
                    response = client.post(url, headers=headers, json=payload)
                    response.raise_for_status()
                    data = response.json()
                message = data["choices"][0]["message"]
                if not isinstance(message, dict):
                    raise ValueError("message is not an object")
                usage = data.get("usage") or {}
                latency_ms = round((perf_counter() - started) * 1000)
                logger.info(
                    "DeepSeek 请求完成 model=%s status=200 latency_ms=%s",
                    self.settings.deepseek_model,
                    latency_ms,
                )
                return {
                    "message": message,
                    "usage": {
                        key: int(usage.get(key) or 0)
                        for key in ("prompt_tokens", "completion_tokens", "total_tokens")
                    },
                    "latency_ms": latency_ms,
                    "model": data.get("model") or self.settings.deepseek_model,
                }
            except httpx.HTTPStatusError as exc:
                code = f"http_{exc.response.status_code}"
                retryable = exc.response.status_code == 429 or exc.response.status_code >= 500
                error = LLMError(code, retryable)
            except httpx.TimeoutException:
                error = LLMError("timeout", True)
            except httpx.RequestError:
                error = LLMError("network_error", True)
            except (KeyError, IndexError, TypeError, ValueError):
                error = LLMError("invalid_response")

            if not error.retryable or attempt >= max_retries:
                latency_ms = round((perf_counter() - started) * 1000)
                logger.warning(
                    "DeepSeek 请求失败 code=%s latency_ms=%s", error.code, latency_ms
                )
                raise error from None

        raise LLMError("request_failed")
