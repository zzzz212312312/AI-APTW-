"""对比报告：组装结构化 JSON，并用 Jinja2 渲染可归档的 HTML。"""

import json
import logging
from datetime import datetime, timezone
from pathlib import Path

from jinja2 import Environment, FileSystemLoader, select_autoescape

from app.services.compare import THRESHOLDS, compare_metrics
from app.services.jtl import parse_run_stable

logger = logging.getLogger(__name__)

_TEMPLATE_DIR = Path(__file__).resolve().parent.parent / "templates"
_jinja = Environment(
    loader=FileSystemLoader(_TEMPLATE_DIR),
    autoescape=select_autoescape(["html", "j2"]),
)

CHARTS = (
    ("tps", "TPS", "#2563eb"),
    ("rt_p95", "P95 响应时间 (ms)", "#d97706"),
    ("errors", "每秒错误数", "#dc2626"),
)


class ReportError(RuntimeError):
    pass


def _iso(value) -> str | None:
    return value.isoformat() if value else None


def line_chart_svg(
    points: list[dict], color: str = "#2563eb", width: int = 680, height: int = 180
) -> str | None:
    """把 VictoriaMetrics 序列画成简单 SVG 折线，避免报告依赖外部图表库。"""
    pts = [(p["timestamp"], p["value"]) for p in points]
    if not pts:
        return None

    pad_left, pad_right, pad_top, pad_bottom = 56, 16, 16, 28
    plot_w = width - pad_left - pad_right
    plot_h = height - pad_top - pad_bottom

    xs = [p[0] for p in pts]
    ys = [p[1] for p in pts]
    x_min, x_max = min(xs), max(xs)
    y_min, y_max = min(ys), max(ys)
    if x_max == x_min:
        x_max = x_min + 1
    if y_max == y_min:
        y_max = y_min + 1

    def sx(x: float) -> float:
        return pad_left + (x - x_min) / (x_max - x_min) * plot_w

    def sy(y: float) -> float:
        return pad_top + plot_h - (y - y_min) / (y_max - y_min) * plot_h

    coords = " ".join(f"{sx(x):.1f},{sy(y):.1f}" for x, y in pts)
    start_label = datetime.fromtimestamp(x_min).strftime("%H:%M:%S")
    end_label = datetime.fromtimestamp(x_max).strftime("%H:%M:%S")

    return (
        f'<svg viewBox="0 0 {width} {height}" width="100%" '
        f'xmlns="http://www.w3.org/2000/svg" role="img">'
        f'<line x1="{pad_left}" y1="{pad_top}" x2="{pad_left}" '
        f'y2="{pad_top + plot_h}" stroke="#cbd5e1"/>'
        f'<line x1="{pad_left}" y1="{pad_top + plot_h}" '
        f'x2="{width - pad_right}" y2="{pad_top + plot_h}" stroke="#cbd5e1"/>'
        f'<text x="6" y="{pad_top + 8}" font-size="11" fill="#64748b">'
        f'{y_max:.2f}</text>'
        f'<text x="6" y="{pad_top + plot_h}" font-size="11" fill="#64748b">'
        f'{y_min:.2f}</text>'
        f'<polyline fill="none" stroke="{color}" stroke-width="2" '
        f'points="{coords}"/>'
        f'<text x="{pad_left}" y="{height - 8}" font-size="11" fill="#64748b">'
        f'{start_label}</text>'
        f'<text x="{width - pad_right}" y="{height - 8}" font-size="11" '
        f'fill="#64748b" text-anchor="end">{end_label}</text>'
        f"</svg>"
    )


def _load_series(run) -> dict[str, list]:
    series = {key: [] for key, _, _ in CHARTS}
    if not run.started_at:
        return series

    from app.services import metrics  # 延迟导入，便于离线渲染与单测

    start = run.started_at.timestamp() - 120
    end_source = run.finished_at or datetime.now(timezone.utc)
    end = end_source.timestamp() + 60
    for key, _, _ in CHARTS:
        try:
            series[key] = metrics.query_range(key, run.run_id, start, end, "5s")
        except Exception as exc:
            logger.warning("报告曲线查询失败: run_id=%s metric=%s err=%s", run.run_id, key, exc)
    return series


def create_report(
    run,
    scenario_name: str,
    environment_name: str,
    baseline,
    data_dir: str,
    baseline_required: bool = False,
) -> dict:
    """组装报告数据；baseline 为 None 时只出单轮指标，不做对比。"""
    analysis = parse_run_stable(data_dir, run.run_id, run.params_json)
    if analysis is None:
        raise ReportError("JTL 不存在或没有有效样本，无法生成报告")

    compare_data = None
    baseline_info = None
    note = None

    if baseline is not None:
        if baseline.scenario_id != run.scenario_id or baseline.env_id != run.env_id:
            raise ReportError("基线与当前任务的场景或环境不一致，禁止对比")

        baseline_params = (baseline.snapshot_json or {}).get("params") or {}
        current_params = run.params_json or {}
        mismatch = [
            key
            for key in ("threads", "ramp", "duration")
            if baseline_params.get(key) != current_params.get(key)
        ]
        if mismatch:
            if baseline_required:
                raise ReportError(
                    f"参数档位不一致（{', '.join(mismatch)}），请使用同档位压测结果对比"
                )
            note = f"最新基线参数档位不一致（{', '.join(mismatch)}），本报告未做对比"
        else:
            baseline_metrics = (baseline.snapshot_json or {}).get("metrics") or {}
            compare_data = compare_metrics(baseline_metrics, analysis["metrics"])
            baseline_info = {
                "id": baseline.id,
                "name": baseline.name,
                "run_id": baseline.run_id,
                "created_at": _iso(baseline.created_at),
                "metrics": baseline_metrics,
            }
    else:
        note = "未设置基线，本报告只包含单轮指标"

    return {
        "run_id": run.run_id,
        "scenario_id": run.scenario_id,
        "scenario_name": scenario_name,
        "env_id": run.env_id,
        "env_name": environment_name,
        "status": run.status,
        "params": run.params_json or {},
        "started_at": _iso(run.started_at),
        "finished_at": _iso(run.finished_at),
        "window": analysis["window"],
        "stable": analysis["metrics"],
        "overall": analysis["overall"],
        "baseline": baseline_info,
        "compare": compare_data,
        "verdict": compare_data["verdict"] if compare_data else None,
        "reasons": compare_data["reasons"] if compare_data else [],
        "note": note,
        "thresholds": THRESHOLDS,
        "series": _load_series(run),
        "generated_at": datetime.now(timezone.utc).isoformat(),
    }


def render_html(report: dict) -> str:
    charts = {
        key: {
            "title": title,
            "svg": line_chart_svg(report.get("series", {}).get(key) or [], color),
        }
        for key, title, color in CHARTS
    }
    template = _jinja.get_template("report.html.j2")
    return template.render(report=report, charts=charts)


def write_report(report: dict, data_dir: str) -> tuple[Path, Path]:
    reports_dir = Path(data_dir) / "reports"
    reports_dir.mkdir(parents=True, exist_ok=True)
    json_path = reports_dir / f"{report['run_id']}.json"
    html_path = reports_dir / f"{report['run_id']}.html"
    json_path.write_text(
        json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    html_path.write_text(render_html(report), encoding="utf-8")
    return json_path, html_path
