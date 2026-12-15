"""Solo los puestos que transforman bobina la vinculan (T-187, Jorge 14-12).

Corte y perfilado consumen bobina; punzonar, plegar, soldar, armar y esmerilar
trabajan las piezas del paso anterior. Antes todos los puestos exigían bobina y
la soldadura salía con chatarra de fleje.
"""

import random
from decimal import Decimal

import pytest
from sqlalchemy import select

from app.models import Order, OrderLine, StockItem, Workstation
from app.services.ficha_operario import ficha_orden
from app.services.production import record_production
from tests.helpers import (
    link_coil,
    make_material,
    make_order,
    make_order_line,
    make_stock_item,
    make_user,
)


def _puesto(db, tenant, code, consume):
    w = Workstation(tenant_id=tenant.id, code=code, name=code, consume_bobina=consume)
    db.add(w)
    db.commit()
    return w


@pytest.fixture
def cadena(db_session, tenant):
    """Orden de dos pasos: perfiladora (bobina) y soldadura (piezas del anterior)."""
    _puesto(db_session, tenant, "PERF", True)
    _puesto(db_session, tenant, "SOLD", False)
    material = make_material(db_session, tenant, code="FLEJE", cost=1.0)
    orden = make_order(db_session, tenant, numero="OP-CADENA")
    perf = make_order_line(
        db_session, orden, workstation="PERF", total_quantity=100, material=material
    )
    sold = make_order_line(
        db_session, orden, workstation="SOLD", total_quantity=100, linea_numero=2,
        material=material,
    )
    perf.meters_per_piece = Decimal("1")
    sold.meters_per_piece = Decimal("1")
    bobina = make_stock_item(db_session, tenant, material)
    link_coil(db_session, tenant, bobina, orden, perf)
    perf.active_coil_id = bobina.id
    db_session.commit()
    op = make_user(db_session, tenant, email="op-cadena@test.local", role="operator")
    return orden, perf, sold, bobina, op


def test_soldadura_produce_sin_bobina_las_piezas_del_paso_anterior(db_session, tenant, cadena):
    orden, perf, sold, bobina, op = cadena
    record_production(
        db_session, tenant.id, op.id, order_id=orden.id, line_id=perf.id,
        incremental_quantity=10, hours_worked=1,
    )
    disponible = db_session.get(StockItem, bobina.id).cantidad_disponible

    r = record_production(
        db_session, tenant.id, op.id, order_id=orden.id, line_id=sold.id,
        incremental_quantity=10, hours_worked=1,
    )

    db_session.refresh(sold)
    assert sold.produced_quantity == 10
    assert sold.active_coil_id is None
    assert (sold.real_material_qty or 0) == 0  # no gasta material: solo mano de obra
    assert Decimal(str(r.get("consumed_amount") or 0)) == 0
    assert db_session.get(StockItem, bobina.id).cantidad_disponible == disponible


def test_soldadura_sigue_limitada_por_lo_que_entrega_el_paso_anterior(
    db_session, tenant, cadena
):
    orden, perf, sold, _bobina, op = cadena
    with pytest.raises(ValueError, match="WIP insuficiente"):
        record_production(
            db_session, tenant.id, op.id, order_id=orden.id, line_id=sold.id,
            incremental_quantity=5, hours_worked=1,
        )


def test_un_puesto_de_bobina_sin_bobina_sigue_bloqueado(db_session, tenant, cadena):
    orden, perf, _sold, _bobina, op = cadena
    perf.active_coil_id = None
    db_session.commit()
    with pytest.raises(ValueError, match="No hay bobina vinculada"):
        record_production(
            db_session, tenant.id, op.id, order_id=orden.id, line_id=perf.id,
            incremental_quantity=5, hours_worked=1,
        )


def test_la_ficha_dice_al_panel_si_el_puesto_lleva_bobina(db_session, tenant, cadena):
    orden, perf, sold, _bobina, op = cadena
    assert ficha_orden(db_session, tenant.id, op.id, orden.id, perf.id)["usa_bobina"] is True
    assert ficha_orden(db_session, tenant.id, op.id, orden.id, sold.id)["usa_bobina"] is False


# --- Demo: marca de puestos y simulador ---------------------------------------------


def _demo(db):
    from app.models import Tenant
    from app.services.seed_demo import seed_demo
    from app.services.seed_estanterias import seed_estanterias

    seed_demo(db)
    seed_estanterias(db)
    seed_estanterias(db)  # segunda pasada: reparaciones (planta realista)
    return db.scalar(select(Tenant).where(Tenant.slug == "demo"))


def test_la_demo_marca_los_puestos_de_paso_y_les_suelta_la_bobina(db_session):
    from app.services.seed_planta import PUESTOS_SIN_BOBINA

    tenant = _demo(db_session)
    puestos = {
        w.code: w.consume_bobina
        for w in db_session.scalars(select(Workstation).where(Workstation.tenant_id == tenant.id))
    }
    for code in PUESTOS_SIN_BOBINA:
        assert puestos[code] is False, code
    for code in ("PERF-PUN", "PERF-LAR", "PERF-TRA", "PRE-1", "PLE-1"):
        assert puestos[code] is True, code
    montadas = db_session.scalars(
        select(OrderLine)
        .join(Order, Order.id == OrderLine.order_id)
        .where(
            Order.tenant_id == tenant.id,
            Order.estado == "active",
            OrderLine.workstation_id.in_(PUESTOS_SIN_BOBINA),
            OrderLine.active_coil_id.is_not(None),
        )
    ).all()
    assert montadas == []


def test_la_marca_no_pisa_lo_que_cambie_el_supervisor(db_session):
    from app.services.seed_planta import asegurar_puestos_sin_bobina

    tenant = _demo(db_session)
    rb = db_session.scalar(
        select(Workstation).where(Workstation.tenant_id == tenant.id, Workstation.code == "ROB-1")
    )
    rb.consume_bobina = True  # el supervisor decide que su robot sí lleva bobina
    db_session.commit()

    asegurar_puestos_sin_bobina(db_session, tenant.id)

    db_session.refresh(rb)
    assert rb.consume_bobina is True


def test_el_simulador_no_vincula_bobina_en_puestos_de_paso(db_session):
    from app.services.seed_planta import PUESTOS_SIN_BOBINA
    from app.services.simulador import simular_tick

    tenant = _demo(db_session)
    rng = random.Random(11)
    for _ in range(6):
        simular_tick(db_session, rng)

    lineas = db_session.scalars(
        select(OrderLine)
        .join(Order, Order.id == OrderLine.order_id)
        .where(Order.tenant_id == tenant.id, Order.estado == "active")
    ).all()
    de_paso = [ln for ln in lineas if ln.workstation_id in PUESTOS_SIN_BOBINA]
    assert any(ln.produced_quantity for ln in de_paso)
    assert all(ln.active_coil_id is None for ln in de_paso)


def test_las_ordenes_nuevas_llevan_cientos_de_piezas_salvo_los_repasos(db_session, monkeypatch):
    from app.services import simulador
    from app.services.seed_planta import PIEZAS_POR_PUESTO
    from app.services.simulador import _reponer_ordenes

    tenant = _demo(db_session)
    # Se comprueba cómo es un repaso, no la suerte de que toque
    monkeypatch.setattr(simulador, "PROB_REPASO", 0.5)
    # Sin órdenes activas: el simulador repone hasta el mínimo
    for o in db_session.scalars(select(Order).where(Order.tenant_id == tenant.id)):
        if o.estado == "active":
            o.estado = "cancelled"
    db_session.commit()

    rng = random.Random(3)
    acciones = []
    for _ in range(20):  # varias tandas para que salga algún repaso
        acciones += _reponer_ordenes(db_session, tenant.id, rng)
        for o in db_session.scalars(
            select(Order).where(Order.tenant_id == tenant.id, Order.estado == "active")
        ):
            o.estado = "cancelled"
        db_session.commit()

    nuevas = db_session.scalars(
        select(Order).where(
            Order.tenant_id == tenant.id, Order.notas.startswith("Orden generada por el simulador")
        )
    ).all()
    assert len(nuevas) >= 20, acciones
    repasos = [o for o in nuevas if simulador.MARCA_REPASO in o.notas]
    normales = [o for o in nuevas if simulador.MARCA_REPASO not in o.notas]
    assert repasos, "con tantas órdenes debería salir algún repaso"
    for o in normales:
        lineas = sorted(o.lines, key=lambda x: x.linea_numero)
        primero = lineas[0].workstation_id
        assert {ln.total_quantity for ln in lineas} == {lineas[0].total_quantity}
        minimo, maximo = PIEZAS_POR_PUESTO.get(primero, simulador.PIEZAS_ORDEN)
        assert minimo <= lineas[0].total_quantity <= maximo
        # Solo el paso que transforma bobina lleva objetivo de material
        con_objetivo = [ln.linea_numero for ln in lineas if ln.target_material_qty]
        assert con_objetivo == ([] if primero == "MON-1" else [1])
    assert any(len(o.lines) > 1 for o in normales)  # puntales y largueros
    for o in repasos:
        assert [ln.workstation_id for ln in o.lines] == ["ROB-1"]
        assert 20 <= o.lines[0].total_quantity <= 60
