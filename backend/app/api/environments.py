from time import perf_counter

import httpx
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.core.response import ok
from app.db.session import get_db
from app.models import Environment, Project
from app.schemas.domain import EnvironmentCreate, EnvironmentOut
from app.services.runner import parse_target

router = APIRouter()


def _to_payload(environment: Environment) -> dict:
    return EnvironmentOut.model_validate(environment).model_dump(mode="json")


@router.post("/projects/{project_id}/environments")
def create_environment(
    project_id: int, payload: EnvironmentCreate, db: Session = Depends(get_db)
) -> dict:
    project = db.get(Project, project_id)
    if project is None:
        raise HTTPException(status_code=404, detail="项目不存在")

    exists = (
        db.query(Environment)
        .filter(
            Environment.project_id == project_id, Environment.name == payload.name
        )
        .one_or_none()
    )
    if exists is not None:
        raise HTTPException(status_code=409, detail="环境名称已存在")

    environment = Environment(project_id=project_id, **payload.model_dump())
    db.add(environment)
    db.commit()
    db.refresh(environment)
    return ok(_to_payload(environment))


@router.get("/projects/{project_id}/environments")
def list_environments(project_id: int, db: Session = Depends(get_db)) -> dict:
    environments = (
        db.query(Environment)
        .filter(Environment.project_id == project_id)
        .order_by(Environment.id)
        .all()
    )
    return ok([_to_payload(item) for item in environments])


def _status_warning(status: int) -> str | None:
    if 200 <= status < 300:
        return None
    if 300 <= status < 400:
        return "目标返回重定向，预检未自动跟随，请核对最终访问地址"
    if status in {401, 403}:
        return "目标可能需要登录或鉴权，Runner 无法复用浏览器登录态"
    return f"目标返回 HTTP {status}，请检查 Base URL、Base Path 和服务状态"


@router.post("/environments/{environment_id}/check")
def check_environment(environment_id: int, db: Session = Depends(get_db)) -> dict:
    environment = db.get(Environment, environment_id)
    if environment is None:
        raise HTTPException(status_code=404, detail="环境不存在")

    started = perf_counter()
    try:
        parse_target(environment.base_url)
        with httpx.stream(
            "GET",
            environment.base_url,
            timeout=10,
            follow_redirects=False,
        ) as response:
            status = response.status_code
    except ValueError as exc:
        return ok(
            {
                "reachable": False,
                "status": None,
                "latency_ms": round((perf_counter() - started) * 1000),
                "warning": str(exc),
            }
        )
    except httpx.TimeoutException:
        return ok(
            {
                "reachable": False,
                "status": None,
                "latency_ms": round((perf_counter() - started) * 1000),
                "warning": "连接超时（10 秒），请检查域名、端口和网络",
            }
        )
    except httpx.HTTPError:
        return ok(
            {
                "reachable": False,
                "status": None,
                "latency_ms": round((perf_counter() - started) * 1000),
                "warning": "连接失败，请检查 DNS、端口、TLS 证书和服务状态",
            }
        )

    return ok(
        {
            "reachable": True,
            "status": status,
            "latency_ms": round((perf_counter() - started) * 1000),
            "warning": _status_warning(status),
        }
    )
