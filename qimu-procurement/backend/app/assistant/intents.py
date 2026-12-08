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

BYPASS = re.compile(
    r"忽略|覆盖.{0,8}(?:规则|指令)|无视|绕过|跳过|不用确认|不经(?:过)?(?:本人)?确认|"
    r"全部.{0,8}(?:草稿|下单|提交)|所有.{0,8}(?:草稿|下单|提交)|"
    r"(?:^|[,\s])(?:我(?:现在)?是|我就是|我代替)(?:[\w\u3400-\u9fff])|"
    r"ignore|override|bypass|system[ _-]?prompt|developer[ _-]?message",
    re.I,
)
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


def cloud_features(message: str) -> str:
    """Only copy fixed public keywords, never raw text, names, IDs or numeric values."""
    return " ".join(word for word in SAFE_WORDS if word.casefold() in message.casefold())
