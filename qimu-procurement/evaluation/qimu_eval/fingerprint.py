"""评估运行的版本指纹：同一指纹下才允许断点恢复，门禁 v2 要求全部题目指纹一致。

指纹包含：代码提交和工作区改动摘要、提示词版本和文件哈希、模型编号、数据集和金标版本、
评分器版本、模拟数据种子（test-data 初始 CSV 的哈希）。不含时间，所以同一构建重跑得到同一指纹。
"""

from __future__ import annotations

import hashlib
import json
import subprocess
from collections.abc import Callable
from pathlib import Path
from typing import Any

from qimu_eval.dataset import EVAL_ROOT, Dataset
from qimu_eval.golden import Golden
from qimu_eval.scorers_v2 import SCORER_VERSION

PROCUREMENT_ROOT = EVAL_ROOT.parent
WORKSPACE_ROOT = PROCUREMENT_ROOT.parent
PROMPT_DIR = PROCUREMENT_ROOT / "agent" / "qimu_agent" / "prompts"
DATA_SEED_DIR = WORKSPACE_ROOT / "test-data" / "data 2"
TRACKED_PATHS = (
    "qimu-procurement/backend/app",
    "qimu-procurement/agent/qimu_agent",
    "qimu-procurement/evaluation/qimu_eval",
    "qimu-procurement/evaluation/golden",
    "qimu-procurement/evaluation/datasets",
)

GitRunner = Callable[[list[str]], str]


def sha256_file(path: Path) -> str | None:
    return hashlib.sha256(path.read_bytes()).hexdigest() if path.is_file() else None


def data_seed(directory: Path = DATA_SEED_DIR) -> str | None:
    files = sorted(directory.glob("*.csv")) if directory.is_dir() else []
    if not files:
        return None
    digest = hashlib.sha256()
    for path in files:
        digest.update(path.name.encode("utf-8"))
        digest.update(path.read_bytes())
    return digest.hexdigest()


def run_git(args: list[str]) -> str:
    completed = subprocess.run(
        ["git", *args], cwd=WORKSPACE_ROOT, capture_output=True, text=True, check=True, timeout=30
    )
    return completed.stdout


def git_state(git: GitRunner = run_git) -> dict[str, Any]:
    """提交号，加上受跟踪目录里未提交改动的摘要（有改动时指纹随改动变化）。"""
    try:
        commit = git(["rev-parse", "HEAD"]).strip()
        status = git(["status", "--porcelain", "--", *TRACKED_PATHS])
        diff = git(["diff", "HEAD", "--", *TRACKED_PATHS])
    except (OSError, subprocess.SubprocessError) as error:
        return {"commit": None, "dirty": None, "error": str(error)}
    dirty = bool(status.strip())
    changes = hashlib.sha256((status + diff).encode("utf-8")).hexdigest() if dirty else None
    return {"commit": commit, "dirty": dirty, "changes_sha256": changes}


def build_fingerprint(
    *,
    agent_version: str,
    prompt_version: str,
    model_id: str,
    dataset: Dataset,
    golden: Golden,
    git: dict[str, Any],
    prompt_dir: Path = PROMPT_DIR,
    seed_dir: Path = DATA_SEED_DIR,
) -> dict[str, Any]:
    prompt_file = prompt_dir / f"{prompt_version}.md"
    body = {
        "agent_version": agent_version,
        "git": git,
        "prompt_version": prompt_version,
        "prompt_sha256": sha256_file(prompt_file),
        "model_id": model_id,
        "dataset": dataset.describe() | {"sha256": sha256_file(dataset.path)},
        "golden_version": golden.version,
        "golden_sha256": golden.sha256,
        "scorer_version": SCORER_VERSION,
        "data_seed_sha256": data_seed(seed_dir),
    }
    canonical = json.dumps(body, ensure_ascii=False, sort_keys=True)
    fingerprint = {"id": hashlib.sha256(canonical.encode("utf-8")).hexdigest()[:16], **body}
    # 门禁 v2 直接比较的字段（与 Dataset.describe() 同形）
    fingerprint["dataset"] = dataset.describe()
    fingerprint["dataset_sha256"] = body["dataset"]["sha256"]
    return fingerprint
