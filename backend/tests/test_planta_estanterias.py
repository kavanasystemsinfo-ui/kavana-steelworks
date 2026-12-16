"""T-192: la demo es la fábrica de estanterías de la hoja validada (15-12)."""

import random
from datetime import UTC, datetime, timedelta
from decimal import Decimal

from sqlalchemy import select

from app.models import (
    Material,
    Order,
    OrderLine,
    Parada,
    Product,
    ProductionLog,
    StockItem,
    Workstation,
)
from app.models.quality import ManufacturingModel, QualityRecord
from app.services import autocontrol_demo as ac
from app.services import simulador
from app.services.autocontrol_demo import COTAS_DEMO, checks_del_puesto
from app.services.production import DENSIDAD_CALIBRADA_KAVANA_KG_DM3, _calcular_kg_por_pieza
from app.services.seed_catalogo_planta import MATERIALES_PLANTA, PIEZAS_PLANTA
from app.services.seed_demo import buscar_tenant_demo, seed_demo
from app.services.seed_estanterias import MATERIALES, PRODUCTOS, seed_estanterias
from app.services.seed_planta import PUESTOS_PLANTA

# Martes 15-12-2026, turno A (06:00 en planta = 05:00 UTC)
INICIO_A = datetime(2026, 12, 15, 5, 0, tzinfo=UTC)


def _demo(db):
    seed_demo(db)
    seed_estanterias(db)
    seed_estanterias(db)  # segunda pasada: se carga la planta
    return buscar_tenant_demo(db)


def _por_codigo(db, tabla, tenant):
    return {x.code: x for x in db.scalars(select(tabla).where(tabla.tenant_id == tenant.id))}


def test_el_catalogo_nuevo_se_carga_y_el_anterior_queda_desactivado(db_session):
    tenant = _demo(db_session)
    materiales = _por_codigo(db_session, Material, tenant)
    productos = _por_codigo(db_session, Product, tenant)
    piezas = _por_codigo(db_session, ManufacturingModel, tenant)

    assert all(materiales[m[0]].is_active for m in MATERIALES_PLANTA)
    assert all(piezas[p[0]].is_active for p in PIEZAS_PLANTA)
    assert productos["MOD-PALET"].is_active and productos["MOD-LIGERO"].is_active
    # Nada se borra: lo anterior sigue ahí, desactivado
    assert all(materiales[m[0]].is_active is False for m in MATERIALES)
    assert all(productos[p[0]].is_active is False for p in PRODUCTOS)
    assert piezas["VIGA-SIGMA"].is_active is False


def test_larguero_y_puntal_pesan_lo_que_dice_la_hoja(db_session):
    tenant = _demo(db_session)
    materiales = _por_codigo(db_session, Material, tenant)

    def kilos(code, largo):
        mat = materiales[code]
        return _calcular_kg_por_pieza(
            ancho_mm=mat.dimension_ancho_mm, espesor_mm=mat.dimension_espesor_mm,
            largo_m=Decimal(largo),
            densidad_kgm3=(mat.density_calibrada or DENSIDAD_CALIBRADA_KAVANA_KG_DM3) * 1000,
        )

    assert Decimal("11") < kilos("FL-LAR-15", "2.7") < Decimal("12")
    assert Decimal("13.5") < kilos("FL-PUN-20", "3.0") < Decimal("14.5")


def test_cada_flejado_tiene_bobinas_y_la_tercera_pasada_no_duplica(db_session):
    tenant = _demo(db_session)

    def recuento():
        return (
            db_session.query(StockItem).count(),
            db_session.query(Product).count(),
            db_session.query(ManufacturingModel).count(),
            db_session.query(Workstation).count(),
        )

    for code, *_ in MATERIALES_PLANTA:
        mat = _por_codigo(db_session, Material, tenant)[code]
        assert mat.stock_current > 0, code
    antes = recuento()
    seed_estanterias(db_session)
    assert recuento() == antes


def test_un_material_reactivado_a_mano_no_se_vuelve_a_apagar(db_session):
    tenant = _demo(db_session)
    viejo = _por_codigo(db_session, Material, tenant)[MATERIALES[0][0]]
    viejo.is_active = True
    db_session.commit()

    seed_estanterias(db_session)

    db_session.refresh(viejo)
    assert viejo.is_active is True


def test_cada_cota_la_mide_el_puesto_que_crea_la_medida(db_session):
    tenant = _demo(db_session)
    larguero = _por_codigo(db_session, ManufacturingModel, tenant)["LAR-120"]
    pasos = ["PERF-LAR", "ROB-1", "PIN-1"]

    def nombres(puesto):
        return {c.name for c in checks_del_puesto(larguero, puesto, pasos)}

    assert "A · alto del cajón" in nombres("PERF-LAR")
    assert "Cordón de soldadura" in nombres("ROB-1")
    assert nombres("PIN-1") == {"Espesor de pintura"}
    for code, *_ in PIEZAS_PLANTA:
        assert COTAS_DEMO[code], code


def test_el_bastidor_tiene_ordenes_en_montaje_y_nada_usa_vigas(db_session):
    tenant = _demo(db_session)
    rng = random.Random(4)
    for n in range(8):
        simulador.simular_tick(
            db_session, rng, minutos_tick=15, ahora=INICIO_A + timedelta(minutes=15 * n + 15)
        )
    activas = db_session.scalars(
        select(OrderLine)
        .join(Order, Order.id == OrderLine.order_id)
        .where(Order.tenant_id == tenant.id, Order.estado == "active")
    ).all()
    puestos = {ln.workstation_id for ln in activas}
    assert {"MON-1", "PERF-PUN", "PERF-LAR", "PERF-TRA", "PRE-1", "PLE-1"} <= puestos
    activos = {
        w.code
        for w in db_session.scalars(select(Workstation).where(Workstation.is_active.is_(True)))
    }
    assert puestos <= activos


def test_los_cambios_de_color_son_de_20_a_30_minutos_cada_dos_horas():
    cambios = simulador.cambios_de_color(INICIO_A)
    assert cambios == simulador.cambios_de_color(INICIO_A)  # estables dentro del turno
    for n, (inicio, fin, nota) in enumerate(cambios, start=1):
        assert abs((inicio - INICIO_A).total_seconds() / 60 - 120 * n) <= 10
        assert 20 <= (fin - inicio).total_seconds() / 60 <= 30
        assert nota.startswith("Cambio de color")
    assert cambios[-1][1] < INICIO_A + timedelta(hours=8)


def test_pintura_para_en_el_cambio_de_color_y_queda_registrado(db_session):
    tenant = _demo(db_session)
    # Trabajo para pintura: una línea en curso en PIN-1
    linea = db_session.scalar(
        select(OrderLine)
        .join(Order, Order.id == OrderLine.order_id)
        .where(
            Order.tenant_id == tenant.id, Order.estado == "completed",
            OrderLine.workstation_id == "PIN-1",
        )
    )
    linea.estado, linea.produced_quantity = "in_progress", 0
    linea.order.estado = "active"
    for otra in linea.order.lines:
        if otra is not linea:
            otra.produced_quantity = otra.total_quantity
    db_session.commit()
    inicio, fin, nota = simulador.cambios_de_color(INICIO_A)[0]

    # Un tramo entero dentro del cambio: parada abierta y sin producir
    simulador.simular_tick(
        db_session, random.Random(1), minutos_tick=5, ahora=inicio + timedelta(minutes=10)
    )
    parada = db_session.scalar(select(Parada).where(Parada.puesto == "PIN-1"))
    assert parada is not None and parada.fin is None
    assert parada.motivo == "cambio_modelo" and parada.nota == nota
    producido = db_session.scalars(
        select(ProductionLog).where(ProductionLog.line_id == linea.id)
    ).all()
    assert producido == []

    # Pasado el cambio, la parada se cierra a su hora y no se repite
    simulador.simular_tick(
        db_session, random.Random(1), minutos_tick=5, ahora=fin + timedelta(minutes=6)
    )
    paradas = db_session.scalars(select(Parada).where(Parada.puesto == "PIN-1")).all()
    assert len(paradas) == 1
    assert paradas[0].fin.replace(tzinfo=None) == fin.astimezone(UTC).replace(tzinfo=None)


def test_el_puntal_de_80_tambien_sale_aunque_pintura_este_ocupada(db_session):
    """Su segundo paso es pintura, casi siempre con trabajo: antes ganaba siempre el
    puntal de 50 y el de 80, el producto principal, no se fabricaba nunca."""
    tenant = _demo(db_session)
    rng = random.Random(2)

    def activas():
        return db_session.scalars(
            select(Order).where(Order.tenant_id == tenant.id, Order.estado == "active")
        ).all()

    for o in activas():
        o.estado = "cancelled"
    db_session.commit()
    # En producción las órdenes terminadas se copian como plantillas: muchas de una
    # pieza no deben dejar a la otra sin turno
    plantilla_50 = db_session.scalar(
        select(OrderLine).join(Order).where(Order.numero == "OP-EST-2907")
    )
    for n in range(30):
        copia = Order(
            tenant_id=tenant.id, numero=f"COPIA-{n}", estado="completed", cliente="ACME",
            notas="Orden generada por el simulador (demo).",
        )
        db_session.add(copia)
        db_session.flush()
        db_session.add(OrderLine(
            order_id=copia.id, linea_numero=1, workstation_id=plantilla_50.workstation_id,
            modelo_id=plantilla_50.modelo_id, material_id=plantilla_50.material_id,
            total_quantity=200, produced_quantity=200, estado="completed",
        ))
    db_session.commit()
    simulador._plantillas_cache.clear()
    nuevas = []
    for _ in range(20):
        simulador._reponer_ordenes(db_session, tenant.id, rng)
        # Pintura sigue ocupada (órdenes de larguero); solo se libera la perfiladora
        for o in activas():
            if any(ln.workstation_id == "PERF-PUN" for ln in o.lines):
                nuevas.append(tuple(ln.workstation_id for ln in o.lines))
                o.estado = "cancelled"
        db_session.commit()

    assert nuevas.count(("PERF-PUN", "PIN-1")) >= 5, nuevas
    assert nuevas.count(("PERF-PUN",)) >= 5, nuevas


def test_un_control_bien_hecho_de_cualquier_pieza_nueva_sale_aprobado(db_session, monkeypatch):
    """El largo de la orden pisa el nominal de «largo total» y «longitud»: en el estante
    la orden lleva el desarrollo de chapa (1.080) y todos los controles salían rechazados."""
    monkeypatch.setattr(ac, "PROB_FUERA_DE_TOLERANCIA", 0.0)
    monkeypatch.setattr(ac, "PROB_NOK", 0.0)
    tenant = _demo(db_session)
    rng = random.Random(6)
    for n in range(32):  # un turno entero
        simulador.simular_tick(
            db_session, rng, minutos_tick=15, ahora=INICIO_A + timedelta(minutes=15 * n + 15)
        )
    registros = db_session.scalars(
        select(QualityRecord).where(
            QualityRecord.tenant_id == tenant.id,
            QualityRecord.created_at >= INICIO_A.replace(tzinfo=None),
            QualityRecord.workstation_id.in_([p[0] for p in PUESTOS_PLANTA]),
        )
    ).all()
    assert "PLE-1" in {r.workstation_id for r in registros}
    mal = {
        (r.workstation_id, m.check_name, str(m.nominal))
        for r in registros
        for m in r.measurements
        if not m.is_passed
    }
    assert not mal, mal


def test_la_cota_del_estante_que_ya_estaba_cargada_se_renombra(db_session):
    tenant = _demo(db_session)
    estante = _por_codigo(db_session, ManufacturingModel, tenant)["EST-1000"]
    cota = next(c for c in estante.quality_plan if c.name == "Frente")
    cota.name = "Longitud"  # como se cargó la primera vez
    db_session.commit()

    seed_estanterias(db_session)

    db_session.refresh(estante)
    nombres = [c.name for c in estante.quality_plan]
    assert "Frente" in nombres and "Longitud" not in nombres
