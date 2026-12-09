"""逐题保存运行进度，同一指纹下断点恢复；以及每轮的端到端总时限。

进度文件写在 `<results-dir>/runs/<版本>-<模型>-<指纹>.json`（不在 results 顶层，避免被 compare.py
当成正式结果汇总）。每题完成后整份重写（先写临时文件再原子替换），中途断电或超时不丢已完成的题。
"""

from __future__ import annotations

import json
import os
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any


class ResumeRefused(RuntimeError):
    """进度文件的指纹与本次不同，或已存在却没有要求恢复。"""


class TurnTimeout(RuntimeError):
    def __init__(self, phase: str, elapsed_ms: int, still_running: bool) -> None:
        super().__init__(f"{phase} 超过时限（{elapsed_ms} 毫秒）")
        self.phase = phase
        self.elapsed_ms = elapsed_ms
        self.still_running = still_running


def call_with_deadline[T](
    fn: Callable[[], T],
    timeout_s: float,
    phase: str,
    grace_s: float = 0.0,
    clock: Callable[[], float] = time.monotonic,
) -> T:
    """在线程里调用 `fn`，超过 `timeout_s` 抛 `TurnTimeout`。

    超时后再等最多 `grace_s` 秒让底层请求自己结束（HTTP 客户端有同样的超时），
    `still_running` 为真时调用方必须停下整次运行，避免迟到的写操作落在下一题的数据上。
    """
    box: dict[str, Any] = {}

    def target() -> None:
        try:
            box["value"] = fn()
        except BaseException as error:  # 原样转交给调用方
            box["error"] = error

    started = clock()
    worker = threading.Thread(target=target, daemon=True)
    worker.start()
    worker.join(timeout_s)
    if worker.is_alive():
        worker.join(grace_s)
        raise TurnTimeout(phase, round((clock() - started) * 1000), worker.is_alive())
    if "error" in box:
        raise box["error"]
    return box["value"]


@dataclass
class RunStore:
    path: Path
    fingerprint: dict[str, Any]
    header: dict[str, Any]
    cases: list[dict[str, Any]] = field(default_factory=list)

    @classmethod
    def open(
        cls, path: Path, fingerprint: dict[str, Any], header: dict[str, Any], resume: bool
    ) -> RunStore:
        if not path.exists():
            store = cls(path, fingerprint, header)
            store.flush("running")
            return store
        if not resume:
            raise ResumeRefused(f"{path} 已存在；要接着跑请加 --resume，要重跑请换结果目录")
        saved = json.loads(path.read_text(encoding="utf-8"))
        if saved.get("fingerprint", {}).get("id") != fingerprint["id"]:
            old = saved.get("fingerprint", {}).get("id")
            raise ResumeRefused(f"指纹不同（进度文件 {old}，本次 {fingerprint['id']}），拒绝恢复")
        return cls(path, fingerprint, header, list(saved.get("cases", [])))

    @property
    def completed(self) -> set[str]:
        return {c["observation"]["case_id"] for c in self.cases}

    def save_case(self, record: dict[str, Any]) -> None:
        self.cases.append(record)
        self.flush("running")

    def flush(self, status: str, extra: dict[str, Any] | None = None) -> None:
        document = {
            **self.header,
            **(extra or {}),
            "run_status": status,
            "fingerprint": self.fingerprint,
            "cases": self.cases,
        }
        self.path.parent.mkdir(parents=True, exist_ok=True)
        temporary = self.path.with_suffix(".tmp")
        temporary.write_text(
            json.dumps(document, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )
        os.replace(temporary, self.path)
