"""评估目标保护：只允许对显式标记为评估用的本机临时库运行会恢复数据的评估。

评估每题都会调用 `/simulation/reset` 恢复初始数据，对演示库或共享灰度站运行会清掉别人的数据。
后端没有报告数据库路径的接口，所以运行器自己做三项可测试的检查，任一不满足就拒绝启动：

1. `--base-url` 必须是本机回环地址（127.0.0.1、localhost、::1），拒绝 CloudFront 灰度站等远端地址；
2. `--eval-db` 必须显式给出，文件名形如 `qimu-eval*.db`，位于 `qimu-procurement/backend/.data/`，
   且不是演示库 `qimu-demo.db`；
3. 写入探针：登录一次（后端会写一行会话记录），登录前后评估库（含 `-wal`）的修改时间或大小必须变化，
   演示库不得变化。这证明 `--base-url` 背后的后端用的就是这个评估库。
"""

from __future__ import annotations

import os
import re
from collections.abc import Callable
from pathlib import Path
from urllib.parse import urlparse

from qimu_eval.dataset import EVAL_ROOT

DATA_DIR = EVAL_ROOT.parent / "backend" / ".data"
DEMO_DB_NAME = "qimu-demo.db"
EVAL_DB_NAME = re.compile(r"^qimu-eval[\w.-]*\.db$")
LOOPBACK = frozenset({"127.0.0.1", "localhost", "::1"})

Stat = Callable[[Path], tuple[int, int] | None]


class TargetRefused(RuntimeError):
    """评估目标不安全，拒绝运行。"""


def check_base_url(base_url: str) -> None:
    host = urlparse(base_url).hostname
    if host not in LOOPBACK:
        raise TargetRefused(
            f"--base-url {base_url} 不是本机地址；评估会恢复数据，只能对本机评估库运行"
        )


def check_eval_db(path: Path | None, data_dir: Path = DATA_DIR) -> Path:
    if path is None:
        raise TargetRefused("必须用 --eval-db 指明后端使用的评估库（.data/qimu-eval*.db）")
    resolved = path.resolve()
    if resolved.name == DEMO_DB_NAME or not EVAL_DB_NAME.match(resolved.name):
        raise TargetRefused(f"{resolved.name} 不是评估库；文件名必须形如 qimu-eval*.db")
    if resolved.parent != data_dir.resolve():
        raise TargetRefused(f"评估库必须位于 {data_dir}，实际是 {resolved.parent}")
    if not resolved.is_file():
        raise TargetRefused(f"评估库 {resolved} 不存在；请先用 QM_DATABASE_URL 指向它启动后端")
    return resolved


def file_stat(path: Path) -> tuple[int, int] | None:
    try:
        info = os.stat(path)
    except FileNotFoundError:
        return None
    return (info.st_mtime_ns, info.st_size)


def _signature(db: Path, stat: Stat) -> tuple[tuple[int, int] | None, ...]:
    return tuple(stat(Path(f"{db}{suffix}")) for suffix in ("", "-wal", "-journal"))


def probe_backend_db(
    eval_db: Path, login: Callable[[], None], data_dir: Path = DATA_DIR, stat: Stat = file_stat
) -> None:
    demo_db = data_dir / DEMO_DB_NAME
    eval_before, demo_before = _signature(eval_db, stat), _signature(demo_db, stat)
    login()
    if _signature(demo_db, stat) != demo_before:
        raise TargetRefused("登录探针写进了演示库 qimu-demo.db：--base-url 指向的后端在用演示库")
    if _signature(eval_db, stat) == eval_before:
        raise TargetRefused(
            f"登录探针没有写入 {eval_db.name}：--base-url 指向的后端没有用这个评估库"
        )


def verify_target(
    base_url: str,
    eval_db: Path | None,
    login: Callable[[], None],
    data_dir: Path = DATA_DIR,
    stat: Stat = file_stat,
) -> Path:
    check_base_url(base_url)
    resolved = check_eval_db(eval_db, data_dir)
    probe_backend_db(resolved, login, data_dir, stat)
    return resolved
