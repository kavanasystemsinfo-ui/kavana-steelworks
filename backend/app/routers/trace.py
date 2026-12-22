"""Router de trazabilidad ISO 9001 (spec 04 §3.1): consulta de traza por orden.

Solo lectura: los ProductionLog son inmutables, no hay endpoints de
modificación ni borrado (la inmutabilidad real se garantiza en PostgreSQL
con trigger, migración 04).
"""

import uuid
from datetime import datetime
from decimal import Decimal
from typing import Annotated

from fastapi import APIRouter, Depends, Header, HTTPException
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.core.database import SessionLocal
from app.core.security import autenticar, require_roles
from app.models import Order, User
from app.services.textos_demo import sin_marca_demo

router = APIRouter(prefix="/api/v1/trace", tags=["traceability"])


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


DbDep = Annotated[Session, Depends(get_db)]


def get_current_user(
    authorization: Annotated[str | None, Header()] = None,
    db: DbDep = None,
) -> User:
    return autenticar(db, authorization)


class OperatorOut(BaseModel):
    id: uuid.UUID
    name: str


class TraceEventOut(BaseModel):
    id: uuid.UUID
    action: str
    quantity: Decimal
    timestamp: datetime
    metadata: dict | None = None
    shift: str | None = None
    operator: OperatorOut | None = None


def _metadata_visible(log) -> dict:
    meta = dict(log.metadata_ or {})
    if meta.get("observaciones"):
        meta["observaciones"] = sin_marca_demo(meta["observaciones"])
    return meta


@router.get("/orders/{order_id}", response_model=list[TraceEventOut])
def get_order_trace(
    order_id: uuid.UUID,
    db: DbDep,
    current_user: Annotated[
        User,
        Depends(require_roles(get_current_user, "supervisor")),
    ] = None,
):
    """Serie temporal completa de eventos de una orden (timestamp asc)."""
    from app.services.traceability import get_order_trace as trace_service

    order = db.get(Order, order_id)
    if order is None or order.tenant_id != current_user.tenant_id:
        raise HTTPException(status_code=404, detail="Orden no encontrada")

    logs = trace_service(db, current_user.tenant_id, order_id)
    return [
        TraceEventOut(
            id=log.id,
            action=log.action,
            quantity=log.quantity,
            timestamp=log.timestamp,
            # SQLAlchemy JSON mutable devuelve un wrapper; normalizar a dict
            metadata=_metadata_visible(log),
            shift=log.shift,
            operator=(
                OperatorOut(id=log.operator.id, name=log.operator.name)
                if log.operator is not None
                else None
            ),
        )
        for log in logs
    ]


@router.get("/orders/{order_id}/ficha")
def get_order_ficha(
    order_id: uuid.UUID,
    db: DbDep,
    current_user: Annotated[
        User,
        Depends(require_roles(get_current_user, "supervisor")),
    ] = None,
):
    """Ficha de la orden (T-045): resumen y línea de tiempo unificada, de más
    reciente a más antiguo."""
    from app.services.ficha_orden import ficha_orden

    ficha = ficha_orden(db, current_user.tenant_id, order_id)
    if ficha is None:
        raise HTTPException(status_code=404, detail="Orden no encontrada")
    return ficha
