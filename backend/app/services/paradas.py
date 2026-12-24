"""Paradas de máquina con un toque (fase 3 del rediseño del panel de operario).

El operario toca el motivo (avería, ajustes, cambio de modelo, limpieza,
mantenimiento u otros), el tiempo cuenta solo y al volver a producir la
parada se cierra. Un operario tiene como mucho una parada abierta.

`paradas_en` junta en un solo formato las paradas y las incidencias de una
ventana (recortadas a ella), para que el panel de mando (Turno y Planta) y el
informe de turno las sumen igual.
"""

import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Incidencia, Parada, User
from app.models.parada import MOTIVOS_PARADA

ESTADOS_INCIDENCIA_ABIERTA = ("abierta", "en_revision")
TIPOS_INCIDENCIA = {
    "maquina": "avería",
    "material": "falta de material",
    "seguridad": "seguridad",
    "otro": "incidencia",
}


def _utc(ts: datetime) -> datetime:
    return ts if ts.tzinfo is not None else ts.replace(tzinfo=UTC)


def parada_dict(p: Parada) -> dict:
    return {
        "id": str(p.id),
        "puesto": p.puesto,
        "motivo": p.motivo,
        "motivo_texto": MOTIVOS_PARADA[p.motivo],
        "nota": p.nota,
        "inicio": _utc(p.inicio).isoformat(),
        "fin": _utc(p.fin).isoformat() if p.fin else None,
    }


def parada_abierta(db: Session, user_id) -> Parada | None:
    return db.scalar(
        select(Parada).where(Parada.operario_id == user_id, Parada.fin.is_(None))
    )


def iniciar_parada(
    db: Session, tenant_id, user_id, *, puesto: str, motivo: str, order_id=None, line_id=None
) -> Parada:
    if motivo not in MOTIVOS_PARADA:
        raise ValueError(f"Motivo de parada no válido: {motivo}")
    if parada_abierta(db, user_id) is not None:
        raise ValueError("Ya tienes una parada en curso: vuelve a producir antes de abrir otra")
    if order_id is not None or line_id is not None:
        from app.models import Order, OrderLine

        orden = db.get(Order, order_id) if order_id is not None else None
        if order_id is not None and (orden is None or orden.tenant_id != tenant_id):
            raise ValueError("Orden no encontrada")
        if line_id is not None:
            linea = db.get(OrderLine, line_id)
            if linea is None or (orden is not None and linea.order_id != orden.id):
                raise ValueError("Línea no encontrada")
            if orden is None:
                duena = db.get(Order, linea.order_id)
                if duena is None or duena.tenant_id != tenant_id:
                    raise ValueError("Línea no encontrada")
    p = Parada(
        tenant_id=tenant_id,
        puesto=puesto,
        operario_id=user_id,
        order_id=order_id,
        line_id=line_id,
        motivo=motivo,
        inicio=datetime.now(UTC),
    )
    db.add(p)
    db.commit()
    db.refresh(p)
    return p


def _propia(db: Session, user_id, parada_id: uuid.UUID) -> Parada:
    p = db.get(Parada, parada_id)
    if p is None or p.operario_id != user_id:
        raise LookupError("Parada no encontrada")
    return p


def terminar_parada(db: Session, user_id, parada_id: uuid.UUID, nota: str | None = None) -> Parada:
    p = _propia(db, user_id, parada_id)
    if p.fin is None:
        p.fin = datetime.now(UTC)
    if nota:
        p.nota = nota
    db.commit()
    db.refresh(p)
    return p


def cambiar_parada(
    db: Session,
    user_id,
    parada_id: uuid.UUID,
    *,
    motivo: str | None = None,
    nota: str | None = None,
) -> Parada:
    p = _propia(db, user_id, parada_id)
    if motivo is not None:
        if motivo not in MOTIVOS_PARADA:
            raise ValueError(f"Motivo de parada no válido: {motivo}")
        p.motivo = motivo
    if nota is not None:
        p.nota = nota
    db.commit()
    db.refresh(p)
    return p


def cerrar_paradas_de(db: Session, user_id) -> None:
    """Al cerrar la jornada o la sesión, una parada abierta termina ahí."""
    p = parada_abierta(db, user_id)
    if p is not None:
        p.fin = datetime.now(UTC)
        db.commit()


def paradas_abiertas_por_puesto(db: Session, tenant_id) -> dict[str, Parada]:
    return {
        p.puesto: p
        for p in db.scalars(
            select(Parada)
            .where(Parada.tenant_id == tenant_id, Parada.fin.is_(None))
            .order_by(Parada.inicio.asc())
        )
    }


def paradas_en(db: Session, tenant_id, desde: datetime, hasta: datetime) -> list[dict]:
    """Paradas e incidencias de la ventana, recortadas a ella.

    Incidencia abierta: desde su creación (o el inicio de la ventana) hasta
    `hasta`; cerrada: su tiempo de parada declarado si se creó en la ventana.
    Parada: su tramo [inicio, fin o `hasta`] recortado a la ventana.
    """
    resultado = []
    for inc in db.scalars(
        select(Incidencia).where(Incidencia.tenant_id == tenant_id, Incidencia.created_at < hasta)
    ):
        creada = _utc(inc.created_at)
        abierta = inc.estado in ESTADOS_INCIDENCIA_ABIERTA
        if abierta:
            minutos = (hasta - max(creada, desde)).total_seconds() / 60
        elif creada >= desde:
            minutos = float(inc.tiempo_parada_min or 0)
        else:
            continue
        if minutos > 0:
            resultado.append(
                {
                    "puesto": inc.puesto,
                    "tipo": inc.tipo,
                    "motivo": TIPOS_INCIDENCIA.get(inc.tipo, "incidencia"),
                    "descripcion": inc.descripcion,
                    "minutos": minutos,
                    "desde": max(creada, desde),
                    "abierta": abierta,
                }
            )
    for p in db.scalars(
        select(Parada).where(Parada.tenant_id == tenant_id, Parada.inicio < hasta)
    ):
        fin = _utc(p.fin) if p.fin else hasta
        minutos = (min(fin, hasta) - max(_utc(p.inicio), desde)).total_seconds() / 60
        if minutos > 0:
            resultado.append(
                {
                    "puesto": p.puesto,
                    "tipo": f"parada_{p.motivo}",
                    "motivo": MOTIVOS_PARADA[p.motivo],
                    "descripcion": p.nota or "",
                    "minutos": minutos,
                    "desde": max(_utc(p.inicio), desde),
                    "abierta": p.fin is None,
                }
            )
    return resultado


def listado_paradas(
    db: Session, tenant_id, desde: datetime, hasta: datetime, limite: int = 200
) -> list[dict]:
    """Cada parada de la ventana con su hora de inicio, de fin y su duración real.

    A diferencia de `paradas_en` (que recorta a la ventana para sumar), aquí
    cada parada sale entera: es lo que lee el supervisor. Una parada o
    incidencia abierta no tiene fin y dura hasta `hasta`. La incidencia empieza
    al crearse y dura el tiempo que declaró quien la cerró. La más reciente
    primero, cada una con el nombre de quien la registró.
    """
    nombres = dict(
        db.execute(select(User.id, User.name).where(User.tenant_id == tenant_id)).all()
    )
    resultado = []
    for inc in db.scalars(
        select(Incidencia).where(Incidencia.tenant_id == tenant_id, Incidencia.created_at < hasta)
    ):
        inicio = _utc(inc.created_at)
        abierta = inc.estado in ESTADOS_INCIDENCIA_ABIERTA
        if abierta:
            minutos = (hasta - inicio).total_seconds() / 60
            fin = None
        elif inicio >= desde:
            minutos = float(inc.tiempo_parada_min or 0)
            fin = inicio + timedelta(minutes=minutos)
        else:
            continue
        if minutos > 0:
            resultado.append(
                {
                    "origen": "incidencia",
                    "puesto": inc.puesto,
                    "motivo": TIPOS_INCIDENCIA.get(inc.tipo, "incidencia"),
                    "descripcion": inc.descripcion,
                    "operario": nombres.get(inc.operario_id),
                    "inicio": inicio,
                    "fin": fin,
                    "minutos": minutos,
                    "abierta": abierta,
                }
            )
    for p in db.scalars(
        select(Parada).where(Parada.tenant_id == tenant_id, Parada.inicio < hasta)
    ):
        inicio = _utc(p.inicio)
        fin = _utc(p.fin) if p.fin else None
        if fin is not None and fin <= desde:
            continue
        minutos = ((fin or hasta) - inicio).total_seconds() / 60
        if minutos > 0:
            resultado.append(
                {
                    "origen": "parada",
                    "puesto": p.puesto,
                    "motivo": MOTIVOS_PARADA[p.motivo],
                    "descripcion": p.nota or "",
                    "operario": nombres.get(p.operario_id),
                    "inicio": inicio,
                    "fin": fin,
                    "minutos": minutos,
                    "abierta": fin is None,
                }
            )
    resultado.sort(key=lambda x: x["inicio"], reverse=True)
    return resultado[:limite]
