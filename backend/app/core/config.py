from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """平台配置，全部来自环境变量，禁止硬编码。"""

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    app_name: str = "PerfPilot"
    app_version: str = "0.2.0"
    log_level: str = "INFO"

    database_url: str = (
        "postgresql+psycopg://perfpilot:perfpilot@localhost:15432/perfpilot"
    )
    api_token: str = ""

    victoriametrics_url: str = "http://victoriametrics:8428"

    # 执行层：后端通过 Docker Socket 启动 JMeter Runner
    jmeter_image: str = "perfpilot/jmeter:5.6.3"
    target_network: str = "perfpilot-target"
    data_dir: str = "/data"
    data_volume: str = "perfpilot-platform-data"

    # 阶段 3 告警：飞书自定义机器人；报告链接使用宿主机可访问地址
    feishu_webhook: str = ""
    feishu_secret: str = ""
    report_base_url: str = "http://localhost:8090"

    # 阶段 4 AI 分析：密钥只从本地环境注入，不写入归档或日志
    deepseek_api_key: str = ""
    deepseek_base_url: str = "https://api.deepseek.com"
    deepseek_model: str = "deepseek-chat"
    deepseek_timeout_seconds: float = 45.0
    deepseek_max_retries: int = 1
    ai_max_steps: int = 6
    ai_max_tokens: int = 1600
    ai_total_timeout_seconds: float = 120.0


@lru_cache
def get_settings() -> Settings:
    return Settings()
