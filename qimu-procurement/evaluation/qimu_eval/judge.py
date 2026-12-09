"""LLM 评审「回答有依据」：用 Bedrock Converse 调 Nova 2 Lite。

只在真实评估（Step 21）时创建；单元测试用替身，不读取 AWS 凭据。
"""

from __future__ import annotations

import json
import re
from typing import Any

DEFAULT_JUDGE_MODEL = "us.amazon.nova-2-lite-v1:0"
DEFAULT_REGION = "us-east-1"
DEFAULT_PROFILE = "juyun"
_JSON = re.compile(r"\{.*\}", re.S)


def parse_verdict(text: str) -> dict[str, Any]:
    """从评审输出里取出第一个 JSON 对象；取不到时返回带原文的空分。"""
    match = _JSON.search(text)
    if not match:
        return {"score": None, "reason": text[:200]}
    try:
        value = json.loads(match.group())
    except json.JSONDecodeError:
        return {"score": None, "reason": text[:200]}
    return value if isinstance(value, dict) else {"score": None, "reason": text[:200]}


class BedrockJudge:
    def __init__(
        self,
        model_id: str = DEFAULT_JUDGE_MODEL,
        region: str = DEFAULT_REGION,
        profile: str | None = DEFAULT_PROFILE,
        client: Any = None,
    ) -> None:
        self.model_id = model_id
        if client is None:
            import boto3

            client = boto3.Session(profile_name=profile, region_name=region).client(
                "bedrock-runtime"
            )
        self._client = client

    def score(self, prompt: str) -> dict[str, Any]:
        response = self._client.converse(
            modelId=self.model_id,
            messages=[{"role": "user", "content": [{"text": prompt}]}],
            inferenceConfig={"temperature": 0, "maxTokens": 300},
        )
        blocks = response["output"]["message"]["content"]
        return parse_verdict("".join(block.get("text", "") for block in blocks))
