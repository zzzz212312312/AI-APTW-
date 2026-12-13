import json
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import FileResponse
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.response import ok
from app.db.session import get_db
from app.models import Baseline, Environment, Scenario, TestRun
from app.services.report import ReportError, create_report, write_report

router = APIRouter()


def _get_run(db: Session, run_id: str) -> TestRun:
    run = db.query(TestRun).filter(TestRun.run_id == run_id).one_or_none()
    if run is None:
        raise HTTPException(status_code=404, detail="压测任务不存在")
    return run


@router.post("/runs/{run_id}/report")
def generate_report(
    run_id: str,
    baseline_id: int | None = Query(default=None),
    db: Session = Depends(get_db),
) -> dict:
    run = _get_run(db, run_id)
    if run.status != "SUCCESS":
        raise HTTPException(status_code=409, detail="只有成功的任务才能生成报告")

    if baseline_id is not None:
        baseline = db.get(Baseline, baseline_id)
        if baseline is None:
            raise HTTPException(status_code=404, detail="基线不存在")
    else:
        baseline = (
            db.query(Baseline)
            .filter(
                Baseline.scenario_id == run.scenario_id,
                Baseline.env_id == run.env_id,
            )
            .order_by(Baseline.created_at.desc())
            .first()
        )

    scenario = db.get(Scenario, run.scenario_id)
    environment = db.get(Environment, run.env_id)
    settings = get_settings()

    try:
        report = create_report(
            run=run,
            scenario_name=scenario.name if scenario else str(run.scenario_id),
            environment_name=environment.name if environment else str(run.env_id),
            baseline=baseline,
            data_dir=settings.data_dir,
            baseline_required=baseline_id is not None,
        )
    except ReportError as exc:
        raise HTTPException(status_code=400, detail=str(exc))

    json_path, html_path = write_report(report, settings.data_dir)
    return ok(
        {
            "run_id": run.run_id,
            "verdict": report["verdict"],
            "reasons": report["reasons"],
            "note": report["note"],
            "baseline_id": report["baseline"]["id"] if report["baseline"] else None,
            "json_path": str(json_path),
            "html_path": str(html_path),
            "download_url": f"/api/runs/{run.run_id}/report/download",
            "generated_at": report["generated_at"],
        }
    )


@router.get("/runs/{run_id}/report")
def get_report(run_id: str, db: Session = Depends(get_db)) -> dict:
    _get_run(db, run_id)
    settings = get_settings()
    path = Path(settings.data_dir) / "reports" / f"{run_id}.json"
    if not path.exists():
        raise HTTPException(status_code=404, detail="报告尚未生成")
    return ok(json.loads(path.read_text(encoding="utf-8")))


@router.get("/runs/{run_id}/report/download")
def download_report(run_id: str, db: Session = Depends(get_db)) -> FileResponse:
    _get_run(db, run_id)
    settings = get_settings()
    path = Path(settings.data_dir) / "reports" / f"{run_id}.html"
    if not path.exists():
        raise HTTPException(status_code=404, detail="报告尚未生成")
    return FileResponse(
        path, media_type="text/html", filename=f"perfpilot-{run_id}.html"
    )
