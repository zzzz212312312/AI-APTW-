import csv
from pathlib import Path

from app.services.compare import compare_metrics
from app.services.jtl import parse_jtl, parse_jtl_stable

BASE_TS = 1_700_000_000_000


def _write_jtl(path: Path, samples: int = 10) -> None:
    with path.open("w", encoding="utf-8", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(["timeStamp", "elapsed", "label", "success"])
        for i in range(samples):
            writer.writerow([BASE_TS + i * 1000, 100 + i * 10, "login", "true"])


def _baseline_metrics() -> dict:
    return {
        "tps_avg": 100.0,
        "rt_avg": 50.0,
        "rt_p90": 70.0,
        "rt_p95": 80.0,
        "rt_p99": 90.0,
        "error_rate": 0.01,
    }


def test_parse_jtl_stable_skips_ramp_and_keeps_tail(tmp_path: Path) -> None:
    jtl = tmp_path / "result.jtl"
    _write_jtl(jtl)

    full = parse_jtl(jtl)
    stable = parse_jtl_stable(jtl, ramp_seconds=2, tail_ratio=0.7)

    assert full is not None and stable is not None
    assert full["total_samples"] == 10
    # 总时长 9s，后 70% 起点为 2.7s，晚于 ramp 的 2s；仅保留 3s~9s 共 7 个样本
    assert stable["window"]["sample_count"] == 7
    assert stable["window"]["start_ms"] == BASE_TS + 2700
    assert stable["metrics"]["total_samples"] == 7
    assert stable["overall"]["total_samples"] == 10


def test_parse_jtl_stable_returns_none_when_missing(tmp_path: Path) -> None:
    assert parse_jtl_stable(tmp_path / "missing.jtl") is None


def test_compare_pass_when_metrics_identical() -> None:
    metrics = _baseline_metrics()
    result = compare_metrics(metrics, dict(metrics))

    assert result["verdict"] == "PASS"
    assert result["reasons"] == []
    assert all(item["status"] == "PASS" for item in result["diffs"])


def test_compare_fail_when_tps_drop_over_10_percent() -> None:
    baseline = _baseline_metrics()
    current = {**baseline, "tps_avg": 85.0}

    result = compare_metrics(baseline, current)

    assert result["verdict"] == "FAIL"
    tps = next(item for item in result["diffs"] if item["metric"] == "tps_avg")
    assert tps["status"] == "FAIL"
    assert tps["delta_pct"] == -0.15


def test_compare_warn_when_p95_increase_over_15_percent() -> None:
    baseline = _baseline_metrics()
    current = {**baseline, "rt_p95": 100.0}

    result = compare_metrics(baseline, current)

    assert result["verdict"] == "WARN"
    p95 = next(item for item in result["diffs"] if item["metric"] == "rt_p95")
    assert p95["status"] == "WARN"


def test_compare_fail_when_error_rate_increase_over_1_point() -> None:
    baseline = _baseline_metrics()
    current = {**baseline, "error_rate": 0.025}

    result = compare_metrics(baseline, current)

    assert result["verdict"] == "FAIL"
    error = next(item for item in result["diffs"] if item["metric"] == "error_rate")
    assert error["status"] == "FAIL"
    assert error["delta"] == 0.015


def test_compare_skip_when_baseline_metric_is_zero() -> None:
    baseline = {**_baseline_metrics(), "tps_avg": 0.0}
    result = compare_metrics(baseline, {**baseline, "tps_avg": 10.0})

    tps = next(item for item in result["diffs"] if item["metric"] == "tps_avg")
    assert tps["status"] == "SKIP"
    assert result["verdict"] == "PASS"
