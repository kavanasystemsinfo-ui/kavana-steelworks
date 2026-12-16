"""Cuándo se acaba cada orden activa, contando la cola de cada puesto."""

import uuid

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.models import Order, OrderLine, Workstation


def horas_previstas(db: Session, tenant_id: uuid.UUID) -> dict[uuid.UUID, float | None]:
    """Horas de trabajo hasta acabar cada orden activa; None si a algún paso le falta ritmo.

    Cada puesto hace primero lo que ya tiene en marcha y después el resto por orden de alta,
    que es como reparte el trabajo la planta. Los pasos de una orden se solapan (cada uno
    arranca en cuanto le llegan piezas), pero ninguno acaba antes que el anterior.
    """
    ritmos = {
        w.code: float(w.piezas_hora_nominal)
        for w in db.scalars(
            select(Workstation).where(
                Workstation.tenant_id == tenant_id, Workstation.is_active.is_(True)
            )
        )
        if w.piezas_hora_nominal
    }
    ordenes = db.scalars(
        select(Order)
        .where(Order.tenant_id == tenant_id, Order.estado == "active")
        .options(selectinload(Order.lines))
        .order_by(Order.created_at.asc(), Order.numero.asc())
    ).all()
    abiertas = [
        (
            o.id,
            sorted(
                (ln for ln in o.lines if ln.estado != "completed"), key=lambda x: x.linea_numero
            ),
        )
        for o in ordenes
    ]

    def duracion(ln: OrderLine) -> float | None:
        ritmo = ritmos.get(ln.workstation_id)
        if ritmo is None:
            return None
        return max(float((ln.total_quantity or 0) - (ln.produced_quantity or 0)), 0) / ritmo

    libre: dict[str, float] = {}  # hora a la que cada puesto queda libre
    fin_en_marcha: dict[uuid.UUID, float] = {}
    for _, lineas in abiertas:
        for ln in lineas:
            d = duracion(ln)
            if ln.estado == "in_progress" and d is not None:
                libre[ln.workstation_id] = libre.get(ln.workstation_id, 0.0) + d
                fin_en_marcha[ln.id] = libre[ln.workstation_id]

    previstas: dict[uuid.UUID, float | None] = {}
    for orden_id, lineas in abiertas:
        fin = 0.0
        sin_ritmo = False
        for ln in lineas:
            d = duracion(ln)
            if d is None:
                sin_ritmo = True
            elif ln.id in fin_en_marcha:
                fin = max(fin, fin_en_marcha[ln.id])
            else:
                fin = max(libre.get(ln.workstation_id, 0.0) + d, fin)
                libre[ln.workstation_id] = fin
        previstas[orden_id] = None if sin_ritmo else fin
    return previstas
