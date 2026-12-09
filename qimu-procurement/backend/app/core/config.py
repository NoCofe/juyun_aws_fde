"""应用配置：全部从环境变量读取（前缀 QM_），也可以写在 backend/.env 里。

密码、密钥只放环境变量，不写进代码和日志（NFR1）。
"""

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_DIR = Path(__file__).resolve().parents[2]
WORKSPACE_DIR = BACKEND_DIR.parents[1]
DEFAULT_DATABASE_URL = f"sqlite:///{BACKEND_DIR / '.data' / 'qimu.db'}"
DEFAULT_SEED_DIR = WORKSPACE_DIR / "test-data"


class Settings(BaseSettings):
    """运行配置。字段名加前缀 QM_ 就是环境变量名，例如 QM_DATABASE_URL。"""

    model_config = SettingsConfigDict(
        env_prefix="QM_",
        env_file=BACKEND_DIR / ".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    database_url: str = DEFAULT_DATABASE_URL
    seed_dir: Path = DEFAULT_SEED_DIR
    # 4 个测试账号的初始密码，必填；只用于导入时计算哈希。
    demo_password: SecretStr = Field(min_length=8)
    session_hours: int = Field(default=12, ge=1, le=24 * 30)
    agentcore_runtime_arn: str | None = None
    agentcore_region: str = "us-east-1"
    mcp_signing_key: SecretStr | None = None

    # 二期采购助手（契约 6）：rules 为一期规则版（v0），agent-local 调本机 Agent 进程，
    # agentcore 调 AgentCore Runtime（InvokeAgentRuntime）。
    assistant_mode: Literal["rules", "agent-local", "agentcore"] = "rules"
    agent_local_url: str = "http://127.0.0.1:8080/invocations"
    agent_runtime_arn: str | None = None
    agent_qualifier: Literal["STAGING", "PROD"] = "PROD"
    agent_region: str = "us-east-1"
    # Agent 能访问到的后端 MCP 地址（线上为 CloudFront 域名下的 /mcp）。
    agent_tool_url: str = "http://127.0.0.1:8000/mcp"
    # 默认和线上保持 v5；v6 只在评估时用 QM_AGENT_PROMPT_VERSION=v6 显式选择（W8 Step 56）。
    agent_prompt_version: Literal["v1", "v2", "v3", "v4", "v5", "v6"] = "v5"
    agent_model_id: str = "us.amazon.nova-2-lite-v1:0"


@lru_cache
def get_settings() -> Settings:
    """读取一次配置并缓存；测试里改了环境变量后调用 get_settings.cache_clear()。"""
    return Settings()
