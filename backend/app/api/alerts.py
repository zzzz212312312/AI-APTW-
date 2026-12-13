import logging

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.response import ok
from app.db.session import get_db
from app.models import AlertEvent, AlertRule, Scenario, TestRun
from app.schemas.domain import (
    AlertEventOut,
    AlertRuleCreate,
    AlertRuleOut,
    AlertRuleUpdate,
)
from app.services.alert import (
    build_infra_message,
    build_infra_text,
    run_alert_pipeline,
    send_feishu,
)
from app.services.report import ReportError

logger = logging.getLogger(__name__)
router = APIRouter()


class AlertmanagerAlert(BaseModel):
    status: str = "firing"
    labels: dict[str, str] = Field(default_factory=dict)
    annotations: dict[str, str] = Field(default_factory=dict)
    startsAt: str | None = None
    endsAt: str | None = None
    fingerprint: str | None = None


class AlertmanagerPayload(BaseModel):
    status: str = "firing"
    alerts: list[AlertmanagerAlert] = Field(default_factory=list)
    groupKey: str | None = None


def _rule_out(rule: AlertRule) -> dict:
    return AlertRuleOut.model_validate(rule).model_dump(mode="json")


def _event_out(event: AlertEvent) -> dict:
    return AlertEventOut.model_validate(event).model_dump(mode="json")


@router.get("/alert-rules")
def list_rules(db: Session = Depends(get_db)) -> dict:
    rules = db.query(AlertRule).order_by(AlertRule.created_at.desc()).all()
    return ok([_rule_out(rule) for rule in rules])


@router.post("/alert-rules")
def create_rule(payload: AlertRuleCreate, db: Session = Depends(get_db)) -> dict:
    if payload.scenario_id is not None and db.get(Scenario, payload.scenario_id) is None:
        raise HTTPException(status_code=404, detail="场景不存在")

    rule = AlertRule(
        name=payload.name,
        scenario_id=payload.scenario_id,
        min_level=payload.min_level,
        channel="feishu",
        enabled=payload.enabled,
    )
    db.add(rule)
    db.commit()
    db.refresh(rule)
    return ok(_rule_out(rule))


@router.patch("/alert-rules/{rule_id}")
def update_rule(
    rule_id: int, payload: AlertRuleUpdate, db: Session = Depends(get_db)
) -> dict:
    rule = db.get(AlertRule, rule_id)
    if rule is None:
        raise HTTPException(status_code=404, detail="告警规则不存在")

    if payload.name is not None:
        rule.name = payload.name
    if payload.min_level is not None:
        rule.min_level = payload.min_level
    if payload.enabled is not None:
        rule.enabled = payload.enabled
    db.commit()
    db.refresh(rule)
    return ok(_rule_out(rule))


@router.delete("/alert-rules/{rule_id}")
def delete_rule(rule_id: int, db: Session = Depends(get_db)) -> dict:
    rule = db.get(AlertRule, rule_id)
    if rule is None:
        raise HTTPException(status_code=404, detail="告警规则不存在")
    db.delete(rule)
    db.commit()
    return ok({"id": rule_id, "deleted": True})


@router.get("/alert-events")
def list_events(
    run_id: str | None = None,
    limit: int = Query(default=50, ge=1, le=200),
    db: Session = Depends(get_db),
) -> dict:
    query = db.query(AlertEvent)
    if run_id is not None:
        query = query.filter(AlertEvent.run_id == run_id)
    events = query.order_by(AlertEvent.created_at.desc()).limit(limit).all()
    return ok([_event_out(event) for event in events])


@router.post("/alerts/alertmanager")
def alertmanager_webhook(
    payload: AlertmanagerPayload, db: Session = Depends(get_db)
) -> dict:
    """接收 Alertmanager 回调，firing 告警与 resolved 恢复统一发送飞书并留痕。"""
    settings = get_settings()
    stats = {"firing": 0, "resolved": 0, "skipped": 0, "events": []}

    for alert in payload.alerts:
        state = alert.status
        if state not in ("firing", "resolved"):
            stats["skipped"] += 1
            continue

        labels = alert.labels
        alertname = labels.get("alertname") or "UnknownAlert"
        severity = labels.get("severity") or "warning"
        instance = labels.get("instance") or "-"
        summary = alert.annotations.get("summary") or alertname
        description = alert.annotations.get("description") or "-"
        fingerprint = alert.fingerprint or f"{alertname}:{instance}"
        # Alertmanager 会重复推送同一告警组，用指纹+起始时间+状态去重
        dedupe_key = f"infra:{fingerprint}:{alert.startsAt or ''}:{state}"

        existing = (
            db.query(AlertEvent)
            .filter(AlertEvent.dedupe_key == dedupe_key)
            .one_or_none()
        )
        if existing is not None:
            stats["skipped"] += 1
            continue

        resolved = state == "resolved"
        message = build_infra_message(
            alertname=alertname,
            severity=severity,
            instance=instance,
            summary=summary,
            description=description,
            resolved=resolved,
        )
        event = AlertEvent(
            source="infra",
            rule_id=None,
            run_id=None,
            dedupe_key=dedupe_key,
            level="PASS" if resolved else ("FAIL" if severity == "critical" else "WARN"),
            title=message["card"]["header"]["title"]["content"],
            content=build_infra_text(
                alertname=alertname,
                severity=severity,
                instance=instance,
                summary=summary,
                description=description,
                resolved=resolved,
            ),
            status="SENT",
        )

        if not settings.feishu_webhook:
            event.status = "SKIPPED"
            event.error = "未配置 FEISHU_WEBHOOK"
        else:
            try:
                send_feishu(settings.feishu_webhook, settings.feishu_secret, message)
            except Exception as exc:  # noqa: BLE001 - 通知失败不能影响回调响应
                event.status = "FAILED"
                event.error = str(exc)
                logger.warning(
                    "基础设施告警发送失败: alert=%s err=%s", alertname, exc
                )

        db.add(event)
        db.commit()
        db.refresh(event)
        stats[state] += 1
        stats["events"].append(_event_out(event))

    return ok(stats)


@router.post("/runs/{run_id}/alerts/evaluate")
def evaluate_alerts(run_id: str, db: Session = Depends(get_db)) -> dict:
    """手动触发一次报告生成与告警评估，用于验收和补发。"""
    run = db.query(TestRun).filter(TestRun.run_id == run_id).one_or_none()
    if run is None:
        raise HTTPException(status_code=404, detail="压测任务不存在")
    if run.status != "SUCCESS":
        raise HTTPException(status_code=409, detail="只有成功的任务才能评估告警")

    try:
        result = run_alert_pipeline(db, run)
    except ReportError as exc:
        raise HTTPException(status_code=400, detail=str(exc))

    return ok(
        {
            "run_id": run.run_id,
            "verdict": result["verdict"],
            "events": [_event_out(event) for event in result["events"]],
        }
    )
