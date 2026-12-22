"""Buscador de órdenes del supervisor (T-211): encuentra cualquiera, no solo las últimas."""

import unicodedata

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.models import (
    MaterialConsumo,
    Order,
    OrderLine,
    ProductionLog,
    StockItem,
    User,
    Workstation,
)

_CON_TILDE = "áéíóúüñàèìòùç"
_SIN_TILDE = "aeiouunaeiouc"


def _plano(texto: str) -> str:
    """Sin tildes ni mayúsculas: "logistica" encuentra "Logística"."""
    nfd = unicodedata.normalize("NFD", texto.strip().lower())
    return "".join(c for c in nfd if not unicodedata.combining(c))


def _columna_plana(columna):
    # replace() encadenado en vez de unaccent/translate: vale en Postgres y en SQLite.
    # lower() de SQLite no baja las mayúsculas con tilde, por eso se quitan también.
    expr = func.lower(columna)
    for con, sin in zip(_CON_TILDE, _SIN_TILDE, strict=True):
        expr = func.replace(func.replace(expr, con, sin), con.upper(), sin)
    return expr


def condicion_busqueda(db: Session, tenant_id, texto: str):
    """Condición SQL: número, cliente, puesto, bobina, lote u operario contienen el texto."""
    plano = _plano(texto)

    def contiene(columna):
        return _columna_plana(columna).contains(plano, autoescape=True)

    puestos = select(Workstation.code).where(
        Workstation.tenant_id == tenant_id, contiene(Workstation.name)
    )
    por_linea = select(OrderLine.order_id).where(
        or_(
            contiene(OrderLine.workstation_id),
            contiene(OrderLine.active_coil_code),
            OrderLine.workstation_id.in_(puestos),
        )
    )
    condiciones = [contiene(Order.numero), contiene(Order.cliente), Order.id.in_(por_linea)]

    # Bobinas y personas primero: si no hay ninguna, no se recorren consumos ni registros
    bobinas = db.scalars(
        select(StockItem.id).where(
            StockItem.tenant_id == tenant_id,
            or_(contiene(StockItem.coil_id), contiene(StockItem.lote)),
        )
    ).all()
    if bobinas:
        condiciones.append(
            Order.id.in_(
                select(MaterialConsumo.order_id).where(
                    MaterialConsumo.tenant_id == tenant_id,
                    MaterialConsumo.stock_item_id.in_(bobinas),
                )
            )
        )
    personas = db.scalars(
        select(User.id).where(User.tenant_id == tenant_id, contiene(User.name))
    ).all()
    if personas:
        condiciones.append(
            Order.id.in_(
                select(ProductionLog.order_id).where(
                    ProductionLog.tenant_id == tenant_id,
                    ProductionLog.operator_id.in_(personas),
                )
            )
        )
    return or_(*condiciones)
