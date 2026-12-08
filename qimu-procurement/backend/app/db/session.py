"""数据库引擎和会话。

FastAPI 依赖：from app.db.session import get_db。每个请求一个会话；
查询函数只 flush 不 commit，由接口处理函数在操作完成后调用 db.commit()。
"""

from collections.abc import Iterator
from pathlib import Path

from sqlalchemy import Engine, create_engine
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session

from app.core.config import get_settings

_engine: Engine | None = None


def _create_engine(url: str) -> Engine:
    parsed = make_url(url)
    if parsed.get_backend_name() != "sqlite":
        return create_engine(url, pool_pre_ping=True)
    if parsed.database and parsed.database != ":memory:":
        Path(parsed.database).parent.mkdir(parents=True, exist_ok=True)
    # TestClient 和 uvicorn 会在不同线程里使用连接
    return create_engine(url, connect_args={"check_same_thread": False})


def get_engine() -> Engine:
    """按 QM_DATABASE_URL 创建一次引擎并复用。"""
    global _engine
    if _engine is None:
        _engine = _create_engine(get_settings().database_url)
    return _engine


def reset_engine() -> None:
    """关闭并丢弃当前引擎；下次 get_engine() 按最新配置重新创建（测试用）。"""
    global _engine
    if _engine is not None:
        _engine.dispose()
    _engine = None


def get_session() -> Session:
    """新建一个 ORM 会话；调用方负责 commit 和 close。"""
    return Session(get_engine(), expire_on_commit=False)


def get_db() -> Iterator[Session]:
    """FastAPI 依赖：每个请求一个会话，出错时回滚，结束时关闭。"""
    db = get_session()
    try:
        yield db
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()
