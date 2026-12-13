"""基线 diff 引擎：比较稳定段指标并给出 PASS / WARN / FAIL 结论。"""

LATENCY_KEYS = ("rt_avg", "rt_p90", "rt_p95", "rt_p99")

METRIC_LABELS = {
    "tps_avg": "TPS",
    "rt_avg": "平均响应时间",
    "rt_p90": "P90",
    "rt_p95": "P95",
    "rt_p99": "P99",
    "error_rate": "错误率",
}

THRESHOLDS = {
    "tps_drop_fail": 0.10,
    "tps_drop_warn": 0.05,
    "latency_increase_warn": 0.15,
    "error_rate_increase_fail": 0.01,
}


def _pct_delta(current: float | None, baseline: float | None) -> float | None:
    if current is None or baseline in (None, 0):
        return None
    return round((current - baseline) / baseline, 4)


def _diff_item(
    metric: str,
    baseline: float | None,
    current: float | None,
    delta: float | None,
    delta_pct: float | None,
    status: str,
    threshold: float | None,
    direction: str,
) -> dict:
    return {
        "metric": metric,
        "label": METRIC_LABELS.get(metric, metric),
        "baseline": baseline,
        "current": current,
        "delta": delta,
        "delta_pct": delta_pct,
        "status": status,
        "threshold": threshold,
        "direction": direction,
    }


def compare_metrics(baseline: dict, current: dict) -> dict:
    """对比两组指标，返回逐项 diff 与总体结论。"""
    diffs: list[dict] = []
    fail_reasons: list[str] = []
    warn_reasons: list[str] = []

    base_tps = baseline.get("tps_avg")
    cur_tps = current.get("tps_avg")
    tps_pct = _pct_delta(cur_tps, base_tps)
    if tps_pct is None:
        tps_status = "SKIP"
    elif tps_pct <= -THRESHOLDS["tps_drop_fail"]:
        tps_status = "FAIL"
        fail_reasons.append(
            f"TPS 下降 {abs(tps_pct) * 100:.1f}%"
            f"（阈值 {THRESHOLDS['tps_drop_fail'] * 100:g}%）"
        )
    elif tps_pct <= -THRESHOLDS["tps_drop_warn"]:
        tps_status = "WARN"
        warn_reasons.append(
            f"TPS 下降 {abs(tps_pct) * 100:.1f}%"
            f"（阈值 {THRESHOLDS['tps_drop_warn'] * 100:g}%）"
        )
    else:
        tps_status = "PASS"
    diffs.append(
        _diff_item(
            "tps_avg",
            base_tps,
            cur_tps,
            None if cur_tps is None or base_tps is None else round(cur_tps - base_tps, 2),
            tps_pct,
            tps_status,
            THRESHOLDS["tps_drop_fail"],
            "higher_better",
        )
    )

    for key in LATENCY_KEYS:
        base_value = baseline.get(key)
        cur_value = current.get(key)
        pct = _pct_delta(cur_value, base_value)
        if pct is None:
            status = "SKIP"
        elif pct >= THRESHOLDS["latency_increase_warn"]:
            status = "WARN"
            warn_reasons.append(
                f"{METRIC_LABELS[key]} 上升 {pct * 100:.1f}%"
                f"（阈值 {THRESHOLDS['latency_increase_warn'] * 100:g}%）"
            )
        else:
            status = "PASS"
        diffs.append(
            _diff_item(
                key,
                base_value,
                cur_value,
                None
                if cur_value is None or base_value is None
                else round(cur_value - base_value, 2),
                pct,
                status,
                THRESHOLDS["latency_increase_warn"],
                "lower_better",
            )
        )

    base_error = baseline.get("error_rate")
    cur_error = current.get("error_rate")
    error_delta = (
        None
        if cur_error is None or base_error is None
        else round(cur_error - base_error, 4)
    )
    if error_delta is None:
        error_status = "SKIP"
    elif error_delta > THRESHOLDS["error_rate_increase_fail"]:
        error_status = "FAIL"
        fail_reasons.append(
            f"错误率上升 {error_delta * 100:.2f} 个百分点（阈值 1 个百分点）"
        )
    else:
        error_status = "PASS"
    diffs.append(
        _diff_item(
            "error_rate",
            base_error,
            cur_error,
            error_delta,
            _pct_delta(cur_error, base_error),
            error_status,
            THRESHOLDS["error_rate_increase_fail"],
            "lower_better",
        )
    )

    if fail_reasons:
        verdict = "FAIL"
    elif warn_reasons:
        verdict = "WARN"
    else:
        verdict = "PASS"

    return {
        "verdict": verdict,
        "diffs": diffs,
        "reasons": fail_reasons + warn_reasons,
    }
