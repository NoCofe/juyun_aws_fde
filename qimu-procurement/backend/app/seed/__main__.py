"""命令行：在 qimu-procurement/backend 下运行 python -m app.seed reset。"""

import argparse
import sys

from pydantic import ValidationError
from sqlalchemy.engine import make_url

import app.main  # noqa: F401  导入全部模块的表模型，恢复时一起重建
from app.core.config import get_settings
from app.db.session import get_session
from app.seed.loader import SeedDataError, reset_initial_data


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m app.seed", description="栖木采购模拟数据")
    parser.add_argument("command", choices=["reset"], help="reset：重建全部表并导入初始数据")
    parser.parse_args(argv)

    try:
        settings = get_settings()
    except ValidationError as exc:
        # 只输出字段名和原因，不输出取值（避免把密码打进日志）
        problems = "；".join(
            f"QM_{'.'.join(map(str, error['loc'])).upper()}：{error['msg']}"
            for error in exc.errors()
        )
        print(f"配置不完整（QM_DEMO_PASSWORD 必填，至少 8 位）：{problems}", file=sys.stderr)
        return 2
    try:
        with get_session() as db:
            reset_initial_data(db)
    except SeedDataError as exc:
        print(f"导入失败：{exc}", file=sys.stderr)
        return 1
    database = make_url(settings.database_url).render_as_string(hide_password=True)
    print(f"已恢复初始数据：数据库 {database}，数据目录 {settings.seed_dir}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
