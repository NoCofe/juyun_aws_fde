"""所有表模型的基类：from app.db.base import Base。"""

from sqlalchemy.orm import DeclarativeBase


class Base(DeclarativeBase):
    """声明式模型基类。各单元的模型继承它，表就登记在 Base.metadata 里。"""
