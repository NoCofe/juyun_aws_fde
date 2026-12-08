"""C4 /simulation：操作模拟数据，不连接外部系统。"""

from datetime import date, datetime
from typing import Annotated

from fastapi import APIRouter, Depends
from pydantic import AwareDatetime, BaseModel, Field, StringConstraints
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.identity.deps import current_user
from app.identity.service import AppUserView, require_role
from app.masterdata import service as masterdata
from app.purchase import service as purchase

router = APIRouter(prefix="/simulation", tags=["simulation"])


def simulation_admin(user: AppUserView = Depends(current_user)) -> AppUserView:
    require_role(user, "admin")
    return user


Admin = Annotated[AppUserView, Depends(simulation_admin)]
Database = Annotated[Session, Depends(get_db)]
Identifier = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=32)]
Sku = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=16)]


class SimulationState(BaseModel):
    check_date: date
    data_synced_at: datetime


class SyncRequest(BaseModel):
    synced_at: AwareDatetime


class SyncResult(BaseModel):
    voided_drafts: int


class CheckDateRequest(BaseModel):
    check_date: date


class WmsLineRequest(BaseModel):
    sku: Sku
    qty: int = Field(gt=0, strict=True)
    source_ref: Identifier
    wms_po_id: Identifier | None = None


class ImportedWmsLine(BaseModel):
    wms_po_id: str
    supplier_id: str
    sku: str
    qty: int
    source_ref: str
    status: str


def simulation_state(db: Session) -> SimulationState:
    return SimulationState(
        check_date=masterdata.get_check_date(db),
        data_synced_at=masterdata.get_data_synced_at(db),
    )


@router.get("/state")
def get_state(_: Admin, db: Database) -> SimulationState:
    return simulation_state(db)


@router.post("/sync")
def sync_data(body: SyncRequest, admin: Admin, db: Database) -> SyncResult:
    purchase.lock_mutations(db)
    masterdata.set_sync_time(db, body.synced_at, updated_by=admin.user_id)
    voided = purchase.void_stale_drafts(db, body.synced_at, admin.user_id)
    purchase.refresh_in_wms_status(db, admin.user_id)
    db.commit()
    return SyncResult(voided_drafts=voided)


@router.put("/check-date")
def update_check_date(body: CheckDateRequest, _: Admin, db: Database) -> SimulationState:
    purchase.lock_mutations(db)
    masterdata.set_check_date(db, body.check_date)
    state = simulation_state(db)
    db.commit()
    return state


@router.post("/wms-po-lines", status_code=201)
def import_wms_line(body: WmsLineRequest, admin: Admin, db: Database) -> ImportedWmsLine:
    purchase.lock_mutations(db)
    line = masterdata.insert_wms_po_line(
        db, sku=body.sku, qty=body.qty, source_ref=body.source_ref, wms_po_id=body.wms_po_id
    )
    purchase.refresh_in_wms_status(db, admin.user_id)
    db.commit()
    return ImportedWmsLine(
        wms_po_id=line.wms_po_id,
        supplier_id=line.supplier_id,
        sku=line.sku,
        qty=line.qty,
        source_ref=body.source_ref,
        status=line.status,
    )


@router.post("/reset")
def reset_data(_: Admin, db: Database) -> SimulationState:
    # U1 恢复全部已登记表（包括采购单、流水及审计），同时保留有效的会话。
    purchase.lock_mutations(db)
    masterdata.reset_initial_data(db)
    return simulation_state(db)
