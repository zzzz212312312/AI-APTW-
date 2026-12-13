import base64
from types import SimpleNamespace

import pytest

from app.services import alert as alert_service
from app.services.alert import (
    AlertError,
    build_message,
    feishu_sign,
    rule_matches,
    send_feishu,
)


def _rule(**kwargs) -> SimpleNamespace:
    defaults = {"enabled": True, "scenario_id": None, "min_level": "WARN"}
    return SimpleNamespace(**{**defaults, **kwargs})


def _report(verdict: str = "FAIL") -> dict:
    return {
        "verdict": verdict,
        "scenario_name": "demo",
        "env_name": "docker-local",
        "compare": {
            "diffs": [
                {
                    "label": "P95",
                    "status": "WARN",
                    "baseline": 80.0,
                    "current": 100.0,
                    "delta_pct": 0.25,
                },
                {
                    "label": "TPS",
                    "status": "PASS",
                    "baseline": 100.0,
                    "current": 100.0,
                    "delta_pct": 0.0,
                },
            ]
        },
    }


def test_rule_matches_level_threshold() -> None:
    rule = _rule(min_level="WARN")
    assert not rule_matches(rule, 2, "PASS")
    assert rule_matches(rule, 2, "WARN")
    assert rule_matches(rule, 2, "FAIL")
    assert not rule_matches(_rule(min_level="FAIL"), 2, "WARN")
    assert rule_matches(_rule(min_level="PASS"), 2, "PASS")


def test_rule_matches_scenario_and_enabled() -> None:
    assert not rule_matches(_rule(enabled=False), 2, "FAIL")
    assert rule_matches(_rule(scenario_id=2), 2, "FAIL")
    assert not rule_matches(_rule(scenario_id=3), 2, "FAIL")
    assert not rule_matches(_rule(), 2, None)


def test_build_message_contains_keyword_run_and_link() -> None:
    run = SimpleNamespace(run_id="run-alert-001")
    message = build_message(run, _report(), "http://localhost:8081/report")

    card = message["card"]
    title = card["header"]["title"]["content"]
    assert "PerfPilot" in title
    assert card["header"]["template"] == "red"

    elements_text = str(card["elements"])
    assert "run-alert-001" in elements_text
    assert "http://localhost:8081/report" in elements_text
    assert "P95" in elements_text
    assert "各项指标均在阈值内" not in elements_text


def test_feishu_sign_is_stable_base64_sha256() -> None:
    sign1 = feishu_sign("secret", "1700000000")
    sign2 = feishu_sign("secret", "1700000000")
    assert sign1 == sign2
    assert len(base64.b64decode(sign1)) == 32


def test_send_feishu_requires_webhook() -> None:
    with pytest.raises(AlertError):
        send_feishu("", "", {})


def test_send_feishu_raises_on_feishu_error(monkeypatch: pytest.MonkeyPatch) -> None:
    class FakeResponse:
        def raise_for_status(self) -> None:
            return None

        def json(self) -> dict:
            return {"code": 19021, "msg": "keyword not found"}

    class FakeClient:
        def __init__(self, *args, **kwargs) -> None:
            pass

        def __enter__(self):
            return self

        def __exit__(self, *args) -> None:
            return None

        def post(self, url, json):
            return FakeResponse()

    monkeypatch.setattr(alert_service.httpx, "Client", FakeClient)

    with pytest.raises(AlertError, match="keyword"):
        send_feishu("https://open.feishu.cn/hook", "", {"msg_type": "text"})
