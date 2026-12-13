"""手动 AI 分析接口与同目录原子归档。"""

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.response import ok
from app.db.session import get_db
from app.models import TestRun
from app.services.ai_agent import AIAgent
from app.services.ai_archive import read_ai_analysis, write_ai_analysis
from app.services.ai_tools import EvidenceTools
from app.services.jtl import parse_run_stable
from app.services.llm import DeepSeekClient
from app.services.report import ReportError

router = APIRouter()


def _get_run(db: Session, run_id: str) -> TestRun:
    run = db.query(TestRun).filter(TestRun.run_id == run_id).one_or_none()
    if run is None:
        raise HTTPException(status_code=404, detail="压测任务不存在")
    return run


@router.post("/runs/{run_id}/ai-analysis")
def generate_ai_analysis(run_id: str, db: Session = Depends(get_db)) -> dict:
    run = _get_run(db, run_id)
    if run.status != "SUCCESS":
        raise HTTPException(status_code=409, detail="只有成功的任务才能进行 AI 分析")

    settings = get_settings()
    if parse_run_stable(settings.data_dir, run.run_id, run.params_json) is None:
        raise HTTPException(status_code=400, detail="JTL 不存在或没有有效样本，无法进行 AI 分析")

    tools = EvidenceTools.from_db(db, run, settings.data_dir)
    agent = AIAgent(tools, DeepSeekClient(settings), settings)
    try:
        result = agent.run()
    except ReportError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    write_ai_analysis(result, settings.data_dir)
    return ok(result)


@router.get("/runs/{run_id}/ai-analysis")
def get_ai_analysis(run_id: str, db: Session = Depends(get_db)) -> dict:
    _get_run(db, run_id)
    result = read_ai_analysis(run_id, get_settings().data_dir)
    if result is None:
        raise HTTPException(status_code=404, detail="AI 分析尚未生成")
    return ok(result)
