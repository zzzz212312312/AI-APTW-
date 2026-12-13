#!/bin/sh
set -e

echo "[entrypoint] 执行数据库迁移（alembic upgrade head）..."
alembic upgrade head

echo "[entrypoint] 启动 PerfPilot API..."
exec uvicorn app.main:app --host 0.0.0.0 --port 8000
