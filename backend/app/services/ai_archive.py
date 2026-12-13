"""AI 分析结果的 Schema 校验读取与同目录原子写入。"""

import json
import os
import tempfile
from pathlib import Path

from app.schemas.ai import validate_ai_analysis


def _archive_path(data_dir: str, run_id: str) -> Path:
    return Path(data_dir) / "reports" / f"{run_id}.ai.json"


def write_ai_analysis(payload: dict, data_dir: str) -> Path:
    data = validate_ai_analysis(payload)
    path = _archive_path(data_dir, data["run_id"])
    path.parent.mkdir(parents=True, exist_ok=True)
    temp_path = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            dir=path.parent,
            prefix=f".{path.name}.",
            suffix=".tmp",
            delete=False,
        ) as temp:
            temp_path = Path(temp.name)
            json.dump(data, temp, ensure_ascii=False, indent=2)
            temp.flush()
            os.fsync(temp.fileno())
        temp_path.replace(path)
    finally:
        if temp_path is not None and temp_path.exists():
            temp_path.unlink()
    return path


def read_ai_analysis(run_id: str, data_dir: str) -> dict | None:
    path = _archive_path(data_dir, run_id)
    if not path.exists():
        return None
    return validate_ai_analysis(json.loads(path.read_text(encoding="utf-8")))
