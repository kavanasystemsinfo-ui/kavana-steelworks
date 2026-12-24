"""Ritmo nominal de un puesto en cada momento (T-216).

Lo fabricado se mide con el ritmo que el puesto tenía entonces: si hoy pasa de 50 a
200 piezas/hora, la eficiencia de ayer no cambia. Cada cambio deja apuntado en el
puesto el ritmo que sale y hasta cuándo valió.
"""

from datetime import UTC, datetime
from decimal import Decimal

from app.models import Workstation


def _utc(momento: datetime) -> datetime:
    return momento.replace(tzinfo=UTC) if momento.tzinfo is None else momento.astimezone(UTC)


def cambiar_ritmo(ws: Workstation, nuevo: Decimal, momento: datetime | None = None) -> None:
    """Pone el ritmo nuevo y apunta el que tenía. Sin ritmo previo no hay nada que apuntar."""
    actual = ws.piezas_hora_nominal
    if actual is not None and Decimal(actual) != nuevo:
        apuntar_ritmo_anterior(ws, Decimal(actual), momento or datetime.now(UTC))
    ws.piezas_hora_nominal = nuevo


def apuntar_ritmo_anterior(ws: Workstation, ritmo: Decimal, hasta: datetime) -> None:
    # Lista nueva: SQLAlchemy no ve los cambios dentro de un JSON
    ws.ritmos_anteriores = [
        *(ws.ritmos_anteriores or []),
        {"ritmo": float(ritmo), "hasta": _utc(hasta).isoformat()},
    ]


def tramos_de_ritmo(ws: Workstation) -> list[tuple[datetime, float]]:
    """(hasta, ritmo) de los ritmos que ya no valen, del más antiguo al más reciente."""
    return sorted(
        (datetime.fromisoformat(t["hasta"]), float(t["ritmo"]))
        for t in ws.ritmos_anteriores or []
    )


def ritmo_en(
    ws: Workstation, momento: datetime, tramos: list[tuple[datetime, float]] | None = None
) -> float | None:
    """Piezas/hora nominales del puesto en `momento`."""
    momento = _utc(momento)
    for hasta, ritmo in tramos_de_ritmo(ws) if tramos is None else tramos:
        if momento < hasta:
            return ritmo
    return float(ws.piezas_hora_nominal) if ws.piezas_hora_nominal else None
