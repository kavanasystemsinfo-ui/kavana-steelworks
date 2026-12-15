"""T-188: el corte y las perfiladoras no se quedan parados esperando a que salga
una orden entera: en cuanto acaban la suya, el simulador les lanza la siguiente."""

import random

from sqlalchemy import select

from app.models import Order, OrderLine, Workstation
from app.services import simulador
from app.services.simulador import ORDENES_ACTIVAS_MAX, ORDENES_ACTIVAS_MIN, _reponer_ordenes
from tests.helpers import make_order, make_order_line

CABECERAS = ("CORTE", "PERFIL")
DE_PASO = ("PUNZ", "PLEG", "SOLD")


def _planta(db, tenant):
    for code in CABECERAS + DE_PASO:
        db.add(
            Workstation(
                tenant_id=tenant.id,
                code=code,
                name=f"Puesto {code}",
                consume_bobina=code in CABECERAS,
            )
        )
    db.commit()


def _orden(db, tenant, numero, estado, pasos):
    """pasos: [(puesto, estado_linea)]"""
    orden = make_order(db, tenant, numero=numero)
    orden.estado = estado
    orden.cliente = "ACME"
    orden.notas = "Orden de demostración"
    db.commit()
    for n, (puesto, estado_linea) in enumerate(pasos, start=1):
        ln = make_order_line(db, orden, workstation=puesto, linea_numero=n)
        ln.estado = estado_linea
    db.commit()
    return orden


def _plantillas(db, tenant):
    _orden(db, tenant, "PL-1", "completed", [("CORTE", "completed"), ("PUNZ", "completed")])
    _orden(db, tenant, "PL-2", "completed", [("PERFIL", "completed"), ("PLEG", "completed")])
    simulador._plantillas_cache.clear()


def _nuevas(db, tenant):
    return db.scalars(
        select(Order).where(Order.tenant_id == tenant.id, Order.notas.like("Orden generada%"))
    ).all()


def test_una_cabecera_parada_recibe_orden_aunque_haya_el_minimo_activo(db_session, tenant):
    _planta(db_session, tenant)
    _plantillas(db_session, tenant)
    # El mínimo de órdenes activas, todas ya pasadas por las cabeceras (como en producción)
    for i in range(ORDENES_ACTIVAS_MIN):
        _orden(
            db_session,
            tenant,
            f"AC-{i}",
            "active",
            [("PERFIL" if i % 2 else "CORTE", "completed"), ("PLEG", "pending")],
        )

    acciones = _reponer_ordenes(db_session, tenant.id, random.Random(3))

    nuevas = _nuevas(db_session, tenant)
    assert len(acciones) == len(nuevas) == 2
    primeros = set()
    for orden in nuevas:
        lineas = db_session.scalars(
            select(OrderLine)
            .where(OrderLine.order_id == orden.id)
            .order_by(OrderLine.linea_numero)
        ).all()
        primeros.add(lineas[0].workstation_id)
        assert "repaso" not in orden.notas
    assert primeros == set(CABECERAS)
    # Ya tienen trabajo: la siguiente vuelta no lanza nada
    assert _reponer_ordenes(db_session, tenant.id, random.Random(3)) == []


def test_no_se_acumulan_ordenes_por_encima_del_tope(db_session, tenant):
    _planta(db_session, tenant)
    _plantillas(db_session, tenant)
    for i in range(ORDENES_ACTIVAS_MAX):
        pasos = [("CORTE", "completed"), ("PLEG", "pending")]
        _orden(db_session, tenant, f"AC-{i}", "active", pasos)

    assert _reponer_ordenes(db_session, tenant.id, random.Random(3)) == []
    assert _nuevas(db_session, tenant) == []
