"""AgentCore may classify a read request; it never receives a user identity or database access."""

from __future__ import annotations

import json
import logging
import re
import uuid
from functools import lru_cache
from typing import Any

import boto3  # type: ignore[import-untyped]
from botocore.config import Config  # type: ignore[import-untyped]
from botocore.exceptions import BotoCoreError, ClientError  # type: ignore[import-untyped]

from app.core.config import get_settings

LOG = logging.getLogger(__name__)
READ_INTENTS = frozenset({"overview", "plan", "policy", "orders", "approvals"})
_JSON = "application/json"
_LIMIT = 4096
_RUNTIME_ARN = re.compile(
    r"arn:aws:bedrock-agentcore:(?P<region>[a-z0-9-]+):\d{12}:runtime/[A-Za-z0-9_-]+"
)


@lru_cache(maxsize=4)
def _client(region: str) -> Any:
    return boto3.client(
        "bedrock-agentcore",
        region_name=region,
        config=Config(connect_timeout=2, read_timeout=17, retries={"total_max_attempts": 1}),
    )


def classify_read(message: str) -> str | None:
    """Return a bounded allowlisted label. On absence/failure the local assistant stays usable."""
    settings = get_settings()
    arn = settings.agentcore_runtime_arn
    if not arn or not message or len(message) > 500:
        return None
    match = _RUNTIME_ARN.fullmatch(arn)
    if not match or match.group("region") != settings.agentcore_region:
        LOG.warning("AgentCore routing is disabled: invalid runtime region or ARN")
        return None
    try:
        response = _client(settings.agentcore_region).invoke_agent_runtime(
            agentRuntimeArn=arn,
            runtimeSessionId=uuid.uuid4().hex + uuid.uuid4().hex,
            contentType=_JSON,
            accept=_JSON,
            payload=json.dumps({"text": message}, ensure_ascii=False).encode("utf-8"),
        )
        body = response["response"]
        try:
            if response["statusCode"] != 200 or response["contentType"].split(";")[0] != _JSON:
                return None
            raw = body.read(_LIMIT + 1)
            if len(raw) > _LIMIT:
                return None
            parsed = json.loads(raw)
        finally:
            body.close()
        if not isinstance(parsed, dict) or set(parsed) != {"intent"}:
            return None
        intent = parsed.get("intent")
        return intent if isinstance(intent, str) and intent in READ_INTENTS else None
    except (BotoCoreError, ClientError, KeyError, ValueError, TypeError, OSError, AttributeError):
        # Do not log conversation text, raw AWS errors, credentials, or model output.
        LOG.warning("AgentCore read classification was unavailable")
        return None
