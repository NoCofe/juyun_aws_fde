"""所有后端测试共用的 fixture。

- 临时目录固定在 backend/.pytest-tmp/（绝对路径，不随运行目录变化）。
- 每个测试用自己的 SQLite 文件：先在会话开始时导入一次初始数据作为模板，
  每个测试复制一份，互不影响。
- 测试账号密码用下面的测试值，不是真实密码。
"""

import os
import shutil
from collections.abc import Iterator
from pathlib import Path
from typing import TYPE_CHECKING

import pytest

if TYPE_CHECKING:
    from fastapi.testclient import TestClient
    from sqlalchemy.orm import Session

BACKEND_DIR = Path(__file__).resolve().parents[1]
PYTEST_TMP_DIR = BACKEND_DIR / ".pytest-tmp"

TEST_PASSWORD = "test-demo-password"
os.environ["QM_DEMO_PASSWORD"] = TEST_PASSWORD


def pytest_configure(config: pytest.Config) -> None:
    if not config.option.basetemp:
        config.option.basetemp = str(PYTEST_TMP_DIR)


def _use_database(url: str) -> None:
    from app.core.config import get_settings
    from app.db.session import reset_engine

    os.environ["QM_DATABASE_URL"] = url
    get_settings.cache_clear()
    reset_engine()


@pytest.fixture(scope="session")
def seeded_template(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """导入一次初始数据的模板库文件。"""
    from sqlalchemy.orm import Session

    import app.main  # noqa: F401  导入全部模型，保证建表齐全
    from app.db.session import get_engine, reset_engine
    from app.seed.loader import reset_initial_data

    path = tmp_path_factory.mktemp("template") / "seeded.db"
    _use_database(f"sqlite:///{path}")
    with Session(get_engine()) as db:
        reset_initial_data(db)
    reset_engine()
    return path


@pytest.fixture
def db_path(seeded_template: Path, tmp_path: Path) -> Iterator[Path]:
    """本测试独占的数据库文件（已含初始数据）。"""
    from app.db.session import reset_engine

    path = tmp_path / "qimu.db"
    shutil.copyfile(seeded_template, path)
    _use_database(f"sqlite:///{path}")
    yield path
    reset_engine()


@pytest.fixture
def empty_db_url(tmp_path: Path) -> Iterator[str]:
    """本测试独占的空数据库（没有表）。"""
    from app.db.session import reset_engine

    url = f"sqlite:///{tmp_path / 'empty.db'}"
    _use_database(url)
    yield url
    reset_engine()


@pytest.fixture
def db(db_path: Path) -> Iterator["Session"]:
    from sqlalchemy.orm import Session

    from app.db.session import get_engine

    with Session(get_engine(), expire_on_commit=False) as session:
        yield session


@pytest.fixture
def client(db_path: Path) -> Iterator["TestClient"]:
    from fastapi.testclient import TestClient

    from app.main import app

    with TestClient(app) as test_client:
        yield test_client


@pytest.fixture
def login(client: "TestClient"):  # type: ignore[no-untyped-def]
    """登录并返回响应 JSON（token、user）。用法：login("B01")。"""

    def _login(user_id: str, password: str = TEST_PASSWORD) -> dict[str, object]:
        response = client.post(
            "/api/v1/auth/login", json={"user_id": user_id, "password": password}
        )
        assert response.status_code == 200, response.text
        data: dict[str, object] = response.json()
        return data

    return _login
