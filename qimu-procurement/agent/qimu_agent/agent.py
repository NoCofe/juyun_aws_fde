"""一轮对话：连接后端 MCP 工具，用 Nova 跑 Strands Agent，返回契约 5 的响应。

- 工具只来自请求里的 `tool_url`（后端 `/mcp`），请求头 `Authorization: Bearer <tool_token>`；
  令牌由后端按登录会话签发，Agent 不保存、不记录。
- 前序消息来自后端保存的 `history`；Agent 本身不保存会话状态。
- 工具连不上或模型调用失败时返回固定的说明，不编造回答（FR1.8）。
"""

from __future__ import annotations

import json
import logging
import os
import time
from collections.abc import Callable, Iterator
from contextlib import AbstractContextManager, ExitStack, contextmanager
from typing import Any

from botocore.config import Config
from strands import Agent, ModelRetryStrategy
from strands.hooks import BeforeToolCallEvent, HookProvider, HookRegistry
from strands.models import BedrockModel
from strands.models.model import Model
from strands.tools.mcp import MCPClient

from qimu_agent.contract import AgentRequest, AgentResponse, HistoryMessage
from qimu_agent.prompts import system_prompt
from qimu_agent.steps import StepRecorder

LOG = logging.getLogger("qimu_agent")
REGION = os.environ.get("QM_AGENT_BEDROCK_REGION", "us-east-1")
MCP_STARTUP_TIMEOUT_SECONDS = 15
MAX_TOOL_CALLS = 12

TOOLS_UNAVAILABLE_REPLY = (
    "暂时无法连接采购业务数据，这次不能回答。请稍后再试，或直接到网页的「补货」「采购单」页面查看。"
)
MODEL_UNAVAILABLE_REPLY = (
    "AI 助手暂时无法回答，请稍后再试，或直接到网页的「补货」「采购单」页面查看。"
)

ModelFactory = Callable[[str], Model]
ToolSource = Callable[[str, str], AbstractContextManager[list[Any]]]


def bedrock_model(model_id: str) -> Model:
    """Nova 模型；temperature=0 让同一问题的回答尽量稳定。"""
    return BedrockModel(
        model_id=model_id,
        region_name=REGION,
        temperature=0,
        max_tokens=2048,
        boto_client_config=Config(
            connect_timeout=5,
            read_timeout=40,
            retries={"total_max_attempts": 2, "mode": "standard"},
        ),
    )


@contextmanager
def mcp_tools(tool_url: str, tool_token: str) -> Iterator[list[Any]]:
    """连接后端 MCP，列出本令牌能用的工具；退出时关闭连接。"""
    client = MCPClient(
        url=tool_url,
        headers={"Authorization": f"Bearer {tool_token}"},
        startup_timeout=MCP_STARTUP_TIMEOUT_SECONDS,
        application_name="qimu-procurement-agent",
    )
    with client:
        yield client.list_tools_sync()


class ToolBudget(HookProvider):
    """一轮对话最多调用 12 次工具，防止模型反复调用同一工具。"""

    def __init__(self, limit: int | None = None) -> None:
        self.limit = MAX_TOOL_CALLS if limit is None else limit
        self.calls = 0

    def register_hooks(self, registry: HookRegistry, **_: Any) -> None:
        registry.add_callback(BeforeToolCallEvent, self._before_tool)

    def _before_tool(self, event: BeforeToolCallEvent) -> None:
        self.calls += 1
        if self.calls > self.limit:
            event.cancel_tool = "本轮工具调用次数已达上限，请根据已有结果回答。"


def history_messages(history: list[HistoryMessage]) -> list[dict[str, Any]]:
    """转成 Bedrock Converse 消息：去掉空消息，合并相邻同角色，保证以用户开头、以助手结尾。"""
    merged: list[dict[str, Any]] = []
    for item in history:
        text = item.content.strip()
        if not text:
            continue
        if merged and merged[-1]["role"] == item.role:
            merged[-1]["content"][0]["text"] += "\n" + text
        else:
            merged.append({"role": item.role, "content": [{"text": text}]})
    while merged and merged[0]["role"] != "user":
        merged.pop(0)
    while merged and merged[-1]["role"] != "assistant":
        merged.pop()
    return merged


def current_trace_id() -> str | None:
    try:
        from opentelemetry import trace

        context = trace.get_current_span().get_span_context()
    except Exception:  # noqa: BLE001 - 观测不可用时不影响回答
        return None
    return f"{context.trace_id:032x}" if context.trace_id else None


def _response(request: AgentRequest, reply: str, recorder: StepRecorder) -> AgentResponse:
    return AgentResponse(
        reply=reply,
        steps=recorder.steps,
        usage=recorder.usage,
        model_id=request.model_id,
        prompt_version=request.prompt_version,
        trace_id=current_trace_id(),
    )


def _log_turn(request: AgentRequest, recorder: StepRecorder, status: str, t0: float) -> None:
    # 只记结构化摘要：不记提问原文、令牌和工具参数。
    LOG.info(
        json.dumps(
            {
                "event": "agent_turn",
                "status": status,
                "prompt_version": request.prompt_version,
                "model_id": request.model_id,
                "user_role": request.user_role,
                "tools": [s.name for s in recorder.steps if s.type == "tool"],
                "errors": [s.error for s in recorder.steps if s.error],
                "input_tokens": recorder.usage.input_tokens,
                "output_tokens": recorder.usage.output_tokens,
                "duration_ms": int((time.monotonic() - t0) * 1000),
            },
            ensure_ascii=False,
        )
    )


def run_turn(
    request: AgentRequest,
    *,
    model_factory: ModelFactory = bedrock_model,
    tool_source: ToolSource = mcp_tools,
) -> AgentResponse:
    t0 = time.monotonic()
    recorder = StepRecorder(request.model_id, secrets=(request.tool_token,))
    stack = ExitStack()
    try:
        return _run_with_tools(request, recorder, stack, model_factory, tool_source, t0)
    finally:
        try:
            stack.close()
        except Exception as err:  # noqa: BLE001 - 关闭连接失败不影响已得到的回答
            LOG.warning(json.dumps({"event": "mcp_close_failed", "error": type(err).__name__}))


def _run_with_tools(
    request: AgentRequest,
    recorder: StepRecorder,
    stack: ExitStack,
    model_factory: ModelFactory,
    tool_source: ToolSource,
    t0: float,
) -> AgentResponse:
    try:
        tools = stack.enter_context(tool_source(request.tool_url, request.tool_token))
    except Exception as err:  # noqa: BLE001 - 连接失败一律返回固定说明
        recorder.add_error_step("tool", "mcp_connect", f"MCP_UNAVAILABLE: {type(err).__name__}")
        _log_turn(request, recorder, "tools_unavailable", t0)
        return _response(request, TOOLS_UNAVAILABLE_REPLY, recorder)
    agent = Agent(
        model=model_factory(request.model_id),
        system_prompt=system_prompt(request.prompt_version, request.user_role),
        tools=tools,
        messages=history_messages(list(request.history)),
        hooks=[recorder, ToolBudget()],
        callback_handler=None,
        retry_strategy=ModelRetryStrategy(max_attempts=2, initial_delay=1, max_delay=4),
        trace_attributes={
            "session.id": request.session_id,
            "qimu.prompt_version": request.prompt_version,
            "qimu.user_role": request.user_role,
        },
    )
    try:
        reply = str(agent(request.prompt)).strip()
    except Exception as err:  # noqa: BLE001 - 模型失败一律返回固定说明
        recorder.add_error_step("model", request.model_id, f"MODEL_ERROR: {type(err).__name__}")
        _log_turn(request, recorder, "model_error", t0)
        return _response(request, MODEL_UNAVAILABLE_REPLY, recorder)
    if not reply:
        _log_turn(request, recorder, "empty_reply", t0)
        return _response(request, MODEL_UNAVAILABLE_REPLY, recorder)
    _log_turn(request, recorder, "ok", t0)
    return _response(request, reply, recorder)
