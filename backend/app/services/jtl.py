import csv
import logging
from pathlib import Path

logger = logging.getLogger(__name__)

STABLE_TAIL_RATIO = 0.7


def _percentile(sorted_values: list[float], q: float) -> float:
    index = int(round(q * (len(sorted_values) - 1)))
    return sorted_values[max(0, min(index, len(sorted_values) - 1))]


def _read_rows(path: Path) -> list[dict] | None:
    """读取 JTL 明细；label/responseCode 仅供内部分析，公共聚合结构不变。"""
    if not path.exists():
        logger.warning("JTL 文件不存在: %s", path)
        return None

    rows: list[dict] = []
    with path.open("r", encoding="utf-8", errors="replace", newline="") as f:
        reader = csv.DictReader(f)
        for row in reader:
            try:
                value = float(row.get("elapsed") or 0)
                ts = int(float(row.get("timeStamp") or 0))
            except ValueError:
                continue
            success = str(row.get("success", "")).strip().lower() != "false"
            response_code = str(row.get("responseCode") or "").strip()
            rows.append(
                {
                    "timestamp": ts,
                    "elapsed": value,
                    "success": success,
                    "label": str(row.get("label") or "UNKNOWN").strip()[:200]
                    or "UNKNOWN",
                    "response_code": response_code[:32] or None,
                }
            )
    return rows or None


def _aggregate(rows: list[dict]) -> dict:
    ordered_rows = sorted(rows, key=lambda item: item["timestamp"])
    elapsed = [item["elapsed"] for item in ordered_rows]
    total = len(elapsed)
    duration_s = max(
        (ordered_rows[-1]["timestamp"] - ordered_rows[0]["timestamp"]) / 1000, 1
    )
    errors = sum(1 for item in ordered_rows if not item["success"])
    ordered = sorted(elapsed)

    return {
        "tps_avg": round(total / duration_s, 2),
        "rt_avg": round(sum(elapsed) / total, 2),
        "rt_p50": round(_percentile(ordered, 0.50), 2),
        "rt_p90": round(_percentile(ordered, 0.90), 2),
        "rt_p95": round(_percentile(ordered, 0.95), 2),
        "rt_p99": round(_percentile(ordered, 0.99), 2),
        "error_rate": round(errors / total, 4),
        "total_samples": total,
    }


def _select_stable_window(
    ordered: list[dict], ramp_seconds: int, tail_ratio: float
) -> tuple[list[dict], dict]:
    first_ts = ordered[0]["timestamp"]
    last_ts = ordered[-1]["timestamp"]
    span = last_ts - first_ts

    ratio = min(max(float(tail_ratio), 0.1), 1.0)
    ramp_ms = max(int(ramp_seconds), 0) * 1000
    stable_start = max(first_ts + ramp_ms, first_ts + int(span * (1 - ratio)))
    if stable_start >= last_ts:
        stable_start = min(first_ts + ramp_ms, last_ts)

    selected = [
        item for item in ordered if stable_start <= item["timestamp"] <= last_ts
    ]
    if not selected:
        selected = ordered
        stable_start = first_ts

    return selected, {
        "mode": "stable_tail",
        "ramp_seconds": int(ramp_seconds),
        "tail_ratio": ratio,
        "start_ms": stable_start,
        "end_ms": last_ts,
        "sample_count": len(selected),
    }


def read_jtl_window(
    path: Path,
    ramp_seconds: int = 0,
    tail_ratio: float = STABLE_TAIL_RATIO,
) -> dict | None:
    """供证据工具读取同一稳定窗口内的明细，不改变聚合 API 的返回结构。"""
    rows = _read_rows(path)
    if not rows:
        return None
    ordered = sorted(rows, key=lambda item: item["timestamp"])
    selected, window = _select_stable_window(ordered, ramp_seconds, tail_ratio)
    return {"all_samples": ordered, "stable_samples": selected, "window": window}


def parse_jtl(path: Path) -> dict | None:
    """流式解析 JMeter JTL（CSV 格式），只返回全量聚合结果。"""
    rows = _read_rows(path)
    return _aggregate(rows) if rows else None


def parse_jtl_stable(
    path: Path,
    ramp_seconds: int = 0,
    tail_ratio: float = STABLE_TAIL_RATIO,
) -> dict | None:
    """按稳定段聚合：跳过 ramp-up，并取时间轴后 tail_ratio 的窗口。

    稳定段起点 = max(首样本 + ramp, 首样本 + 总时长 * (1 - tail_ratio))，
    终点为末样本。这样既排除加压爬坡，也排除窗口前段的不稳定数据。
    """
    data = read_jtl_window(path, ramp_seconds, tail_ratio)
    if data is None:
        return None
    return {
        "metrics": _aggregate(data["stable_samples"]),
        "window": data["window"],
        "overall": _aggregate(data["all_samples"]),
    }


def parse_run_stable(data_dir: str, run_id: str, params: dict | None) -> dict | None:
    """按任务的 ramp 参数读取其 JTL 并计算稳定段，保证基线与报告口径一致。"""
    try:
        ramp = int((params or {}).get("ramp") or 0)
    except (TypeError, ValueError):
        ramp = 0
    path = Path(data_dir) / "runs" / run_id / "result.jtl"
    return parse_jtl_stable(path, ramp_seconds=ramp)
