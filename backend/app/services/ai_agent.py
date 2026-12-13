"""DeepSeek 工具循环、服务端证据目录与可验证的规则降级。"""

import json
import logging
from datetime import datetime, timezone
from time import monotonic

from pydantic import ValidationError

from app.core.config import get_settings
from app.schemas.ai import validate_ai_analysis
from app.services.ai_tools import TOOL_SPECS, EvidenceTools, sanitize
from app.services.llm import LLMError
from app.services.report import ReportError

logger = logging.getLogger(__name__)

_SYSTEM_PROMPT = """你是性能测试分析助手。所有结论必须来自当前 Run 的只读工具数据，禁止猜测根因。
先调用 get_run_summary 和 compare_with_baseline，再按需调用 top_slow_samplers、get_error_breakdown、query_metrics。
每轮最多发起 2 个工具调用，不得重复调用同一个工具；拿到足够证据后立即输出最终 JSON，不必调用全部工具。
工具消息会给出 E001 等证据编号。最终不再调用工具，只输出一个 JSON 对象，不要 Markdown：
{"summary":"整体结论","severity":"INFO|WARN|FAIL","findings":[{"id":"F001","title":"简短标题","severity":"INFO|WARN|FAIL","detail":"基于真实数值的分析","recommendation":"可执行建议","evidence_refs":["E001"]}]}
至少输出 2 条 findings；每条至少引用一个真实证据编号。没有异常时使用 INFO，不得编造瓶颈、token 或性能结论。"""

_REASON_TEXT = {
    "api_key_missing": "未配置 DeepSeek API Key，已使用本地规则分析",
    "timeout": "DeepSeek 请求或工具编排超时，已使用本地规则分析",
    "network_error": "DeepSeek 网络请求失败，已使用本地规则分析",
    "invalid_response": "DeepSeek 响应结构无效，已使用本地规则分析",
    "invalid_model_json": "模型最终输出不是合法 JSON，已使用本地规则分析",
    "schema_validation_failed": "模型输出或证据引用未通过 Schema 校验，已使用本地规则分析",
    "unknown_tool": "模型请求了未知工具，已使用本地规则分析",
    "invalid_tool_arguments": "模型工具参数不合法，已使用本地规则分析",
    "step_limit_exhausted": "模型在 6 步内未形成合格结论，已使用本地规则分析",
    "agent_error": "AI 编排失败，已使用本地规则分析",
}


class AIAgentError(RuntimeError):
    pass


class AIAgent:
    def __init__(self, tools: EvidenceTools, llm_client, settings=None):
        self.tools = tools
        self.llm = llm_client
        self.settings = settings or get_settings()
        self.evidence: dict[str, dict] = {}
        self.trace: list[dict] = []
        self.usage = {
            "prompt_tokens": 0,
            "completion_tokens": 0,
            "total_tokens": 0,
            "latency_ms": 0,
            "model_calls": 0,
            "tool_calls": 0,
        }

    def run(self) -> dict:
        try:
            return self._run_model()
        except ReportError:
            raise
        except LLMError as exc:
            return self._rule_fallback(exc.code)
        except AIAgentError as exc:
            return self._rule_fallback(str(exc))
        except ValidationError:
            return self._rule_fallback("schema_validation_failed")
        except TimeoutError:
            return self._rule_fallback("timeout")
        except Exception as exc:
            logger.warning("AI 编排异常 type=%s", type(exc).__name__)
            return self._rule_fallback("agent_error")

    def _run_model(self) -> dict:
        max_steps = min(max(int(self.settings.ai_max_steps), 1), 6)
        deadline = monotonic() + float(self.settings.ai_total_timeout_seconds)
        messages = [
            {"role": "system", "content": _SYSTEM_PROMPT},
            {
                "role": "user",
                "content": f"分析当前压测任务 {self.tools.run.run_id}。只能使用已绑定的只读工具。",
            },
        ]
        model_name = self.llm.model

        for step in range(1, max_steps + 1):
            remaining = deadline - monotonic()
            if remaining <= 0:
                raise AIAgentError("timeout")
            response = self.llm.chat(
                messages=messages,
                tools=TOOL_SPECS,
                timeout_seconds=remaining,
            )
            self._merge_usage(response)
            model_name = response.get("model") or model_name
            message = response["message"]
            messages.append(message)
            tool_calls = message.get("tool_calls") or []

            if not tool_calls:
                content = message.get("content")
                if not isinstance(content, str) or not content.strip():
                    raise AIAgentError("invalid_model_json")
                parsed = self._parse_json(content)
                self.usage["tool_calls"] = len(self.trace)
                candidate = sanitize(
                    {
                        "schema_version": "1.0",
                        "run_id": self.tools.run.run_id,
                        "generated_at": datetime.now(timezone.utc).isoformat(),
                        "source": "deepseek",
                        "model": model_name,
                        "summary": parsed.get("summary"),
                        "degraded": False,
                        "fallback_reason": None,
                        "severity": parsed.get("severity"),
                        "findings": parsed.get("findings"),
                        "evidence": self.evidence,
                        "tool_trace": self.trace,
                        "usage": self.usage,
                    }
                )
                return validate_ai_analysis(candidate)

            logger.info(
                "DeepSeek 工具请求 step=%s requested=%s completed=%s",
                step,
                len(tool_calls),
                len(self.trace),
            )
            if len(self.trace) + len(tool_calls) > max_steps:
                raise AIAgentError("step_limit_exhausted")
            for call in tool_calls:
                name, args = self._parse_tool_call(call)
                try:
                    data = self.tools.execute(name, args)
                except ReportError:
                    raise
                except ValueError as exc:
                    code = str(exc) if str(exc) in _REASON_TEXT else "invalid_tool_arguments"
                    raise AIAgentError(code) from None
                except Exception as exc:
                    logger.warning("AI 工具执行失败 tool=%s type=%s", name, type(exc).__name__)
                    raise AIAgentError("agent_error") from None

                ref = self._register_evidence(step, name, args, data)
                messages.append(
                    {
                        "role": "tool",
                        "tool_call_id": call.get("id") or f"call-{step}-{len(self.trace)}",
                        "name": name,
                        "content": json.dumps(
                            {"evidence_ref": ref, "data": data}, ensure_ascii=False
                        ),
                    }
                )

        raise AIAgentError("step_limit_exhausted")

    @staticmethod
    def _parse_json(content: str) -> dict:
        text = content.strip()
        if text.startswith("```json") and text.endswith("```"):
            text = text[7:-3].strip()
        elif text.startswith("```") and text.endswith("```"):
            text = text[3:-3].strip()
        try:
            parsed = json.loads(text)
        except (json.JSONDecodeError, TypeError):
            raise AIAgentError("invalid_model_json") from None
        if not isinstance(parsed, dict):
            raise AIAgentError("invalid_model_json")
        return parsed

    @staticmethod
    def _parse_tool_call(call: dict) -> tuple[str, dict]:
        try:
            name = call["function"]["name"]
            raw_args = call["function"].get("arguments") or "{}"
            args = json.loads(raw_args) if isinstance(raw_args, str) else raw_args
        except (KeyError, TypeError, json.JSONDecodeError):
            raise AIAgentError("invalid_tool_arguments") from None
        if not isinstance(name, str) or not isinstance(args, dict):
            raise AIAgentError("invalid_tool_arguments")
        return name, args

    def _merge_usage(self, response: dict) -> None:
        usage = response.get("usage") or {}
        for key in ("prompt_tokens", "completion_tokens", "total_tokens"):
            self.usage[key] += int(usage.get(key) or 0)
        self.usage["latency_ms"] += int(response.get("latency_ms") or 0)
        self.usage["model_calls"] += 1

    def _register_evidence(self, step: int, name: str, args: dict, data: dict) -> str:
        ref = f"E{len(self.evidence) + 1:03d}"
        safe_args = sanitize(args)
        self.evidence[ref] = {"tool": name, "args": safe_args, "data": sanitize(data)}
        self.trace.append(
            {
                "step": step,
                "tool": name,
                "args": safe_args,
                "status": "ok",
                "evidence_ref": ref,
            }
        )
        return ref

    def _rule_fallback(self, reason: str) -> dict:
        self.evidence = {}
        self.trace = []
        fixed_tools = [
            "get_run_summary",
            "compare_with_baseline",
            "top_slow_samplers",
            "get_error_breakdown",
        ]
        results = {}
        for index, name in enumerate(fixed_tools, start=1):
            data = self.tools.execute(name, {})
            ref = self._register_evidence(index, name, {}, data)
            results[name] = (ref, data)

        summary_ref, summary_data = results["get_run_summary"]
        compare_ref, compare_data = results["compare_with_baseline"]
        slow_ref, slow_data = results["top_slow_samplers"]
        error_ref, error_data = results["get_error_breakdown"]
        stable = summary_data["stable"]
        verdict = compare_data.get("verdict")
        first_severity = verdict if verdict in ("WARN", "FAIL") else "INFO"
        metric_text = (
            f"稳定段样本 {stable['total_samples']} 个，TPS {stable['tps_avg']}，"
            f"P95 {stable['rt_p95']} ms，错误率 {stable['error_rate']}。"
        )
        if verdict:
            reasons = "；".join(compare_data.get("reasons") or []) or "各指标门禁结果见证据。"
            compare_text = f"基线门禁结论为 {verdict}。{reasons}"
        else:
            compare_text = compare_data.get("note") or "没有可用基线，本次不做退化判断。"

        samplers = slow_data.get("samplers") or []
        if samplers:
            slowest = samplers[0]
            slow_text = (
                f"稳定段 P95 最高的采样器为 {slowest['label']}，"
                f"P95 {slowest['p95_ms']} ms，样本 {slowest['samples']} 个。"
            )
        else:
            slow_text = "稳定段没有可用的采样器明细。"
        slow_text += f"稳定段失败样本共 {error_data.get('total_errors', 0)} 个。"

        self.usage["tool_calls"] = len(self.trace)
        reason_text = _REASON_TEXT.get(reason)
        if reason_text is None and reason.startswith("http_"):
            reason_text = f"DeepSeek 返回 {reason.removeprefix('http_')}，已使用本地规则分析"
        reason_text = reason_text or _REASON_TEXT["agent_error"]
        candidate = sanitize(
            {
                "schema_version": "1.0",
                "run_id": self.tools.run.run_id,
                "generated_at": datetime.now(timezone.utc).isoformat(),
                "source": "rule_fallback",
                "model": self.settings.deepseek_model,
                "summary": f"{metric_text}{compare_text}",
                "degraded": True,
                "fallback_reason": reason_text,
                "severity": first_severity,
                "findings": [
                    {
                        "id": "F001",
                        "title": "稳定段指标与基线结论",
                        "severity": first_severity,
                        "detail": f"{metric_text}{compare_text}",
                        "recommendation": (
                            "结合慢采样和错误分布核查异常请求，并在相同参数档位下复测。"
                            if first_severity != "INFO"
                            else "保留本次稳定段结果，后续使用相同场景、环境和参数档位持续对比。"
                        ),
                        "evidence_refs": [summary_ref, compare_ref],
                    },
                    {
                        "id": "F002",
                        "title": "慢采样与错误概览",
                        "severity": "INFO",
                        "detail": slow_text,
                        "recommendation": "优先查看证据中的采样器聚合数据，再结合应用日志和监控定位；当前数据不直接证明根因。",
                        "evidence_refs": [slow_ref, error_ref],
                    },
                ],
                "evidence": self.evidence,
                "tool_trace": self.trace,
                "usage": self.usage,
            }
        )
        return validate_ai_analysis(candidate)
