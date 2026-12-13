"""AI 只读证据工具：固定绑定单个 Run，输出聚合数据并统一脱敏。"""

import re
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from app.services import metrics
from app.services.jtl import _percentile, read_jtl_window
from app.services.report import create_report

MAX_TEXT_LENGTH = 1500
MAX_LIST_ITEMS = 50

_SENSITIVE_PARTS = {"token", "password", "secret", "authorization", "cookie"}
_CAMEL_BOUNDARY = re.compile(r"([a-z0-9])([A-Z])")
_NON_ALNUM = re.compile(r"[^a-z0-9]+")
_SENSITIVE_TEXT = re.compile(
    r"(?i)\b(token|password|secret|authorization|cookie|api[-_]?key)\b"
    r"(\s*[:=]\s*)([^\s,;&]+)"
)
_BEARER = re.compile(r"(?i)\bBearer\s+[A-Za-z0-9._~+/=-]+")
_MOBILE = re.compile(r"(?<!\d)1[3-9]\d{9}(?!\d)")
_QUERY_VALUE = re.compile(r"([?&][^=\s&#]+)=([^&#\s]+)")

TOOL_SPECS = [
    {
        "type": "function",
        "function": {
            "name": "get_run_summary",
            "description": "获取当前 Run 的稳定段与全量聚合指标、参数和稳定窗口",
            "parameters": {"type": "object", "properties": {}, "additionalProperties": False},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "compare_with_baseline",
            "description": "获取当前 Run 与同场景同环境最新基线的对比及门禁结论",
            "parameters": {"type": "object", "properties": {}, "additionalProperties": False},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "top_slow_samplers",
            "description": "按稳定段 label 聚合响应时间并返回 P95 最慢的 5 个采样器",
            "parameters": {"type": "object", "properties": {}, "additionalProperties": False},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_error_breakdown",
            "description": "按稳定段 label 和 responseCode 聚合失败样本",
            "parameters": {"type": "object", "properties": {}, "additionalProperties": False},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "query_metrics",
            "description": "查询当前 Run 的 VictoriaMetrics 指标，只返回聚合值而非原始点列",
            "parameters": {
                "type": "object",
                "properties": {
                    "metric": {
                        "type": "string",
                        "enum": ["tps", "rt_avg", "rt_p95", "errors", "threads"],
                    }
                },
                "required": ["metric"],
                "additionalProperties": False,
            },
        },
    },
]


def _clean_text(value: str) -> str:
    value = _BEARER.sub("Bearer [REDACTED]", value)
    value = _SENSITIVE_TEXT.sub(lambda m: f"{m.group(1)}{m.group(2)}[REDACTED]", value)
    value = _MOBILE.sub("[REDACTED]", value)
    value = _QUERY_VALUE.sub(r"\1=[REDACTED]", value)
    return value[:MAX_TEXT_LENGTH]


def _is_sensitive_key(key: str) -> bool:
    normalized = _CAMEL_BOUNDARY.sub(r"\1_\2", key).lower()
    parts = set(filter(None, _NON_ALNUM.split(normalized)))
    compact = normalized.replace("_", "").replace("-", "")
    return bool(parts & _SENSITIVE_PARTS) or "apikey" in compact


def sanitize(value: Any) -> Any:
    """递归脱敏并限制文本、列表和字典规模，用于模型输入与归档证据。"""
    if isinstance(value, dict):
        result = {}
        for key, item in list(value.items())[:MAX_LIST_ITEMS]:
            key_text = str(key)
            result[key_text] = (
                "[REDACTED]" if _is_sensitive_key(key_text) else sanitize(item)
            )
        return result
    if isinstance(value, (list, tuple)):
        return [sanitize(item) for item in value[:MAX_LIST_ITEMS]]
    if isinstance(value, str):
        return _clean_text(value)
    return value


class EvidenceTools:
    def __init__(
        self,
        run,
        data_dir: str,
        baseline=None,
        scenario_name: str | None = None,
        environment_name: str | None = None,
    ):
        self.run = run
        self.data_dir = data_dir
        self.baseline = baseline
        self.scenario_name = scenario_name or str(run.scenario_id)
        self.environment_name = environment_name or str(run.env_id)
        self._report_cache = None

    @classmethod
    def from_db(cls, db, run, data_dir: str):
        from app.models import Baseline, Environment, Scenario

        baseline = (
            db.query(Baseline)
            .filter(Baseline.scenario_id == run.scenario_id, Baseline.env_id == run.env_id)
            .order_by(Baseline.created_at.desc())
            .first()
        )
        scenario = db.get(Scenario, run.scenario_id)
        environment = db.get(Environment, run.env_id)
        return cls(
            run=run,
            data_dir=data_dir,
            baseline=baseline,
            scenario_name=scenario.name if scenario else None,
            environment_name=environment.name if environment else None,
        )

    def _report(self) -> dict:
        if self._report_cache is None:
            self._report_cache = create_report(
                run=self.run,
                scenario_name=self.scenario_name,
                environment_name=self.environment_name,
                baseline=self.baseline,
                data_dir=self.data_dir,
            )
        return self._report_cache

    def _jtl_window(self) -> dict | None:
        try:
            ramp = int((self.run.params_json or {}).get("ramp") or 0)
        except (TypeError, ValueError):
            ramp = 0
        path = Path(self.data_dir) / "runs" / self.run.run_id / "result.jtl"
        return read_jtl_window(path, ramp_seconds=ramp)

    def get_run_summary(self) -> dict:
        report = self._report()
        return {
            "run_id": report["run_id"],
            "status": report["status"],
            "scenario_name": report["scenario_name"],
            "environment_name": report["env_name"],
            "params": report["params"],
            "window": report["window"],
            "stable": report["stable"],
            "overall": report["overall"],
        }

    def compare_with_baseline(self) -> dict:
        report = self._report()
        return {
            "baseline": report["baseline"],
            "compare": report["compare"],
            "verdict": report["verdict"],
            "reasons": report["reasons"],
            "note": report["note"],
            "thresholds": report["thresholds"],
        }

    def top_slow_samplers(self) -> dict:
        data = self._jtl_window()
        if data is None:
            return {"window": None, "samplers": []}

        groups = defaultdict(list)
        for row in data["stable_samples"]:
            groups[row["label"]].append(row)

        items = []
        for label, rows in groups.items():
            elapsed = sorted(row["elapsed"] for row in rows)
            errors = sum(1 for row in rows if not row["success"])
            items.append(
                {
                    "label": label,
                    "samples": len(rows),
                    "avg_ms": round(sum(elapsed) / len(elapsed), 2),
                    "p95_ms": round(_percentile(elapsed, 0.95), 2),
                    "p99_ms": round(_percentile(elapsed, 0.99), 2),
                    "error_rate": round(errors / len(rows), 4),
                }
            )
        items.sort(key=lambda item: (-item["p95_ms"], item["label"]))
        return {"window": data["window"], "samplers": items[:5]}

    def get_error_breakdown(self) -> dict:
        data = self._jtl_window()
        if data is None:
            return {"stable_samples": 0, "total_errors": 0, "errors": []}

        rows = data["stable_samples"]
        groups = defaultdict(int)
        for row in rows:
            if not row["success"]:
                groups[(row["label"], row["response_code"] or "UNKNOWN")] += 1
        total_errors = sum(groups.values())
        items = [
            {
                "label": label,
                "response_code": response_code,
                "count": count,
                "error_share": round(count / total_errors, 4) if total_errors else 0,
            }
            for (label, response_code), count in groups.items()
        ]
        items.sort(key=lambda item: (-item["count"], item["label"]))
        return {
            "stable_samples": len(rows),
            "total_errors": total_errors,
            "errors": items[:20],
        }

    def query_metrics(self, metric: str) -> dict:
        if metric not in metrics.supported_metrics():
            raise ValueError("unsupported_metric")
        start = (self.run.started_at or self.run.created_at).timestamp() - 120
        end_source = self.run.finished_at or datetime.now(timezone.utc)
        points = metrics.query_range(
            metric, self.run.run_id, start, end_source.timestamp() + 60, "15s"
        )
        values = [point["value"] for point in points]
        return {
            "metric": metric,
            "count": len(values),
            "min": round(min(values), 4) if values else None,
            "max": round(max(values), 4) if values else None,
            "avg": round(sum(values) / len(values), 4) if values else None,
            "latest": values[-1] if values else None,
        }

    def execute(self, name: str, args: dict) -> dict:
        handlers = {
            "get_run_summary": self.get_run_summary,
            "compare_with_baseline": self.compare_with_baseline,
            "top_slow_samplers": self.top_slow_samplers,
            "get_error_breakdown": self.get_error_breakdown,
            "query_metrics": self.query_metrics,
        }
        handler = handlers.get(name)
        if handler is None:
            raise ValueError("unknown_tool")
        if not isinstance(args, dict):
            raise ValueError("invalid_tool_arguments")
        expected = {"metric"} if name == "query_metrics" else set()
        if set(args) != expected:
            raise ValueError("invalid_tool_arguments")
        return sanitize(handler(**args))
