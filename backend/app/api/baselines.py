from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.response import ok
from app.db.session import get_db
from app.models import Baseline, TestRun
from app.schemas.domain import BaselineCreate, BaselineOut
from app.services.compare import THRESHOLDS, compare_metrics
from app.services.jtl import parse_run_stable

router = APIRouter()


def _get_run(db: Session, run_id: str) -> TestRun:
    run = db.query(TestRun).filter(TestRun.run_id == run_id).one_or_none()
    if run is None:
        raise HTTPException(status_code=404, detail="压测任务不存在")
    return run


def _stable_analysis(run: TestRun) -> dict:
    if run.status != "SUCCESS":
        raise HTTPException(status_code=409, detail="只有成功的任务才能用于对比")

    settings = get_settings()
    analysis = parse_run_stable(settings.data_dir, run.run_id, run.params_json)
    if analysis is None:
        raise HTTPException(
            status_code=400, detail="JTL 不存在或没有有效样本，无法计算稳定段指标"
        )
    return analysis


@router.post("/runs/{run_id}/baseline")
def create_baseline(
    run_id: str, payload: BaselineCreate, db: Session = Depends(get_db)
) -> dict:
    run = _get_run(db, run_id)
    analysis = _stable_analysis(run)

    baseline = Baseline(
        scenario_id=run.scenario_id,
        env_id=run.env_id,
        run_id=run.run_id,
        name=payload.name,
        snapshot_json={
            "metrics": analysis["metrics"],
            "window": analysis["window"],
            "overall": analysis["overall"],
            "params": run.params_json,
        },
    )
    db.add(baseline)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail="同场景同环境下基线名称已存在")
    db.refresh(baseline)
    return ok(BaselineOut.model_validate(baseline).model_dump(mode="json"))


@router.get("/baselines")
def list_baselines(
    scenario_id: int | None = None,
    env_id: int | None = None,
    limit: int = Query(default=50, ge=1, le=200),
    db: Session = Depends(get_db),
) -> dict:
    query = db.query(Baseline)
    if scenario_id is not None:
        query = query.filter(Baseline.scenario_id == scenario_id)
    if env_id is not None:
        query = query.filter(Baseline.env_id == env_id)
    items = query.order_by(Baseline.created_at.desc()).limit(limit).all()
    return ok(
        [BaselineOut.model_validate(item).model_dump(mode="json") for item in items]
    )


@router.delete("/baselines/{baseline_id}")
def delete_baseline(baseline_id: int, db: Session = Depends(get_db)) -> dict:
    baseline = db.get(Baseline, baseline_id)
    if baseline is None:
        raise HTTPException(status_code=404, detail="基线不存在")
    db.delete(baseline)
    db.commit()
    return ok({"id": baseline_id, "deleted": True})


@router.get("/runs/{run_id}/compare")
def compare_run(
    run_id: str,
    baseline_id: int | None = Query(default=None),
    db: Session = Depends(get_db),
) -> dict:
    run = _get_run(db, run_id)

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
        if baseline is None:
            raise HTTPException(status_code=404, detail="该场景/环境还没有基线")

    if baseline.scenario_id != run.scenario_id or baseline.env_id != run.env_id:
        raise HTTPException(
            status_code=400, detail="基线与当前任务的场景或环境不一致，禁止对比"
        )

    baseline_params = (baseline.snapshot_json or {}).get("params") or {}
    current_params = run.params_json or {}
    mismatch = [
        key
        for key in ("threads", "ramp", "duration")
        if baseline_params.get(key) != current_params.get(key)
    ]
    if mismatch:
        raise HTTPException(
            status_code=400,
            detail=f"参数档位不一致（{', '.join(mismatch)}），请使用同档位压测结果对比",
        )

    analysis = _stable_analysis(run)
    baseline_metrics = (baseline.snapshot_json or {}).get("metrics") or {}
    result = compare_metrics(baseline_metrics, analysis["metrics"])

    return ok(
        {
            "run_id": run.run_id,
            "scenario_id": run.scenario_id,
            "env_id": run.env_id,
            "baseline_id": baseline.id,
            "baseline_name": baseline.name,
            "baseline_run_id": baseline.run_id,
            "verdict": result["verdict"],
            "reasons": result["reasons"],
            "diffs": result["diffs"],
            "thresholds": THRESHOLDS,
            "window": analysis["window"],
            "metrics": analysis["metrics"],
            "baseline_metrics": baseline_metrics,
        }
    )
