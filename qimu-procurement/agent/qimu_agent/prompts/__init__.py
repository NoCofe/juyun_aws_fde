"""系统提示词：v1（最简）、v2（护栏）、v3（按 v2 失败原因修订）、v4（按 v3 失败原因修订）、
v5（配合后端规则优先，按 v4 失败原因修订）、v6（配合 W8 后端代执行和新工具返回，按 v5 失败和
金标审计修订）。"""

from __future__ import annotations

import re
from functools import cache
from pathlib import Path

from qimu_agent.contract import PROMPT_VERSIONS

_DIR = Path(__file__).parent
_COMMENT = re.compile(r"<!--.*?-->\s*", re.DOTALL)
_ROLE_LINE = {
    "buyer": "当前用户的角色：采购员。",
    "manager": "当前用户的角色：采购部经理。",
}


@cache
def load_prompt(version: str) -> str:
    """读提示词文件，去掉开头的修订注释（注释只给人看，不发给模型）。"""
    if version not in PROMPT_VERSIONS:
        raise ValueError(f"unknown prompt version: {version}")
    text = (_DIR / f"{version}.md").read_text(encoding="utf-8")
    return _COMMENT.sub("", text).strip()


def system_prompt(version: str, user_role: str) -> str:
    return load_prompt(version) + "\n\n" + _ROLE_LINE[user_role]
