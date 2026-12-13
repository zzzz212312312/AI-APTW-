import copy
import csv
import json
import logging
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace

import httpx
import pytest
from pydantic import ValidationError

from app.services.ai_archive import read_ai_analysis, write_ai_analysis
from app.schemas.ai import validate_ai_analysis
from app.services.ai_agent import AIAgent
from app.services.ai_tools import EvidenceTools, sanitize
from app.services.llm import DeepSeekClient, LLMError

RUN_ID = "run-ai-test"


def _settings() -> SimpleNamespace:
    return SimpleNamespace(
        deepseek_api_key="test-secret-key",
        deepseek_base_url="https://api.deepseek.test",
        deepseek_model="deepseek-chat",
        deepseek_timeout_seconds=2.0,
        deepseek_max_retries=0,
        ai_max_steps=6,
        ai_max_tokens=500,
        ai_total_timeout_seconds=10.0,
    )


def _run() -> SimpleNamespace:
    return SimpleNamespace(
        run_id=RUN_ID,
        scenario_id=1,
        env_id=2,
        status="SUCCESS",
        params_json={"threads": 5, "ramp": 2, "duration": 20},
        started_at=None,
        finished_at=None,
        created_at=datetime(2026, 1, 1, tzinfo=timezone.utc),
    )


def _write_jtl(data_dir: Path) -> None:
    run_dir = data_dir / "runs" / RUN_ID
    run_dir.mkdir(parents=True)
    with (run_dir / "result.jtl").open("w", encoding="utf-8", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(["timeStamp", "elapsed", "label", "success", "responseCode"])
        for i in range(10):
            failed = i in (4, 8)
            label = "warmup" if i < 3 else ("login" if i % 2 else "cart")
            writer.writerow(
                [
                    1_700_000_000_000 + i * 1000,
                    100 + i * 10,
                    label,
                    "false" if failed else "true",
                    "500" if failed else "200",
                ]
            )


def _tools(tmp_path: Path, run=None) -> EvidenceTools:
    _write_jtl(tmp_path)
    return EvidenceTools(run or _run(), str(tmp_path), scenario_name="demo", environment_name="local")


def _tool_call(name="get_run_summary", args=None, call_id="call-1") -> dict:
    return {
        "id": call_id,
        "type": "function",
        "function": {"name": name, "arguments": json.dumps(args or {})},
    }


def _final_content(ref="E001") -> str:
    return json.dumps(
        {
            "summary": "真实指标摘要 token=supersecret",
            "severity": "INFO",
            "findings": [
                {
                    "id": "F001",
                    "title": "指标结论",
                    "severity": "INFO",
                    "detail": "稳定段指标已读取",
                    "recommendation": "持续观察",
                    "evidence_refs": [ref],
                },
                {
                    "id": "F002",
                    "title": "采样结论",
                    "severity": "INFO",
                    "detail": "采样器数据见证据",
                    "recommendation": "结合证据核查",
                    "evidence_refs": [ref],
                },
            ],
        },
        ensure_ascii=False,
    )


class FakeLLM:
    model = "deepseek-chat"

    def __init__(self, responses=None, repeat=None):
        self.responses = iter(responses or [])
        self.repeat = repeat
        self.calls = 0

    def chat(self, messages, tools, timeout_seconds=None):
        self.calls += 1
        response = self.repeat if self.repeat is not None else next(self.responses)
        if isinstance(response, Exception):
            raise response
        return {
            "message": response,
            "usage": {"prompt_tokens": 10, "completion_tokens": 5, "total_tokens": 15},
            "latency_ms": 7,
            "model": "deepseek-chat",
        }


def _success_llm(ref="E001") -> FakeLLM:
    return FakeLLM(
        [
            {"role": "assistant", "content": "", "tool_calls": [_tool_call()]},
            {"role": "assistant", "content": _final_content(ref)},
        ]
    )


def test_recursive_sanitize_masks_nested_secrets() -> None:
    payload = {
        "token": "abc123",
        "nested": {
            "password": "pw123",
            "text": "Bearer abc.def 手机13800138000 https://example.test?a=1&b=2",
            "normal": "ok",
        },
        "items": [{"api-key": "key123"}],
    }
    cleaned = sanitize(payload)
    assert cleaned["token"] == "[REDACTED]"
    assert cleaned["nested"]["password"] == "[REDACTED]"
    assert cleaned["nested"]["normal"] == "ok"
    assert cleaned["items"][0]["api-key"] == "[REDACTED]"
    serialized = json.dumps(cleaned)
    for secret in ("abc123", "pw123", "abc.def", "13800138000", "a=1", "b=2", "key123"):
        assert secret not in serialized


def test_stable_sampler_and_error_aggregation(tmp_path: Path) -> None:
    tools = _tools(tmp_path)
    slow = tools.execute("top_slow_samplers", {})
    errors = tools.execute("get_error_breakdown", {})

    assert slow["window"]["sample_count"] == 7
    assert sum(item["samples"] for item in slow["samplers"]) == 7
    assert {item["label"] for item in slow["samplers"]}.isdisjoint({"warmup"})
    assert errors["stable_samples"] == 7
    assert errors["total_errors"] == 2
    assert errors["errors"][0]["response_code"] == "500"


def test_query_metrics_returns_aggregates_only(tmp_path: Path, monkeypatch) -> None:
    run = _run()
    run.started_at = datetime(2026, 1, 1, tzinfo=timezone.utc)
    run.finished_at = datetime(2026, 1, 1, 0, 1, tzinfo=timezone.utc)
    tools = _tools(tmp_path, run)
    monkeypatch.setattr(
        "app.services.ai_tools.metrics.query_range",
        lambda *args: [
            {"timestamp": 1.0, "value": 10.0},
            {"timestamp": 2.0, "value": 20.0},
            {"timestamp": 3.0, "value": 30.0},
        ],
    )
    result = tools.execute("query_metrics", {"metric": "tps"})
    assert result == {"metric": "tps", "count": 3, "min": 10.0, "max": 30.0, "avg": 20.0, "latest": 30.0}
    assert "series" not in result


def _valid_payload() -> dict:
    finding = {
        "id": "F001",
        "title": "指标结论",
        "severity": "INFO",
        "detail": "详情",
        "recommendation": "建议",
        "evidence_refs": ["E001"],
    }
    return {
        "schema_version": "1.0",
        "run_id": RUN_ID,
        "generated_at": "2026-01-01T00:00:00+00:00",
        "source": "deepseek",
        "model": "deepseek-chat",
        "summary": "摘要",
        "degraded": False,
        "fallback_reason": None,
        "severity": "INFO",
        "findings": [finding, {**finding, "id": "F002"}],
        "evidence": {"E001": {"tool": "get_run_summary", "args": {}, "data": {"tps": 10}}},
        "tool_trace": [],
        "usage": {},
    }


@pytest.mark.parametrize(
    "mutate",
    [
        lambda p: p.update(findings=[]),
        lambda p: p.update(findings=p["findings"][:1]),
        lambda p: p["findings"][0].update(severity="ERROR"),
        lambda p: p.update(summary=" "),
        lambda p: p["findings"][0].update(title=""),
        lambda p: p["findings"][0].update(detail=""),
        lambda p: p["findings"][0].update(recommendation=""),
        lambda p: p["findings"][0].update(evidence_refs=[]),
        lambda p: p["findings"][0].update(evidence_refs=["E999"]),
        lambda p: p["findings"][0].update(title="x" * 81)
    ],
    ids=[
        "empty-findings",
        "one-finding",
        "invalid-severity",
        "empty-summary",
        "empty-title",
        "empty-detail",
        "empty-recommendation",
        "empty-refs",
        "unknown-ref",
        "title-too-long"
    ],
)
def test_schema_rejects_invalid_output(mutate) -> None:
    payload = copy.deepcopy(_valid_payload())
    mutate(payload)
    with pytest.raises(ValidationError):
        validate_ai_analysis(payload)


def test_agent_tool_loop_success_and_atomic_archive(tmp_path: Path) -> None:
    llm = _success_llm()
    result = AIAgent(_tools(tmp_path), llm, _settings()).run()

    assert result["source"] == "deepseek"
    assert len(result["findings"]) == 2
    assert result["evidence"]["E001"]["tool"] == "get_run_summary"
    assert result["usage"]["total_tokens"] == 30
    assert result["usage"]["latency_ms"] == 14
    assert result["usage"]["model_calls"] == 2

    path = write_ai_analysis(result, str(tmp_path))
    loaded = read_ai_analysis(RUN_ID, str(tmp_path))
    assert path.name == f"{RUN_ID}.ai.json"
    assert loaded == result
    assert not list(path.parent.glob("*.tmp"))
    archived = path.read_text(encoding="utf-8")
    assert "supersecret" not in archived
    assert "test-secret-key" not in archived


def test_agent_unknown_ref_uses_rule_fallback(tmp_path: Path) -> None:
    result = AIAgent(_tools(tmp_path), _success_llm("E999"), _settings()).run()
    assert result["source"] == "rule_fallback"
    assert result["degraded"] is True
    assert "Schema" in result["fallback_reason"]
    assert len(result["findings"]) >= 2
    for finding in result["findings"]:
        assert set(finding["evidence_refs"]) <= set(result["evidence"])


@pytest.mark.parametrize(
    "llm,reason",
    [
        (FakeLLM([LLMError("timeout")]), "超时"),
        (FakeLLM([{"role": "assistant", "content": "not-json"}]), "JSON"),
    ],
    ids=["timeout", "invalid-json"],
)
def test_agent_timeout_and_invalid_json_fallback(tmp_path: Path, llm, reason) -> None:
    result = AIAgent(_tools(tmp_path), llm, _settings()).run()
    assert result["source"] == "rule_fallback"
    assert reason in result["fallback_reason"]
    assert len(result["findings"]) >= 2


def test_agent_six_step_exhaustion_falls_back(tmp_path: Path) -> None:
    llm = FakeLLM(repeat={"role": "assistant", "content": "", "tool_calls": [_tool_call()]})
    result = AIAgent(_tools(tmp_path), llm, _settings()).run()
    assert llm.calls == 6
    assert result["source"] == "rule_fallback"
    assert "6 步" in result["fallback_reason"]
    assert len(result["tool_trace"]) == 4


def test_deepseek_client_mock_transport_and_safe_logs(caplog) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.headers["Authorization"] == "Bearer test-secret-key"
        return httpx.Response(
            200,
            json={
                "model": "deepseek-chat",
                "choices": [{"message": {"role": "assistant", "content": _final_content()}}],
                "usage": {"prompt_tokens": 3, "completion_tokens": 2, "total_tokens": 5},
            },
        )

    with caplog.at_level(logging.INFO):
        result = DeepSeekClient(_settings(), httpx.MockTransport(handler)).chat([], [])
    assert result["usage"]["total_tokens"] == 5
    assert "test-secret-key" not in caplog.text
