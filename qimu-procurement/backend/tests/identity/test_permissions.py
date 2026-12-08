"""权限判断（FR1.3、FR1.5、FR1.6）。"""

import pytest
from sqlalchemy.orm import Session

from app.core.errors import AppError
from app.identity.service import AppUserView, can_access_supplier, require_role

LIN_YUE = AppUserView(user_id="B01", name="林悦", role="buyer")
ZHOU_HANG = AppUserView(user_id="B02", name="周航", role="buyer")
MANAGER = AppUserView(user_id="M01", name="陈思远", role="manager")
ADMIN = AppUserView(user_id="admin", name="管理员", role="admin")


def test_buyer_can_access_only_own_suppliers(db: Session) -> None:
    assert can_access_supplier(db, LIN_YUE, "S01")
    assert not can_access_supplier(db, LIN_YUE, "S05")
    assert can_access_supplier(db, ZHOU_HANG, "S05")
    assert not can_access_supplier(db, ZHOU_HANG, "S01")
    assert not can_access_supplier(db, LIN_YUE, "S99")


def test_non_buyers_cannot_access_suppliers(db: Session) -> None:
    assert not can_access_supplier(db, MANAGER, "S01")
    assert not can_access_supplier(db, ADMIN, "S01")


def test_require_role() -> None:
    require_role(ADMIN, "admin")
    with pytest.raises(AppError) as error:
        require_role(LIN_YUE, "admin")
    assert (error.value.http_status, error.value.code) == (403, "FORBIDDEN")
    assert error.value.details == {}
