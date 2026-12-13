import logging
import threading
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlparse

import docker
from docker.errors import DockerException

from app.core.config import get_settings
from app.db.session import SessionLocal
from app.models import RunSummary, TestRun
from app.services.alert import run_alert_pipeline
from app.services.jtl import parse_jtl

logger = logging.getLogger(__name__)


class RunnerError(RuntimeError):
    pass


class RunExecutor:
    """封装 JMeter Runner 容器的启动、等待与结果归档。"""

    def __init__(self) -> None:
        self.settings = get_settings()
        self._client: docker.DockerClient | None = None

    @property
    def client(self) -> docker.DockerClient:
        if self._client is None:
            try:
                self._client = docker.from_env()
            except DockerException as exc:
                raise RunnerError("无法连接 Docker，请确认已挂载 docker.sock") from exc
        return self._client

    def launch(
        self,
        run_id: str,
        jmx_path: str,
        target_host: str,
        target_port: str,
        params: dict,
        target_protocol: str = "http",
        target_base_path: str = "",
    ) -> str:
        run_dir = Path(self.settings.data_dir) / "runs" / run_id
        run_dir.mkdir(parents=True, exist_ok=True)

        args = [
            "-n",
            "-t",
            jmx_path,
            "-l",
            str(run_dir / "result.jtl"),
            "-j",
            str(run_dir / "jmeter.log"),
            f"-Jrun_id={run_id}",
            f"-Jthreads={params.get('threads', 10)}",
            f"-Jramp={params.get('ramp', 5)}",
            f"-Jduration={params.get('duration', 60)}",
            f"-Jtarget_host={target_host}",
            f"-Jtarget_port={target_port}",
            f"-Jtarget_protocol={target_protocol}",
            f"-Jtarget_base_path={target_base_path}",
            f"-Jvm_url={self.settings.victoriametrics_url}",
        ]

        try:
            container = self.client.containers.run(
                image=self.settings.jmeter_image,
                name=f"perfpilot-run-{run_id}",
                entrypoint=["jmeter"],
                command=args,
                detach=True,
                network=self.settings.target_network,
                volumes={
                    self.settings.data_volume: {"bind": "/data", "mode": "rw"}
                },
                labels={"perfpilot.run_id": run_id},
                environment={"TZ": "Asia/Shanghai"},
            )
        except DockerException as exc:
            raise RunnerError(f"启动 Runner 容器失败: {exc}") from exc

        return container.id

    def watch(self, run_id: str, container_id: str) -> None:
        """后台线程：等待容器结束，落库日志、JTL 汇总和最终状态。"""
        container = None
        try:
            container = self.client.containers.get(container_id)
            result = container.wait()
            exit_code = int(result.get("StatusCode", 1))

            logs = container.logs(stdout=True, stderr=True).decode(
                "utf-8", errors="replace"
            )
            run_dir = Path(self.settings.data_dir) / "runs" / run_id
            run_dir.mkdir(parents=True, exist_ok=True)
            (run_dir / "console.log").write_text(logs, encoding="utf-8")

            summary = parse_jtl(run_dir / "result.jtl")
            error = None
            if exit_code != 0:
                error = f"Runner 退出码 {exit_code}，请查看 Runner 日志"
            self._finalize(run_id, exit_code, summary, error)
            if exit_code == 0:
                self._post_success(run_id)
        except Exception as exc:
            logger.exception("等待 Runner 结束失败: run_id=%s", run_id)
            self._finalize(run_id, 1, None, f"等待 Runner 结束失败: {exc}")
        finally:
            if container is not None:
                try:
                    container.remove(force=True)
                except Exception:
                    pass

    def _post_success(self, run_id: str) -> None:
        """压测成功后自动出报告并评估告警；失败只记日志，不影响任务状态。"""
        try:
            with SessionLocal() as db:
                run = db.query(TestRun).filter(TestRun.run_id == run_id).one_or_none()
                if run is None or run.status != "SUCCESS":
                    return
                result = run_alert_pipeline(db, run)
                logger.info(
                    "自动报告/告警完成: run_id=%s verdict=%s events=%d",
                    run_id,
                    result["verdict"],
                    len(result["events"]),
                )
        except Exception:
            logger.exception("自动报告/告警流水线失败: run_id=%s", run_id)

    def stop(self, run_id: str) -> bool:
        try:
            containers = self.client.containers.list(
                filters={"label": f"perfpilot.run_id={run_id}"}
            )
            for container in containers:
                container.stop(timeout=5)
            return True
        except DockerException:
            logger.exception("中止 Runner 失败: run_id=%s", run_id)
            return False

    def _finalize(
        self,
        run_id: str,
        exit_code: int,
        summary: dict | None,
        error_message: str | None = None,
    ) -> None:
        with SessionLocal() as db:
            run = db.query(TestRun).filter(TestRun.run_id == run_id).one_or_none()
            if run is None:
                return

            if run.status != "ABORTED":
                run.status = "SUCCESS" if exit_code == 0 else "FAILED"
                run.error_message = error_message
            run.finished_at = datetime.now(timezone.utc)

            if summary:
                existing = (
                    db.query(RunSummary)
                    .filter(RunSummary.run_id == run_id)
                    .one_or_none()
                )
                if existing is None:
                    existing = RunSummary(run_id=run_id)
                    db.add(existing)
                for key, value in summary.items():
                    setattr(existing, key, value)

            db.commit()
            logger.info(
                "压测结束: run_id=%s status=%s exit_code=%s",
                run_id,
                run.status,
                exit_code,
            )


def parse_target(base_url: str) -> tuple[str, str, str, str]:
    """把环境 URL 拆成 JMeter 参数，保留协议和可选 Base Path。"""
    parsed = urlparse(base_url)
    protocol = parsed.scheme.lower()
    if protocol not in {"http", "https"}:
        raise ValueError("Base URL 只支持 http/https")
    if not parsed.hostname:
        raise ValueError("Base URL 必须包含主机名")
    if parsed.username is not None or parsed.password is not None:
        raise ValueError("Base URL 不能包含用户名或密码")
    if parsed.query or parsed.fragment:
        raise ValueError("Base URL 不能包含 query 或 fragment")
    try:
        parsed_port = parsed.port
    except ValueError as exc:
        raise ValueError("Base URL 端口无效") from exc

    port = str(parsed_port or (443 if protocol == "https" else 80))
    base_path = parsed.path.rstrip("/")
    return parsed.hostname, port, protocol, base_path


def start_watch_thread(run_id: str, container_id: str) -> None:
    executor = RunExecutor()
    thread = threading.Thread(
        target=executor.watch, args=(run_id, container_id), daemon=True
    )
    thread.start()
