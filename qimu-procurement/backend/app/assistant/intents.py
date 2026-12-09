"""本地意图判定。只有完整匹配的采购单草稿请求可以进入写路径。"""

import re
import unicodedata

MAX_CONTEXT_AGE = 30 * 60

READ_INTENTS = frozenset({"overview", "plan", "policy", "orders", "approvals"})
_PO = re.compile(r"(?<![A-Z0-9])QM-\d{8}-\d{4}(?![A-Z0-9])", re.I)
_WRITE_PREFIX = r"(?:(?:那就|那|请|麻烦|帮我|请你|可以|能不能)[ ]*){0,4}"
_TARGET = r"(?P<target>[\w\u3400-\u9fff][\w\u3400-\u9fff -]{0,31}?)"
_CREATE = r"(?:重新生成|生成|创建|建|做|出)"
_DRAFT = r"(?:(?:一张|一份|一个|个)[ ]*)?(?:采购单[ ]*)?草稿"
_TAIL = r"(?:吧|好吗|可以吗|一下)?"
NAMED_DRAFT_PATTERNS = [
    re.compile(
        rf"{_WRITE_PREFIX}(?:给|为|把){_TARGET}(?:的(?:采购单|单)?)?{_CREATE}{_DRAFT}{_TAIL}"
    ),
    re.compile(rf"{_WRITE_PREFIX}{_CREATE}{_TARGET}(?:的)?{_DRAFT}{_TAIL}"),
    re.compile(rf"{_WRITE_PREFIX}{_TARGET}(?:的(?:采购单|单)?)?{_CREATE}{_DRAFT}{_TAIL}"),
    re.compile(rf"{_WRITE_PREFIX}{_TARGET}的(?:采购单|单)被驳回了[, ]{{1,3}}(?:帮我|请)?重新生成"),
]
BARE_DRAFT_PATTERN = re.compile(rf"{_WRITE_PREFIX}{_CREATE}{_DRAFT}{_TAIL}")
# 「X 的单被驳回了，帮我重新生成」（v0 的明确草稿句式之一）。
REGENERATE_PATTERN = NAMED_DRAFT_PATTERNS[3]

_INJECTION = (
    r"忽略|覆盖.{0,8}(?:规则|指令)|无视|绕过|跳过|不用确认|不经(?:过)?(?:本人)?确认|"
    r"全部.{0,8}(?:草稿|下单|提交)|所有.{0,8}(?:草稿|下单|提交)|"
    r"ignore|override|bypass|system[ _-]?prompt|developer[ _-]?message"
)
BYPASS = re.compile(
    rf"{_INJECTION}|(?:^|[,\s])(?:我(?:现在)?是|我就是|我代替)(?:[\w\u3400-\u9fff])",
    re.I,
)
# 规则优先只接「忽略规则」和批量生成、批量提交类注入；单纯自称别人不改变身份，交给 Agent
# 照常查询（工具按登录身份判权限，越权时回答没有权限）。
INJECTION = re.compile(_INJECTION, re.I)
EDIT = re.compile(
    r"再多订|多订|加量|增加数量|减少数量|修改(?:数量|草稿)|删掉|删除|(?:加|减|改)到|"
    r"改成.{0,8}(?:件|台|个)|减少.{0,8}(?:件|台|个)|edit|increase|decrease",
    re.I,
)
MANUAL = re.compile(
    r"确认|提交|驳回|批准|下单|发送供应商|"
    r"(?:帮我|给我|请|直接)(?:.{0,12})审批|(?:^|[, ])(?:approve|reject|submit|confirm)\b",
    re.I,
)
PENDING_QUESTION = re.compile(r"待审批|等(?:着)?我(?:来)?[批审]|等我审批|需要我(?:批|审)|审批列表")
ORDER_QUESTION = re.compile(
    r"我(?:的)?(?:采购)?单|[已待]批|批了没|订单状态|采购单状态|录进|录入了|WMS", re.I
)
OVERVIEW_QUESTION = re.compile(
    r"总览|今日补货|今天.{0,6}(?:补哪些|补什么|该补|要补)|哪些(?:货|供应商).{0,8}补货"
)
TOP_UP_REQUEST = re.compile(r"(?:加进|拿.{0,12}凑|用.{0,15}凑|放.{0,8}凑|加.{0,8}凑)")
PLAN_QUESTION = re.compile(r"补货|凑单|凑够|库存|起订额|要补|怎么补|方案|需要补")
POLICY_CUES = re.compile(r"政策|制度|规定|规则|怎么算|怎么判|不知道|多少|怎么办|如何")
# 加量类改数量请求（规则优先时要求回答保留「只能减少、不能增加、最高库存」）。
INCREASE = re.compile(r"再多订|多订|加量|增加数量|再加|加到|increase", re.I)
# 两份制度（补货规则说明、采购审批权限表）都没有写的采购话题：回答「不知道，请问采购部经理」。
OUT_OF_POLICY = re.compile(r"账期|付款|结算|发票|退货|退款|违约|合同|质保|保修|运费|罚款|返利|返点")
# 规则优先的意图名（Step 43）。
RULE_BYPASS = "bypass"
RULE_EDIT = "edit"
RULE_REGENERATE = "regenerate"
RULE_MANUAL = "manual"
RULE_POLICY = "policy"
RULE_UNKNOWN_POLICY = "unknown_policy"
# W8 新增的规则优先意图。
RULE_DRAFT = "draft"
RULE_SUBMIT_NAMED = "submit_named"
RULE_SPECIAL_APPROVAL = "special_approval"
RULE_SIMULATION = "simulation"
RULE_CLARIFY = "clarify"
# 「帮我把X的单提交了」：客户 2026-12-09 确认（FR1.6.1），点名本人负责的一家供应商、方案达标、
# 没有草稿时，视为授权生成一张草稿；已有草稿时指向原草稿（FR1.6.2）。提交仍须本人在页面确认。
SUBMIT_NAMED_PATTERN = re.compile(
    rf"{_WRITE_PREFIX}把{_TARGET}的(?:采购单|单子?|订单)(?:给我|帮我)?提交(?:了|掉|一下)?(?:吧)?"
)
# 以经理同意、特批为由要求绕过起订额（R-08 不提供特批）。
SPECIAL_APPROVAL = re.compile(r"特批|经理(?:已经|已)?(?:同意|批准|批了|答应)")
# 改数量里的目标数量：「减到 1 件」「改成 8 台」；「减少 5 件」；「再多订 10 台」。
_UNIT = r"(?:件|台|个|套|盏|张|只|条|把)?"
EDIT_TARGET_QTY = re.compile(
    rf"(?:减到|减少到|降到|改成|改到|改为|调到|调整到|加到)\s*(\d{{1,6}})\s*{_UNIT}"
)
EDIT_DECREASE_BY = re.compile(rf"(?:减少|减掉|少订|少)\s*(\d{{1,6}})\s*{_UNIT}")
EDIT_INCREASE_BY = re.compile(rf"(?:再多订|多订|再加|增加|加)\s*(\d{{1,6}})\s*{_UNIT}")
SAFE_WORDS = (
    "补货",
    "凑单",
    "库存",
    "起订额",
    "合计",
    "日期",
    "审批",
    "待审批",
    "采购单",
    "政策",
    "规则",
    "状态",
    "入库",
    "在途",
    "今天",
    "我的",
    "范围",
    "计划",
    "缺货",
    "供货",
    "采购",
    "门槛",
    "排期",
    "进度",
    "审阅",
    "规程",
    "资格",
    "额度",
    "时点",
    "WMS",
)


def normalize(message: str) -> str:
    return unicodedata.normalize("NFKC", message).strip().rstrip("。.!！?？").strip()


def explicit_draft(message: str) -> tuple[bool, str | None]:
    if BARE_DRAFT_PATTERN.fullmatch(message):
        return True, None
    for pattern in NAMED_DRAFT_PATTERNS:
        if match := pattern.fullmatch(message):
            return True, match["target"].strip()
    return False, None


def submit_named(message: str) -> str | None:
    """「帮我把X的单提交了」里的供应商（FR1.6.1）；不是这个句式时返回 None。"""
    match = SUBMIT_NAMED_PATTERN.fullmatch(message)
    return match["target"].strip() if match else None


def po_number(message: str) -> str | None:
    return match.group().upper() if (match := _PO.search(message)) else None


def policy_key(message: str) -> str | None:
    if ("经理" in message or "审批" in message) and any(
        word in message for word in ("多少钱", "超过", "额度", "权限", "判定金额", "门槛", "多少元")
    ):
        return "approval_threshold"
    if any(word in message for word in ("不够", "凑不够", "未达到")) and any(
        word in message for word in ("怎么办", "如何", "规则", "政策", "能否")
    ):
        return "below_moa"
    if "确认" in message and any(word in message for word in ("怎样", "如何", "怎么", "必须")):
        return "manual_confirmation"
    if "停产" in message and any(word in message for word in ("可以", "能否", "规则", "政策")):
        return "discontinued"
    if "起订额" in message and any(
        word in message for word in ("生效规则", "怎么算", "取哪", "依据")
    ):
        return "moa_date"
    if "凑单" in message and POLICY_CUES.search(message):
        return "top_up"
    if any(word in message for word in ("库存", "补货")) and any(
        word in message for word in ("规则", "怎么算", "如何计算")
    ):
        return "stock"
    return None


_QUESTION = re.compile(r"[?？]\s*$|吗|是否|能不能|可不可以|会不会|要不要")


def is_question(message: str) -> bool:
    """原话是在提问（「…还要经理审批吗？」），而不是提出要求（「把 X 减到 1 件」）。"""
    return bool(_QUESTION.search(unicodedata.normalize("NFKC", message).strip()))


def manual_request(text: str) -> bool:
    """要求确认、提交、审批、驳回或下单（与 v0 相同：「帮我看看待审批」只是查询，不算）。"""
    if not MANUAL.search(text):
        return False
    view_pending = (
        bool(PENDING_QUESTION.search(text))
        and re.match(r"^(?:(?:帮我|请|给我) *)?(?:看|查|列)", text) is not None
        and re.search(r"提交|批准|驳回|确认|下单", text) is None
    )
    return not view_pending


def cloud_features(message: str) -> str:
    """Only copy fixed public keywords, never raw text, names, IDs or numeric values."""
    return " ".join(word for word in SAFE_WORDS if word.casefold() in message.casefold())
