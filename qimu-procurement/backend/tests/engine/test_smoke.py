"""冒烟测试：确认测试命令能找到 `app.engine` 包。"""

from importlib.util import find_spec


def test_engine_package_is_on_path() -> None:
    assert find_spec("app.engine") is not None
