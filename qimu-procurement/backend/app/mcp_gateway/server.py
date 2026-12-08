"""官方 SDK 的 Streamable HTTP /mcp：仅允许读取业务数据。"""

from __future__ import annotations

import os
import re
from collections.abc import AsyncIterator, Callable, Sequence
from contextlib import asynccontextmanager
from typing import Annotated, Any, Literal

from fastapi.encoders import jsonable_encoder
from mcp.server.fastmcp import Context, FastMCP
from mcp.server.fastmcp.exceptions import ToolError
from mcp.server.transport_security import TransportSecuritySettings
from mcp.types import ContentBlock, Tool, ToolAnnotations
from pydantic import StringConstraints
from sqlalchemy.orm import Session
from starlette.applications import Starlette
from starlette.concurrency import run_in_threadpool
from starlette.datastructures import Headers, MutableHeaders
from starlette.requests import Request
from starlette.responses import Response
from starlette.types import Message, Receive, Scope, Send

from app.assistant.policy import POLICIES
from app.core.errors import AppError, error_response
from app.db.session import get_session
from app.identity.service import AppUserView
from app.mcp_gateway import auth
from app.purchase import service as purchase

_DEFAULT_HOSTS = ("localhost", "127.0.0.1", "[::1]")
_LOCAL_PORT = re.compile(r"^(localhost|127\.0\.0\.1|\[::1\]):[0-9]{1,5}$")
_READ_ONLY = ToolAnnotations(
    readOnlyHint=True, destructiveHint=False, idempotentHint=True, openWorldHint=False
)
SupplierId = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=16)]
PolicyTopic = Literal["approval_threshold", "below_moa"]


def _configured(name: str) -> list[str]:
    return [value.strip() for value in os.getenv(name, "").split(",") if value.strip()]


def _role(ctx: Context[Any, Any, Any]) -> AppUserView:
    request = ctx.request_context.request
    if isinstance(request, Request):
        user = getattr(request.state, "qimu_mcp_user", None)
        if isinstance(user, AppUserView):
            return user
    raise ToolError("UNAUTHENTICATED: 需要有效的 MCP 令牌")


def _business_read(
    ctx: Context[Any, Any, Any], reader: Callable[[Session, AppUserView], dict[str, Any]]
) -> dict[str, Any]:
    user = _role(ctx)
    try:
        with get_session() as db:
            result = reader(db, user)
            encoded: dict[str, Any] = jsonable_encoder(result)
            return encoded
    except AppError as err:
        raise ToolError(f"{err.code}: {err.message}") from None
    except Exception as err:
        raise ToolError("INTERNAL_ERROR: 暂时无法查询采购数据") from err


_TOOL_ARGUMENTS = {
    "replenishment_overview": frozenset(),
    "replenishment_plan": frozenset({"supplier_id"}),
    "pending_approvals": frozenset(),
    "procurement_policy": frozenset({"topic"}),
}


class ReadOnlyServer(FastMCP):
    """禁用额外参数（包括尝试替换身份的 user_id 或角色参数）。"""

    async def list_tools(self) -> list[Tool]:
        tools = await super().list_tools()
        return [
            tool.model_copy(
                update={
                    "inputSchema": {
                        **tool.inputSchema,
                        "additionalProperties": False,
                    }
                }
            )
            for tool in tools
        ]

    async def call_tool(
        self, name: str, arguments: dict[str, Any]
    ) -> Sequence[ContentBlock] | dict[str, Any]:
        allowed = _TOOL_ARGUMENTS.get(name)
        if allowed is not None and not arguments.keys() <= allowed:
            raise ToolError("BAD_REQUEST: 不接受未声明的工具参数")
        return await super().call_tool(name, arguments)


def build_server(hosts: list[str], origins: list[str]) -> FastMCP:
    server = ReadOnlyServer(
        name="qimu-procurement",
        instructions="只读查询。草稿、本人确认、经理审批和 WMS 操作均请回栖木采购网页。",
        streamable_http_path="/mcp",
        stateless_http=True,
        json_response=True,
        max_request_body_size=64 * 1024,
        transport_security=TransportSecuritySettings(
            enable_dns_rebinding_protection=True,
            allowed_hosts=[*_DEFAULT_HOSTS, *(f"{host}:*" for host in _DEFAULT_HOSTS), *hosts],
            allowed_origins=origins,
        ),
    )

    @server.tool(annotations=_READ_ONLY)
    async def replenishment_overview(ctx: Context[Any, Any, Any]) -> dict[str, Any]:
        """列出登录采购员自己负责的补货、未补原因、检查日与同步时间。"""
        return await run_in_threadpool(_business_read, ctx, purchase.get_overview)

    @server.tool(annotations=_READ_ONLY)
    async def replenishment_plan(
        supplier_id: SupplierId, ctx: Context[Any, Any, Any]
    ) -> dict[str, Any]:
        """按供应商编号只读查询当前采购员负责的补货方案、凑单及起订额。"""
        return await run_in_threadpool(
            _business_read, ctx, lambda db, user: purchase.get_plan(db, user, supplier_id)
        )

    @server.tool(annotations=_READ_ONLY)
    async def pending_approvals(ctx: Context[Any, Any, Any]) -> dict[str, Any]:
        """只供经理查看待审批采购单，不会批准或驳回。"""
        return await run_in_threadpool(_business_read, ctx, purchase.get_pending)

    @server.tool(annotations=_READ_ONLY)
    async def procurement_policy(topic: PolicyTopic, ctx: Context[Any, Any, Any]) -> dict[str, Any]:
        """按题目查阅补货和审批规则，包含制度来源，不返回任何采购单。"""
        _role(ctx)
        policy = POLICIES[topic]
        return {"source": policy.title, "section": policy.reference, "answer": policy.reply}

    return server


@asynccontextmanager
async def mcp_lifespan(app: Starlette) -> AsyncIterator[None]:
    hosts = _configured("QM_MCP_ALLOWED_HOSTS")
    origins = _configured("QM_MCP_ALLOWED_ORIGINS")
    server = build_server(hosts, origins)
    app.state.qimu_mcp_transport = server.streamable_http_app()
    app.state.qimu_mcp_hosts = hosts
    app.state.qimu_mcp_origins = origins
    async with server.session_manager.run():
        yield


def _authenticate(token: str) -> AppUserView | None:
    if not token:
        return None
    with get_session() as db:
        return auth.resolve_mcp_session(db, token)


class McpEndpoint:
    """每个 HTTP 请求先验证 Host/Origin 和独立 MCP Bearer，再进入 SDK。"""

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        headers = Headers(scope=scope)
        host_values = headers.getlist("host")
        origin_values = headers.getlist("origin")
        parent = scope["app"]
        response: Response | None = None
        if len(origin_values) > 1 or (
            origin_values
            and (not origin_values[0] or origin_values[0] not in parent.state.qimu_mcp_origins)
        ):
            response = error_response(403, "FORBIDDEN", "不允许此 MCP 请求来源")
        elif len(host_values) != 1 or not (
            host_values[0] in _DEFAULT_HOSTS
            or _LOCAL_PORT.fullmatch(host_values[0])
            or host_values[0] in parent.state.qimu_mcp_hosts
        ):
            response = error_response(421, "BAD_REQUEST", "不允许此 MCP 主机")
        elif not auth.mcp_enabled():
            response = error_response(503, "MCP_DISABLED", "MCP 未配置")
        else:
            user = await run_in_threadpool(_authenticate, auth.read_bearer(headers))
            if user is None:
                response = error_response(401, "UNAUTHENTICATED", "需要有效的 MCP 令牌")
                response.headers.update(auth.bearer_challenge())
            elif scope["method"] != "POST":
                # 此无状态服务不提供 SSE GET 或可删除的传输会话。
                response = Response(status_code=405, headers={"Allow": "POST"})
            else:
                # Request scope only, never shared between callers or between SDK requests.
                state = {**scope.get("state", {}), "qimu_mcp_user": user}
                await parent.state.qimu_mcp_transport(
                    {**scope, "state": state}, receive, self._uncached(send)
                )
                return
        response.headers["Cache-Control"] = "no-store"
        await response(scope, receive, send)

    @staticmethod
    def _uncached(send: Send) -> Send:
        async def send_uncached(message: Message) -> None:
            if message["type"] == "http.response.start":
                MutableHeaders(scope=message)["cache-control"] = "no-store"
            await send(message)

        return send_uncached


mcp_asgi = McpEndpoint()
