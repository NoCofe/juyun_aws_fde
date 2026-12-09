"""AgentCore Runtime 入口：`POST /invocations` 接收契约 5 的请求，返回契约 5 的响应。

本机运行（开发和评估用，与 AgentCore 同一个 HTTP 接口）：

    uv run --project qimu-procurement/agent python -m qimu_agent.app
    # 默认监听 127.0.0.1:8080，可用 QM_AGENT_HOST、QM_AGENT_PORT 修改

AgentCore Runtime 上由 `main.py` 启动（容器内监听 0.0.0.0:8080）。
"""

from __future__ import annotations

import json
import logging
import os
from typing import Any

from bedrock_agentcore.runtime import BedrockAgentCoreApp
from starlette.responses import JSONResponse

from qimu_agent.agent import run_turn
from qimu_agent.contract import InvalidRequest, parse_request

LOG = logging.getLogger("qimu_agent")

app = BedrockAgentCoreApp()


def handle(payload: Any) -> dict[str, Any] | JSONResponse:
    """校验请求并跑一轮对话。请求不合规时返回 400，只说明字段名，不回显内容（可能含令牌）。"""
    try:
        request = parse_request(payload)
    except InvalidRequest as err:
        LOG.warning(json.dumps({"event": "invalid_request", "detail": str(err)}))
        return JSONResponse({"error": "INVALID_REQUEST", "detail": str(err)}, status_code=400)
    return run_turn(request).model_dump(mode="json")


@app.entrypoint
def invoke(payload: Any) -> dict[str, Any] | JSONResponse:
    return handle(payload)


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    host = os.environ.get("QM_AGENT_HOST", "127.0.0.1")
    port = int(os.environ.get("QM_AGENT_PORT", "8080"))
    app.run(port=port, host=host)


if __name__ == "__main__":
    main()
