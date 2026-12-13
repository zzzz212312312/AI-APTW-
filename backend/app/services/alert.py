"""告警规则引擎 + 飞书自定义机器人通知。"""

import base64
import hashlib
import hmac
import logging
import time

import httpx

from app.models import AlertEvent, AlertRule, Baseline, Environment, Scenario
from app.services.report import create_report, write_report

logger = logging.getLogger(__name__)

LEVELS = {"PASS": 0, "WARN": 1, "FAIL": 2}
LEVEL_COLORS = {"PASS": "green", "WARN": "orange", "FAIL": "red"}
SEVERITY_COLORS = {"critical": "red", "warning": "orange", "info": "blue"}


class AlertError(RuntimeError):
    pass


def rule_matches(rule, scenario_id: int, verdict: str | None) -> bool:
    """规则命中条件：启用、场景匹配（空=全部）、结论等级不低于阈值。"""
    if not rule.enabled or verdict not in LEVELS:
        return False
    if rule.scenario_id is not None and rule.scenario_id != scenario_id:
        return False
    return LEVELS[verdict] >= LEVELS.get(rule.min_level, 1)


def _diff_lines(report: dict) -> list[str]:
    compare = report.get("compare") or {}
    lines = []
    for diff in compare.get("diffs", []):
        if diff["status"] in ("WARN", "FAIL"):
            pct = (
                f"{diff['delta_pct'] * 100:.2f}%"
                if diff.get("delta_pct") is not None
                else "-"
            )
            lines.append(
                f"{diff['label']}: 基线 {diff['baseline']} → 本轮 {diff['current']}"
                f"（{pct}）[{diff['status']}]"
            )
    return lines or ["各项指标均在阈值内"]


def build_message(run, report: dict, report_url: str) -> dict:
    """飞书互动卡片：标题固定带 PerfPilot，兼容机器人关键词安全设置。"""
    verdict = report["verdict"]
    action = "通过通知" if verdict == "PASS" else "劣化告警"
    title = f"PerfPilot 压测{action}｜{report['scenario_name']}"
    lines = _diff_lines(report)

    return {
        "msg_type": "interactive",
        "card": {
            "config": {"wide_screen_mode": True},
            "header": {
                "template": LEVEL_COLORS.get(verdict, "grey"),
                "title": {"tag": "plain_text", "content": title},
            },
            "elements": [
                {
                    "tag": "div",
                    "fields": [
                        {
                            "is_short": True,
                            "text": {
                                "tag": "lark_md",
                                "content": f"**场景**\n{report['scenario_name']}",
                            },
                        },
                        {
                            "is_short": True,
                            "text": {
                                "tag": "lark_md",
                                "content": f"**结论**\n{verdict}",
                            },
                        },
                        {
                            "is_short": False,
                            "text": {
                                "tag": "lark_md",
                                "content": f"**run_id**\n{run.run_id}",
                            },
                        },
                    ],
                },
                {
                    "tag": "div",
                    "text": {
                        "tag": "lark_md",
                        "content": "**指标明细**\n" + "\n".join(lines),
                    },
                },
                {
                    "tag": "div",
                    "text": {
                        "tag": "lark_md",
                        "content": f"[查看完整报告]({report_url})",
                    },
                },
            ],
        },
    }


def build_summary_text(run, report: dict, report_url: str) -> str:
    lines = [
        f"PerfPilot {report['verdict']} | 场景 {report['scenario_name']} | run {run.run_id}",
        *_diff_lines(report),
        f"报告: {report_url}",
    ]
    return "\n".join(lines)


def build_infra_text(
    *,
    alertname: str,
    severity: str,
    instance: str,
    summary: str,
    description: str,
    resolved: bool,
) -> str:
    """基础设施告警的纯文本留痕内容。"""
    state = "RESOLVED" if resolved else "FIRING"
    return "\n".join(
        [
            f"PerfPilot {state} | {alertname} | severity={severity} | instance={instance}",
            f"摘要: {summary}",
            f"详情: {description}",
        ]
    )


def build_infra_message(
    *,
    alertname: str,
    severity: str,
    instance: str,
    summary: str,
    description: str,
    resolved: bool,
) -> dict:
    """基础设施告警飞书卡片：标题固定带 PerfPilot，兼容机器人关键词。"""
    action = "基础设施恢复" if resolved else "基础设施告警"
    title = f"PerfPilot {action}｜{alertname}"
    color = "green" if resolved else SEVERITY_COLORS.get(severity, "grey")

    return {
        "msg_type": "interactive",
        "card": {
            "config": {"wide_screen_mode": True},
            "header": {
                "template": color,
                "title": {"tag": "plain_text", "content": title},
            },
            "elements": [
                {
                    "tag": "div",
                    "fields": [
                        {
                            "is_short": True,
                            "text": {
                                "tag": "lark_md",
                                "content": f"**告警**\n{alertname}",
                            },
                        },
                        {
                            "is_short": True,
                            "text": {
                                "tag": "lark_md",
                                "content": f"**级别**\n{severity}",
                            },
                        },
                        {
                            "is_short": False,
                            "text": {
                                "tag": "lark_md",
                                "content": f"**实例**\n{instance}",
                            },
                        },
                    ],
                },
                {
                    "tag": "div",
                    "text": {
                        "tag": "lark_md",
                        "content": f"**摘要**\n{summary}\n**详情**\n{description}",
                    },
                },
            ],
        },
    }


def feishu_sign(secret: str, timestamp: str) -> str:
    """飞书签名校验：HMAC-SHA256(key=timestamp+'\\n'+secret, 空消息) 后 Base64。"""
    key = f"{timestamp}\n{secret}".encode("utf-8")
    digest = hmac.new(key, b"", hashlib.sha256).digest()
    return base64.b64encode(digest).decode()


def send_feishu(webhook: str, secret: str, message: dict) -> None:
    if not webhook:
        raise AlertError("未配置 FEISHU_WEBHOOK")

    payload = dict(message)
    if secret:
        timestamp = str(int(time.time()))
        payload["timestamp"] = timestamp
        payload["sign"] = feishu_sign(secret, timestamp)

    with httpx.Client(timeout=10) as client:
        response = client.post(webhook, json=payload)
        response.raise_for_status()
        body = response.json()

    code = body.get("code", body.get("StatusCode", 0))
    if code != 0:
        raise AlertError(f"飞书返回错误: {body}")


def run_alert_pipeline(db, run) -> dict:
    """压测成功后的流水线：生成报告 -> 匹配规则 -> 发送告警并留痕。"""
    from app.core.config import get_settings

    settings = get_settings()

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

    report = create_report(
        run=run,
        scenario_name=scenario.name if scenario else str(run.scenario_id),
        environment_name=environment.name if environment else str(run.env_id),
        baseline=baseline,
        data_dir=settings.data_dir,
    )
    write_report(report, settings.data_dir)

    verdict = report["verdict"]
    if verdict is None:
        logger.info("无可用基线，跳过告警: run_id=%s", run.run_id)
        return {"verdict": None, "events": []}

    report_url = (
        settings.report_base_url.rstrip("/")
        + f"/api/runs/{run.run_id}/report/download"
    )
    rules = db.query(AlertRule).filter(AlertRule.enabled.is_(True)).all()
    events = []

    for rule in rules:
        if not rule_matches(rule, run.scenario_id, verdict):
            continue

        existing = (
            db.query(AlertEvent)
            .filter(AlertEvent.rule_id == rule.id, AlertEvent.run_id == run.run_id)
            .one_or_none()
        )
        if existing is not None:  # run_id + rule_id 去重，避免告警风暴
            events.append(existing)
            continue

        message = build_message(run, report, report_url)
        event = AlertEvent(
            rule_id=rule.id,
            run_id=run.run_id,
            source="gate",
            dedupe_key=f"rule:{rule.id}:run:{run.run_id}",
            level=verdict,
            title=message["card"]["header"]["title"]["content"],
            content=build_summary_text(run, report, report_url),
            status="SENT",
        )

        if not settings.feishu_webhook:
            event.status = "SKIPPED"
            event.error = "未配置 FEISHU_WEBHOOK"
        else:
            try:
                send_feishu(settings.feishu_webhook, settings.feishu_secret, message)
            except Exception as exc:
                event.status = "FAILED"
                event.error = str(exc)
                logger.warning("飞书发送失败: run_id=%s err=%s", run.run_id, exc)

        db.add(event)
        db.commit()
        db.refresh(event)
        events.append(event)

    return {"verdict": verdict, "events": events}
