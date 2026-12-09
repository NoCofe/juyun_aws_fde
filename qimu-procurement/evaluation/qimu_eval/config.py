"""读取 `config/` 下的价格、门禁和版本说明。"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import yaml

from qimu_eval.dataset import EVAL_ROOT

CONFIG_DIR = EVAL_ROOT / "config"
RESULTS_DIR = EVAL_ROOT / "results"
PRIMARY_MODEL = "us.amazon.nova-2-lite-v1:0"
COMPARISON_MODEL = "us.amazon.nova-pro-v1:0"
VERSIONS = ("v0", "v1", "v2", "v3", "v4", "v5", "v6")


def _load(name: str, directory: Path = CONFIG_DIR) -> dict[str, Any]:
    value = yaml.safe_load((directory / name).read_text(encoding="utf-8"))
    if not isinstance(value, dict):
        raise ValueError(f"{name} 应该是一个映射")
    return value


def prices(directory: Path = CONFIG_DIR) -> dict[str, dict[str, float]]:
    return {
        str(k): {kk: float(vv) for kk, vv in v.items()}
        for k, v in _load("prices.yaml", directory).items()
    }


def gate_rules(directory: Path = CONFIG_DIR) -> dict[str, float]:
    return {str(k): float(v) for k, v in _load("gate.yaml", directory).items()}


def version_notes(directory: Path = CONFIG_DIR) -> dict[str, dict[str, str]]:
    return {
        str(k): {kk: str(vv) for kk, vv in v.items()}
        for k, v in _load("versions.yaml", directory).items()
    }
