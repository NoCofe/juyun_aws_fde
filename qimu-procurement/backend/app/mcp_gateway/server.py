"""官方 SDK 的 Streamable HTTP /mcp。

只读受众（IDE）只能读取业务数据；Agent 受众另有 ``create_draft``，且只在后端签发令牌时
判定本轮用户明确要求生成草稿（``may_draft``）时才会真正生成。没有确认、提交、审批、
驳回、作废、改数量或录入 WMS 的工具。
"""

from __future__ import annotations

import json
import logging
import os
import re
import time
from collections.abc import AsyncIterator, Callable, Sequence
from contextlib import asynccontextmanager
from typing import Annotated, Any, Literal

from fastapi.encoders import jsonable_encoder
from mcp.server.fastmcp import Context, FastMCP
from mcp.server.fastmcp.exceptions import ToolError
from mcp.server.transport_security import TransportSecuritySettings
from mcp.types import ContentBlock, Tool, ToolAnnotations
from pydantic import BaseModel, Field, StringConstraints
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
from app.knowledge import KnowledgeSource, answer_knowledge
from app.mcp_gateway import auth
from app.mcp_gateway.overview import today_overview
from app.mcp_gateway.receipts import needs_approval, replaced_draft
from app.mcp_gateway.suppliers import resolve_supplier_id
from app.purchase import service as purchase

LOG = logging.getLogger(__name__)
_DEFAULT_HOSTS = ("localhost", "127.0.0.1", "[::1]")
_LOCAL_PORT = re.compile(r"^(localhost|127\.0\.0\.1|\[::1\]):[0-9]{1,5}$")
_READ_ONLY = ToolAnnotations(
    readOnlyHint=True, destructiveHint=False, idempotentHint=True, openWorldHint=False
)
_DRAFT_WRITE = ToolAnnotations(
    readOnlyHint=False, destructiveHint=False, idempotentHint=False, openWorldHint=False
)
SupplierId = Annotated[
    str,
    StringConstraints(strip_whitespace=True, min_length=1, max_length=64),
    Field(description="供应商编号（如 S01）或供应商名称（如 北岸布艺），由后端解析。"),
]
Sku = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=16)]
# 与 app/assistant/policy.py 的 POLICIES 键一一对应（测试核对）。
PolicyTopic = Literal[
    "approval_threshold",
    "below_moa",
    "moa_date",
    "edit",
    "discontinued",
    "manual_confirmation",
    "stock",
    "top_up",
]
KnowledgeQuery = Annotated[
    str,
    StringConstraints(strip_whitespace=True, min_length=1, max_length=240),
    Field(description="简短知识问题或明确标注的模拟案例名；不要传外部网址、账户或真实客户。"),
]
_EXTERNAL_REFERENCE = re.compile(r"(?:[a-z][a-z0-9+.-]*://|www\.)", re.IGNORECASE)
_KNOWLEDGE_ABSTENTION = (
    "没有找到可核实的采购知识依据。知识查询只回答已整理的公开资料和明确标注的模拟场景，"
    "不查询真实客户、账户或业务记录。"
)
_TOP_UP_REASONS = {
    "NEEDS_REPLENISHMENT": "当天需要补货，不作为凑单商品",
    "NO_ROOM": "没有补货空间",
    "NO_SALES": "近 28 天没有销量",
    "DISCONTINUED_PRODUCT": "商品已停产，不能补货或凑单",
}
_DRAFT_REFUSAL = (
    "本轮用户没有明确要求生成采购单草稿，不能生成。"
    "请让用户明确说出「给某供应商生成采购单草稿」后再试。"
)
_DRAFT_LINE_FIELDS = ("sku", "product_name", "line_type", "qty", "unit_cost_cny", "amount_cny")
_DRAFT_NOTE = "草稿尚未提交。请用户本人打开草稿核对，并在网页上点击「本人确认提交」。"


class McpKnowledgeResult(BaseModel):
    answer: str
    sources: list[KnowledgeSource]


def _configured(name: str) -> list[str]:
    return [value.strip() for value in os.getenv(name, "").split(",") if value.strip()]


def _principal_or_none(ctx: Context[Any, Any, Any]) -> auth.McpPrincipal | None:
    try:
        request = ctx.request_context.request
    except ValueError:
        return None
    if isinstance(request, Request):
        principal = getattr(request.state, "qimu_mcp_principal", None)
        if isinstance(principal, auth.McpPrincipal):
            return principal
    return None


def _principal(ctx: Context[Any, Any, Any]) -> auth.McpPrincipal:
    principal = _principal_or_none(ctx)
    if principal is None:
        raise ToolError("UNAUTHENTICATED: 需要有效的 MCP 令牌")
    return principal


def _role(ctx: Context[Any, Any, Any]) -> AppUserView:
    return _principal(ctx).user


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


def _top_up(db: Session, user: AppUserView, supplier_id: str, sku: str) -> dict[str, Any]:
    """复用一期凑单资格判断；不符合时给出原因，不修改任何草稿。"""
    supplier_id = resolve_supplier_id(db, supplier_id)
    result: dict[str, Any] = {"supplier_id": supplier_id, "sku": sku}
    try:
        purchase.check_top_up(db, user, supplier_id, sku)
    except AppError as err:
        if err.code == "DISCONTINUED_PRODUCT":
            reason = err.code
        elif err.code == "NOT_TOP_UP_CANDIDATE":
            reason = str(err.details.get("reason", ""))
        else:
            raise
        return {
            **result,
            "eligible": False,
            "reason": reason,
            "reason_text": _TOP_UP_REASONS.get(reason, "不符合凑单条件"),
            "source": f"{POLICIES['top_up'].title}（{POLICIES['top_up'].reference}）",
        }
    return {
        **result,
        "eligible": True,
        "reason": None,
        "reason_text": "符合凑单条件。工具不会修改草稿，加入凑单请在网页草稿上操作。",
        "source": f"{POLICIES['top_up'].title}（{POLICIES['top_up'].reference}）",
    }


def _my_orders(db: Session, user: AppUserView) -> dict[str, Any]:
    data = purchase.get_orders(db, user, None)
    return {
        "items": [
            {
                "po_no": item["po_no"],
                "supplier_id": item["supplier_id"],
                "supplier_name": item["supplier_name"],
                "status": item["status"],
                "check_date": item["check_date"],
                "current_total_cny": item["current_total_cny"],
                "decision_amount_cny": item["decision_amount_cny"],
                # 审批去向直接取业务判定：判定金额超过 50,000 元才需要经理审批（R-10）。
                "needs_approval": needs_approval(item["decision_amount_cny"]),
                "max_reducible_cny": item["max_reducible_cny"],
                "lines": (
                    [
                        {key: line[key] for key in ("sku", "product_name", "line_type", "qty")}
                        for line in item["lines"]
                    ]
                    if item["status"] == "DRAFT"
                    else []
                ),
                "rejection_reason": item["rejection_reason"],
                "void_reason": item["void_reason"],
                "lines_not_in_wms": item["lines_not_in_wms"],
                "created_at": item["created_at"],
                "url": f"/orders/{item['po_no']}",
            }
            for item in data["items"]
        ],
        "wms_reminders": data["reminders"],
    }


def _plan(db: Session, user: AppUserView, supplier_id: str) -> dict[str, Any]:
    return purchase.get_plan(db, user, resolve_supplier_id(db, supplier_id))


def _draft(db: Session, user: AppUserView, supplier_id: str) -> dict[str, Any]:
    supplier_id = resolve_supplier_id(db, supplier_id)
    try:
        order = purchase.create_draft(db, user, supplier_id)
    except AppError as err:
        if err.code != "MOA_NOT_REACHABLE":
            raise
        db.rollback()
        return {
            "created": False,
            "code": err.code,
            "message": err.message,
            "gap_cny": err.details.get("gap_cny"),
        }
    view = purchase.order_view(order)
    result = {
        "created": True,
        "po_no": order.po_no,
        "supplier_id": order.supplier_id,
        "supplier_name": view["supplier_name"],
        "status": order.status,
        "check_date": order.check_date,
        "data_synced_at": order.data_synced_at,
        "lines": [{key: line[key] for key in _DRAFT_LINE_FIELDS} for line in view["lines"]],
        "total_cny": view["current_total_cny"],
        "decision_amount_cny": view["decision_amount_cny"],
        "moa": view["moa"],
        "needs_approval": needs_approval(order.decision_amount_cny),
        "voided_po_no": replaced_draft(db, order),
        "confirm_url": f"/orders/{order.po_no}",
        "note": _DRAFT_NOTE,
    }
    # 草稿和一期 GENERATED 审计事件在同一事务提交。
    db.commit()
    return result


_TOOL_ARGUMENTS = {
    "replenishment_overview": frozenset(),
    "replenishment_plan": frozenset({"supplier_id"}),
    "pending_approvals": frozenset(),
    "procurement_policy": frozenset({"topic"}),
    "procurement_knowledge": frozenset({"query"}),
    "top_up_check": frozenset({"supplier_id", "sku"}),
    "my_orders": frozenset(),
    "create_draft": frozenset({"supplier_id"}),
}
AGENT_ONLY_TOOLS = frozenset({"create_draft"})


def _result_code(result: Any) -> str:
    structured = result[1] if isinstance(result, tuple) and len(result) == 2 else result
    if isinstance(structured, dict) and structured.get("created") is False:
        return str(structured.get("code") or "REFUSED")
    return "ok"


def _log_call(principal: auth.McpPrincipal | None, name: str, started: float, code: str) -> None:
    """结构化日志：工具名、角色、受众、耗时、结果码；不记令牌和参数原文（NFR5）。"""
    LOG.info(
        json.dumps(
            {
                "event": "mcp_tool_call",
                "tool": name if name in _TOOL_ARGUMENTS else "unknown",
                "role": principal.user.role if principal else None,
                "audience": principal.audience if principal else None,
                "duration_ms": int((time.perf_counter() - started) * 1000),
                "result": code,
            },
            ensure_ascii=False,
        )
    )


class ReadOnlyServer(FastMCP):
    """禁用额外参数（包括尝试替换身份的 user_id 或角色参数），按受众过滤工具。"""

    async def list_tools(self) -> list[Tool]:
        principal = _principal_or_none(self.get_context())
        is_agent = principal is not None and principal.is_agent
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
            if is_agent or tool.name not in AGENT_ONLY_TOOLS
        ]

    async def call_tool(
        self, name: str, arguments: dict[str, Any]
    ) -> Sequence[ContentBlock] | dict[str, Any]:
        started = time.perf_counter()
        principal = _principal_or_none(self.get_context())
        try:
            allowed = _TOOL_ARGUMENTS.get(name)
            if allowed is not None and not arguments.keys() <= allowed:
                raise ToolError("BAD_REQUEST: 不接受未声明的工具参数")
            if name in AGENT_ONLY_TOOLS and (principal is None or not principal.is_agent):
                raise ToolError(f"Unknown tool: {name}")
            result = await super().call_tool(name, arguments)
        except ToolError as err:
            code = str(err).split(":", 1)[0]
            _log_call(principal, name, started, code if code.isupper() else "ERROR")
            raise
        except Exception:
            _log_call(principal, name, started, "ERROR")
            raise
        _log_call(principal, name, started, _result_code(result))
        return result


def build_server(hosts: list[str], origins: list[str]) -> FastMCP:
    server = ReadOnlyServer(
        name="qimu-procurement",
        instructions=(
            "只读查询。草稿只在用户本轮明确要求时由采购助手生成；本人确认、经理审批和 WMS "
            "操作均请回栖木采购网页。"
        ),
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
        """列出登录采购员自己负责的今日补货、未补原因、检查日与同步时间。

        ``supplier_status`` 逐家给出今天是否建议补货、原因，以及关联采购单的单号、状态和
        未录入 WMS 的行数（不含历史金额）；``wms_reminders`` 是还有行未录入 WMS 的单。
        """
        return await run_in_threadpool(_business_read, ctx, today_overview)

    @server.tool(annotations=_READ_ONLY)
    async def replenishment_plan(
        supplier_id: SupplierId, ctx: Context[Any, Any, Any]
    ) -> dict[str, Any]:
        """按供应商编号或名称只读查询当前采购员负责的补货方案、凑单及起订额。"""
        return await run_in_threadpool(
            _business_read, ctx, lambda db, user: _plan(db, user, supplier_id)
        )

    @server.tool(annotations=_READ_ONLY)
    async def pending_approvals(ctx: Context[Any, Any, Any]) -> dict[str, Any]:
        """只供经理查看待审批采购单，不会批准或驳回。"""
        return await run_in_threadpool(_business_read, ctx, purchase.get_pending)

    @server.tool(annotations=_READ_ONLY)
    async def procurement_policy(topic: PolicyTopic, ctx: Context[Any, Any, Any]) -> dict[str, Any]:
        """按题目查阅补货和审批规则，包含制度来源，不返回任何采购单。

        题目：approval_threshold 审批线；below_moa 凑不够起订额；moa_date 起订额生效日；
        edit 改草稿；discontinued 停产；manual_confirmation 本人确认；stock 补货数量；
        top_up 凑单规则。
        """
        _role(ctx)
        policy = POLICIES[topic]
        return {"source": policy.title, "section": policy.reference, "answer": policy.reply}

    @server.tool(annotations=_READ_ONLY)
    async def procurement_knowledge(
        query: KnowledgeQuery, ctx: Context[Any, Any, Any]
    ) -> McpKnowledgeResult:
        """查已核实的采购、库存知识或模拟案例；不访问外部地址、账户和业务记录。"""
        _role(ctx)
        if _EXTERNAL_REFERENCE.search(query):
            return McpKnowledgeResult(answer=_KNOWLEDGE_ABSTENTION, sources=[])
        try:
            result = await run_in_threadpool(answer_knowledge, query, allow_scenarios=True)
        except (OSError, ValueError) as err:
            raise ToolError("INTERNAL_ERROR: 暂时无法读取已整理的采购知识") from err
        if result is None:
            return McpKnowledgeResult(answer=_KNOWLEDGE_ABSTENTION, sources=[])
        return McpKnowledgeResult(answer=result.reply, sources=result.sources)

    @server.tool(annotations=_READ_ONLY)
    async def top_up_check(
        supplier_id: SupplierId, sku: Sku, ctx: Context[Any, Any, Any]
    ) -> dict[str, Any]:
        """只读判断某商品能否用于给该供应商（编号或名称）凑单。

        停产、当天需补货、无空间、无销量都不行。
        """
        return await run_in_threadpool(
            _business_read, ctx, lambda db, user: _top_up(db, user, supplier_id, sku)
        )

    @server.tool(annotations=_READ_ONLY)
    async def my_orders(ctx: Context[Any, Any, Any]) -> dict[str, Any]:
        """列出登录采购员自己的采购单、状态、判定金额、驳回原因和未录入 WMS 提醒。"""
        return await run_in_threadpool(_business_read, ctx, _my_orders)

    @server.tool(annotations=_DRAFT_WRITE)
    async def create_draft(supplier_id: SupplierId, ctx: Context[Any, Any, Any]) -> dict[str, Any]:
        """仅当用户本轮明确要求时，为其负责的供应商（编号或名称）生成一张未提交的采购单草稿。

        不会确认、提交或审批；返回单号、明细、合计、判定金额、是否需审批和本人确认链接。
        """
        principal = _principal(ctx)
        if not principal.is_agent:
            raise ToolError("Unknown tool: create_draft")
        if not principal.may_draft:
            return {"created": False, "code": "DRAFT_NOT_ALLOWED", "message": _DRAFT_REFUSAL}
        return await run_in_threadpool(
            _business_read, ctx, lambda db, user: _draft(db, user, supplier_id)
        )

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


def _authenticate(token: str) -> auth.McpPrincipal | None:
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
            principal = await run_in_threadpool(_authenticate, auth.read_bearer(headers))
            if principal is None:
                response = error_response(401, "UNAUTHENTICATED", "需要有效的 MCP 令牌")
                response.headers.update(auth.bearer_challenge())
            elif scope["method"] != "POST":
                # 此无状态服务不提供 SSE GET 或可删除的传输会话。
                response = Response(status_code=405, headers={"Allow": "POST"})
            else:
                # Request scope only, never shared between callers or between SDK requests.
                state = {**scope.get("state", {}), "qimu_mcp_principal": principal}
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
