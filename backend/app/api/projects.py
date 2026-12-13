from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.core.response import ok
from app.db.session import get_db
from app.models import Project
from app.schemas.domain import ProjectCreate, ProjectOut

router = APIRouter()


@router.post("/projects")
def create_project(payload: ProjectCreate, db: Session = Depends(get_db)) -> dict:
    exists = db.query(Project).filter(Project.name == payload.name).one_or_none()
    if exists is not None:
        raise HTTPException(status_code=409, detail="项目名称已存在")

    project = Project(name=payload.name, description=payload.description)
    db.add(project)
    db.commit()
    db.refresh(project)
    return ok(ProjectOut.model_validate(project).model_dump(mode="json"))


@router.get("/projects")
def list_projects(db: Session = Depends(get_db)) -> dict:
    projects = db.query(Project).order_by(Project.id).all()
    return ok(
        [ProjectOut.model_validate(item).model_dump(mode="json") for item in projects]
    )


@router.get("/projects/{project_id}")
def get_project(project_id: int, db: Session = Depends(get_db)) -> dict:
    project = db.get(Project, project_id)
    if project is None:
        raise HTTPException(status_code=404, detail="项目不存在")
    return ok(ProjectOut.model_validate(project).model_dump(mode="json"))
