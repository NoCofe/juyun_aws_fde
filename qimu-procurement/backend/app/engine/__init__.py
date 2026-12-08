"""补货与凑单计算引擎（契约 C1）。

纯计算、只用标准库：输入 `EngineInput`，输出 `EngineOutput`，同样输入输出完全相同。
"""

from app.engine.planner import compute
from app.engine.types import (
    OPTION_NEGOTIATE_WAIVER,
    OPTION_REPORT_RISK,
    OPTION_WAIT_NEXT_DAY,
    OPTIONS_BELOW_MOA,
    EngineInput,
    EngineOutput,
    ExcludedProduct,
    MoaApplied,
    MoaInput,
    NotReplenished,
    PlanLine,
    ProductInput,
    SupplierInput,
    SupplierMoaInfo,
    SupplierPlan,
    SystemOnOrder,
)

__all__ = [
    "OPTIONS_BELOW_MOA",
    "OPTION_NEGOTIATE_WAIVER",
    "OPTION_REPORT_RISK",
    "OPTION_WAIT_NEXT_DAY",
    "EngineInput",
    "EngineOutput",
    "ExcludedProduct",
    "MoaApplied",
    "MoaInput",
    "NotReplenished",
    "PlanLine",
    "ProductInput",
    "SupplierInput",
    "SupplierMoaInfo",
    "SupplierPlan",
    "SystemOnOrder",
    "compute",
]
