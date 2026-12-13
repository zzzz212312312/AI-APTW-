import logging

import httpx

from app.core.config import get_settings

logger = logging.getLogger(__name__)

_QUERIES = {
    # Listener 每秒上报窗口内计数，本身已经是「每秒值」，直接用 sum，不能再套 rate
    "tps": 'sum(jmeter_requests_count{{run_id="{run_id}"}})',
    "rt_avg": (
        'sum(jmeter_requests_duration_sum_ms{{run_id="{run_id}"}})'
        ' / clamp_min(sum(jmeter_requests_count{{run_id="{run_id}"}}), 1)'
    ),
    "rt_p95": (
        'quantile_over_time(0.95, jmeter_sample_duration_ms'
        '{{run_id="{run_id}"}}[1m])'
    ),
    "errors": 'sum(jmeter_requests_errors{{run_id="{run_id}"}})',
    "threads": 'sum(jmeter_active_threads_value{{run_id="{run_id}"}})',
}


def supported_metrics() -> list[str]:
    return list(_QUERIES)


def query_range(
    metric: str, run_id: str, start: float, end: float, step: str = "15s"
) -> list[dict]:
    template = _QUERIES.get(metric)
    if template is None:
        raise ValueError(f"不支持的指标: {metric}")

    settings = get_settings()
    promql = template.format(run_id=run_id)
    url = f"{settings.victoriametrics_url}/api/v1/query_range"
    params = {"query": promql, "start": start, "end": end, "step": step}

    with httpx.Client(timeout=10) as client:
        response = client.get(url, params=params)
        response.raise_for_status()
        payload = response.json()

    result = payload.get("data", {}).get("result", [])
    if not result:
        return []

    return [
        {"timestamp": float(ts), "value": float(value)}
        for ts, value in result[0].get("values", [])
    ]
