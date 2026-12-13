from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.response import ok
from app.db.session import get_db
from app.models import Environment, RunSummary, Scenario, TestRun
from app.schemas.domain import RunCreate, RunOut, RunSummaryOut
from app.services import metrics
from app.services.runner import (
    RunExecutor,
    RunnerError,
    parse_target,
    start_watch_thread,
)

router = APIRouter()


def _get_run(db: Session, run_id: str) -> TestRun:
    run = db.query(TestRun).filter(TestRun.run_id == run_id).one_or_none()
    if run is None:
        raise HTTPException(status_code=404, detail="压测任务不存在")
    return run


def _to_payload(run: TestRun) -> dict:
    return RunOut.model_validate(run).model_dump(mode="json")


@router.post("/runs")
def create_run(payload: RunCreate, db: Session = Depends(get_db)) -> dict:
    scenario = db.get(Scenario, payload.scenario_id)
    if scenario is None:
        raise HTTPException(status_code=404, detail="场景不存在")

    environment = db.get(Environment, payload.environment_id)
    if environment is None:
        raise HTTPException(status_code=404, detail="环境不存在")

    if scenario.project_id != environment.project_id:
        raise HTTPException(status_code=400, detail="场景与环境不属于同一项目")

    if not scenario.jmx_path or not Path(scenario.jmx_path).exists():
        raise HTTPException(status_code=400, detail="场景未上传 JMX 文件")

    try:
        host, port, protocol, base_path = parse_target(environment.base_url)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    params = {**scenario.params_json, **payload.params}
    run_id = f"run-{datetime.now():%Y%m%d%H%M%S}-{uuid4().hex[:4]}"

    run = TestRun(
        run_id=run_id,
        name=(payload.name or "").strip() or None,
        scenario_id=scenario.id,
        env_id=environment.id,
        status="PENDING",
        trigger_type="manual",
        params_json=params,
    )
    db.add(run)
    db.commit()
    db.refresh(run)

    try:
        container_id = RunExecutor().launch(
            run_id,
            scenario.jmx_path,
            host,
            port,
            params,
            target_protocol=protocol,
            target_base_path=base_path,
        )
    except RunnerError as exc:
        run.status = "FAILED"
        run.error_message = str(exc)
        run.finished_at = datetime.now(timezone.utc)
        db.commit()
        raise HTTPException(status_code=503, detail=str(exc))

    run.status = "RUNNING"
    run.started_at = datetime.now(timezone.utc)
    db.commit()
    db.refresh(run)

    start_watch_thread(run_id, container_id)
    return ok(_to_payload(run))


@router.get("/runs")
def list_runs(
    project_id: int | None = None,
    scenario_id: int | None = None,
    status: str | None = None,
    page: int = Query(default=1, ge=1),
    size: int = Query(default=20, ge=1, le=100),
    db: Session = Depends(get_db),
) -> dict:
    query = db.query(TestRun)
    if project_id is not None:
        query = query.join(Scenario, Scenario.id == TestRun.scenario_id).filter(
            Scenario.project_id == project_id
        )
    if scenario_id is not None:
        query = query.filter(TestRun.scenario_id == scenario_id)
    if status is not None:
        query = query.filter(TestRun.status == status)

    total = query.count()
    items = (
        query.order_by(TestRun.created_at.desc())
        .offset((page - 1) * size)
        .limit(size)
        .all()
    )
    return ok(
        {
            "total": total,
            "page": page,
            "size": size,
            "items": [_to_payload(item) for item in items],
        }
    )
@router.get("/scenarios/{scenario_id}/runs/recent")
def recent_scenario_runs(
    scenario_id: int,
    limit: int = Query(default=5, ge=1, le=50),
    db: Session = Depends(get_db),
) -> dict:
    if db.get(Scenario, scenario_id) is None:
        raise HTTPException(status_code=404, detail="场景不存在")

    runs = (
        db.query(TestRun)
        .filter(TestRun.scenario_id == scenario_id)
        .order_by(TestRun.created_at.desc())
        .limit(limit)
        .all()
    )
    return ok([_to_payload(run) for run in runs])
@router.get("/runs/{run_id}")
def get_run(run_id: str, db: Session = Depends(get_db)) -> dict:
    return ok(_to_payload(_get_run(db, run_id)))


@router.post("/runs/{run_id}/abort")
def abort_run(run_id: str, db: Session = Depends(get_db)) -> dict:
    run = _get_run(db, run_id)
    if run.status not in ("PENDING", "RUNNING"):
        raise HTTPException(status_code=409, detail="任务已结束，无法中止")

    run.status = "ABORTED"
    run.finished_at = datetime.now(timezone.utc)
    db.commit()

    RunExecutor().stop(run_id)
    db.refresh(run)
    return ok(_to_payload(run))


@router.get("/runs/{run_id}/summary")
def get_summary(run_id: str, db: Session = Depends(get_db)) -> dict:
    _get_run(db, run_id)
    summary = db.query(RunSummary).filter(RunSummary.run_id == run_id).one_or_none()
    if summary is None:
        raise HTTPException(status_code=404, detail="汇总尚未生成")
    return ok(RunSummaryOut.model_validate(summary).model_dump(mode="json"))


@router.get("/runs/{run_id}/log")
def get_log(
    run_id: str, lines: int = Query(default=200, ge=1, le=2000)
) -> dict:
    settings = get_settings()
    log_path = Path(settings.data_dir) / "runs" / run_id / "console.log"
    if not log_path.exists():
        return ok({"run_id": run_id, "lines": []})

    content = log_path.read_text(encoding="utf-8", errors="replace").splitlines()
    return ok({"run_id": run_id, "lines": content[-lines:]})


@router.get("/runs/{run_id}/metrics")
def get_metrics(
    run_id: str,
    metric: str = Query(default="tps"),
    start: float | None = None,
    end: float | None = None,
    step: str = "5s",
    db: Session = Depends(get_db),
) -> dict:
    run = _get_run(db, run_id)

    if metric not in metrics.supported_metrics():
        raise HTTPException(
            status_code=400,
            detail=f"不支持的指标: {metric}，可选 {metrics.supported_metrics()}",
        )

    # 前后各留一点缓冲：指标写入 VM 有几秒可见性延迟，且按 step 取点会落在窗口边缘
    start_ts = start or (run.started_at or run.created_at).timestamp() - 120
    end_ts = end or datetime.now(timezone.utc).timestamp() + 60

    try:
        series = metrics.query_range(metric, run_id, start_ts, end_ts, step)
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"指标查询失败: {exc}")

    return ok({"run_id": run_id, "metric": metric, "series": series})
