import csv
from pathlib import Path
from types import SimpleNamespace

import pytest

from app.services.report import (
    ReportError,
    create_report,
    line_chart_svg,
    render_html,
    write_report,
)

RUN_ID = "run-test-report"


def _make_run() -> SimpleNamespace:
    return SimpleNamespace(
        run_id=RUN_ID,
        scenario_id=2,
        env_id=1,
        status="SUCCESS",
        params_json={"threads": 5, "ramp": 2, "duration": 20},
        started_at=None,
        finished_at=None,
    )


def _write_jtl(data_dir: Path) -> None:
    run_dir = data_dir / "runs" / RUN_ID
    run_dir.mkdir(parents=True)
    with (run_dir / "result.jtl").open("w", encoding="utf-8", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(["timeStamp", "elapsed", "label", "success"])
        for i in range(10):
            writer.writerow([1_700_000_000_000 + i * 1000, 100 + i * 5, "login", "true"])


def _make_baseline(run, tps: float = 10.0) -> SimpleNamespace:
    return SimpleNamespace(
        id=7,
        name="baseline-test",
        run_id="run-test-baseline",
        created_at=None,
        scenario_id=run.scenario_id,
        env_id=run.env_id,
        snapshot_json={
            "params": dict(run.params_json),
            "metrics": {
                "tps_avg": tps,
                "rt_avg": 50.0,
                "rt_p90": 70.0,
                "rt_p95": 80.0,
                "rt_p99": 90.0,
                "error_rate": 0.0,
            },
        },
    )


def test_create_report_without_baseline(tmp_path: Path) -> None:
    _write_jtl(tmp_path)
    report = create_report(
        run=_make_run(),
        scenario_name="demo",
        environment_name="docker-local",
        baseline=None,
        data_dir=str(tmp_path),
    )

    assert report["verdict"] is None
    assert report["compare"] is None
    assert report["note"] == "未设置基线，本报告只包含单轮指标"
    assert report["stable"]["total_samples"] > 0


def test_create_report_with_matching_baseline(tmp_path: Path) -> None:
    _write_jtl(tmp_path)
    run = _make_run()
    report = create_report(
        run=run,
        scenario_name="demo",
        environment_name="docker-local",
        baseline=_make_baseline(run),
        data_dir=str(tmp_path),
        baseline_required=True,
    )

    assert report["compare"] is not None
    assert report["verdict"] in ("PASS", "WARN", "FAIL")
    assert report["baseline"]["id"] == 7


def test_create_report_rejects_mismatched_required_baseline(tmp_path: Path) -> None:
    _write_jtl(tmp_path)
    run = _make_run()
    baseline = _make_baseline(run)
    baseline.snapshot_json["params"]["threads"] = 99

    with pytest.raises(ReportError):
        create_report(
            run=run,
            scenario_name="demo",
            environment_name="docker-local",
            baseline=baseline,
            data_dir=str(tmp_path),
            baseline_required=True,
        )


def test_write_report_outputs_json_and_html(tmp_path: Path) -> None:
    _write_jtl(tmp_path)
    report = create_report(
        run=_make_run(),
        scenario_name="demo",
        environment_name="docker-local",
        baseline=None,
        data_dir=str(tmp_path),
    )
    json_path, html_path = write_report(report, str(tmp_path))

    assert json_path.exists() and html_path.exists()
    html = html_path.read_text(encoding="utf-8")
    assert RUN_ID in html
    assert "未对比" in html
    assert "PerfPilot" in html


def test_line_chart_svg() -> None:
    assert line_chart_svg([]) is None
    svg = line_chart_svg(
        [{"timestamp": 1_700_000_000.0, "value": 10.0},
         {"timestamp": 1_700_000_005.0, "value": 20.0}]
    )
    assert svg is not None and svg.startswith("<svg")
    assert "polyline" in svg


def test_render_html_escapes_run_id() -> None:
    report = {
        "run_id": "<script>alert(1)</script>",
        "scenario_id": 1,
        "scenario_name": "demo",
        "env_id": 1,
        "env_name": "env",
        "status": "SUCCESS",
        "params": {},
        "started_at": None,
        "finished_at": None,
        "window": {"ramp_seconds": 0, "tail_ratio": 0.7, "sample_count": 0},
        "stable": {},
        "overall": {},
        "baseline": None,
        "compare": None,
        "verdict": None,
        "reasons": [],
        "note": None,
        "thresholds": {},
        "series": {},
        "generated_at": "now",
    }
    html = render_html(report)
    assert "<script>alert(1)</script>" not in html
