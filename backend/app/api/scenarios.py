import shutil
from pathlib import Path

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.response import ok
from app.db.session import get_db
from app.models import Project, Scenario, TestRun
from app.schemas.domain import ScenarioCreate, ScenarioOut, ScenarioUpdate

router = APIRouter()


def _to_payload(scenario: Scenario) -> dict:
    return ScenarioOut.model_validate(scenario).model_dump(mode="json")


@router.post("/scenarios")
def create_scenario(payload: ScenarioCreate, db: Session = Depends(get_db)) -> dict:
    project = db.get(Project, payload.project_id)
    if project is None:
        raise HTTPException(status_code=404, detail="项目不存在")

    exists = (
        db.query(Scenario)
        .filter(
            Scenario.project_id == payload.project_id, Scenario.name == payload.name
        )
        .one_or_none()
    )
    if exists is not None:
        raise HTTPException(status_code=409, detail="场景名称已存在")

    scenario = Scenario(
        project_id=payload.project_id,
        name=payload.name,
        jmx_path="",
        params_json=payload.params_json,
    )
    db.add(scenario)
    db.commit()
    db.refresh(scenario)
    return ok(_to_payload(scenario))


@router.get("/projects/{project_id}/scenarios")
def list_scenarios(project_id: int, db: Session = Depends(get_db)) -> dict:
    scenarios = (
        db.query(Scenario)
        .filter(Scenario.project_id == project_id)
        .order_by(Scenario.id)
        .all()
    )
    return ok([_to_payload(item) for item in scenarios])


@router.get("/scenarios/{scenario_id}")
def get_scenario(scenario_id: int, db: Session = Depends(get_db)) -> dict:
    scenario = db.get(Scenario, scenario_id)
    if scenario is None:
        raise HTTPException(status_code=404, detail="场景不存在")
    return ok(_to_payload(scenario))


@router.put("/scenarios/{scenario_id}")
def update_scenario(
    scenario_id: int, payload: ScenarioUpdate, db: Session = Depends(get_db)
) -> dict:
    scenario = db.get(Scenario, scenario_id)
    if scenario is None:
        raise HTTPException(status_code=404, detail="场景不存在")

    if payload.name is not None:
        scenario.name = payload.name
    if payload.params_json is not None:
        scenario.params_json = payload.params_json

    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail="场景名称已存在")

    db.refresh(scenario)
    return ok(_to_payload(scenario))


@router.delete("/scenarios/{scenario_id}")
def delete_scenario(scenario_id: int, db: Session = Depends(get_db)) -> dict:
    scenario = db.get(Scenario, scenario_id)
    if scenario is None:
        raise HTTPException(status_code=404, detail="场景不存在")

    if db.query(TestRun).filter(TestRun.scenario_id == scenario_id).first():
        raise HTTPException(status_code=409, detail="场景已有压测记录，不能删除")

    db.delete(scenario)
    db.commit()
    return ok({"scenario_id": scenario_id})


@router.post("/scenarios/{scenario_id}/jmx")
def upload_jmx(
    scenario_id: int,
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
) -> dict:
    scenario = db.get(Scenario, scenario_id)
    if scenario is None:
        raise HTTPException(status_code=404, detail="场景不存在")

    if not (file.filename or "").lower().endswith(".jmx"):
        raise HTTPException(status_code=400, detail="只接受 .jmx 文件")

    settings = get_settings()
    target_dir = Path(settings.data_dir) / "jmx" / str(scenario_id)
    target_dir.mkdir(parents=True, exist_ok=True)
    target_path = target_dir / "scenario.jmx"

    with target_path.open("wb") as output:
        shutil.copyfileobj(file.file, output)

    scenario.jmx_path = str(target_path)
    db.commit()
    db.refresh(scenario)
    return ok(_to_payload(scenario))
