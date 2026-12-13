from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field


class ProjectCreate(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    description: str | None = None


class ProjectOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    description: str | None
    created_at: datetime


class EnvironmentCreate(BaseModel):
    name: str = Field(min_length=1, max_length=50)
    base_url: str = Field(min_length=1, max_length=500)
    headers_enc: str | None = None


class EnvironmentOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    project_id: int
    name: str
    base_url: str
    created_at: datetime


class ScenarioCreate(BaseModel):
    project_id: int
    name: str = Field(min_length=1, max_length=100)
    params_json: dict = Field(default_factory=dict)


class ScenarioUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=100)
    params_json: dict | None = None


class ScenarioOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    project_id: int
    name: str
    jmx_path: str | None
    params_json: dict
    created_at: datetime
    updated_at: datetime


class RunCreate(BaseModel):
    scenario_id: int
    environment_id: int
    params: dict = Field(default_factory=dict)
    name: str | None = Field(default=None, max_length=100)


class RunOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    run_id: str
    name: str | None = None
    scenario_id: int
    env_id: int
    status: str
    trigger_type: str
    params_json: dict
    error_message: str | None = None
    started_at: datetime | None
    finished_at: datetime | None
    created_at: datetime


class RunSummaryOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    run_id: str
    tps_avg: float | None
    rt_avg: float | None
    rt_p50: float | None
    rt_p90: float | None
    rt_p95: float | None
    rt_p99: float | None
    error_rate: float | None
    total_samples: int | None


class BaselineCreate(BaseModel):
    name: str = Field(min_length=1, max_length=100)


class BaselineOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    scenario_id: int
    env_id: int
    run_id: str
    name: str
    snapshot_json: dict
    created_at: datetime


class AlertRuleCreate(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    scenario_id: int | None = None
    min_level: str = Field(default="WARN", pattern="^(PASS|WARN|FAIL)$")
    enabled: bool = True


class AlertRuleUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=100)
    min_level: str | None = Field(default=None, pattern="^(PASS|WARN|FAIL)$")
    enabled: bool | None = None


class AlertRuleOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    scenario_id: int | None
    min_level: str
    channel: str
    enabled: bool
    created_at: datetime


class AlertEventOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    rule_id: int | None
    run_id: str | None
    source: str
    dedupe_key: str | None = None
    level: str
    title: str
    content: str
    status: str
    error: str | None
    created_at: datetime
