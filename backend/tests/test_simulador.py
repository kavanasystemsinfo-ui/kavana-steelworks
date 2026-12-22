"""Tests del simulador de planta de la demo (services/simulador.py)."""

import random
import re

from sqlalchemy import select

from app.models import ProductionLog, Tenant
from app.services.costes import costes_por_orden
from app.services.seed_demo import seed_demo
from app.services.seed_estanterias import seed_estanterias
from app.services.simulador import simular_tick


def _demo(db):
    seed_demo(db)
    seed_estanterias(db)
    return db.scalar(select(Tenant).where(Tenant.slug == "demo"))


def test_sin_tenant_demo_no_hace_nada(db_session, tenant):
    resultado = simular_tick(db_session, random.Random(1))
    assert resultado["tenant"] is None
    assert resultado["acciones"] == []


def test_tick_produce_con_los_servicios_reales(db_session):
    tenant = _demo(db_session)
    logs_antes = db_session.scalar(
        select(ProductionLog.id).where(ProductionLog.tenant_id == tenant.id).limit(1)
    )
    assert logs_antes is not None  # el histórico de la semilla

    resultado = simular_tick(db_session, random.Random(42))

    assert any(a.startswith("produce") for a in resultado["acciones"]), resultado
    nuevos = db_session.scalars(
        select(ProductionLog).where(
            ProductionLog.tenant_id == tenant.id, ProductionLog.action == "produce"
        )
    ).all()
    assert any(log.metadata_.get("observaciones") == "simulador demo" for log in nuevos)


def test_varios_ticks_mantienen_el_coste_coherente(db_session):
    tenant = _demo(db_session)
    rng = random.Random(7)
    for _ in range(5):
        simular_tick(db_session, rng)

    for fila in costes_por_orden(db_session, tenant.id):
        assert fila["real_total"] >= fila["real_material"]
        assert fila["piezas"] <= fila["objetivo"]


def test_horario_laboral_de_planta():
    """Calendario: dom 22:00 a vie 22:00 en hora de Madrid (detalle en test_calendario_backfill)."""
    from datetime import UTC, datetime

    from app.services.simulador import en_horario_laboral

    # Lunes 26-10-2026 12:00 UTC = 13:00 en Madrid (invierno)
    assert en_horario_laboral(datetime(2026, 10, 26, 12, 0, tzinfo=UTC))
    # Sábado 31-10-2026 a mediodía: planta parada
    assert not en_horario_laboral(datetime(2026, 10, 31, 11, 0, tzinfo=UTC))
    # Viernes 30-10-2026 20:59 UTC = 21:59 en Madrid: aún turno B
    assert en_horario_laboral(datetime(2026, 10, 30, 20, 59, tzinfo=UTC))
    # Viernes 21:00 UTC = 22:00 en Madrid: parada
    assert not en_horario_laboral(datetime(2026, 10, 30, 21, 0, tzinfo=UTC))


def test_la_demo_no_se_agota_en_muchos_ticks(db_session):
    """150 ticks (~12 h a 5 min): sin errores, con órdenes y bobinas repuestas
    y sin ninguna bobina activa en dos líneas a la vez."""
    from collections import Counter

    from app.models import Order, OrderLine, StockItem

    tenant = _demo(db_session)
    rng = random.Random(11)
    acciones = []
    for _ in range(150):
        acciones += simular_tick(db_session, rng)["acciones"]

    # Una orden puede terminar en el último tick: la repone el tick siguiente
    from app.services.simulador import _reponer_ordenes

    _reponer_ordenes(db_session, tenant.id, rng)
    activas = db_session.scalars(
        select(Order).where(Order.tenant_id == tenant.id, Order.estado == "active")
    ).all()
    assert len(activas) >= 2
    assert any(a.startswith("lanza ") for a in acciones), "no repuso órdenes"
    assert any(a.startswith("recibe ") for a in acciones), "no repuso bobinas"
    assert any(a.startswith(("fin de bobina", "desvincula")) for a in acciones)

    activas_por_bobina = Counter(
        db_session.scalars(
            select(OrderLine.active_coil_id).where(OrderLine.active_coil_id.is_not(None))
        ).all()
    )
    assert all(n == 1 for n in activas_por_bobina.values())

    recibidas = db_session.scalars(
        select(StockItem).where(StockItem.lote.like("LT-%"))
    ).all()
    assert recibidas and all(b.tenant_id == tenant.id for b in recibidas)
    # Códigos de fábrica: material, día y número; ni rastro del simulador, y sin repetir
    codigos = [b.coil_id for b in recibidas]
    assert all(re.fullmatch(r".+-\d{6}-\d{2,}", c) for c in codigos), codigos
    assert not any("SIM" in c for c in codigos)
    assert len(set(codigos)) == len(codigos)

    for fila in costes_por_orden(db_session, tenant.id):
        assert fila["real_total"] >= fila["real_material"]
        assert fila["piezas"] <= fila["objetivo"]


def test_el_backend_arranca_y_para_el_bucle_del_simulador(monkeypatch):
    """Con STEELWORKS_SIMULADOR_MINUTOS > 0 la app arranca el bucle y lo
    cancela al apagarse, sin romper el arranque."""
    from fastapi.testclient import TestClient

    import app.main as main
    import app.services.simulador as sim

    # Solo se prueba que el bucle arranca y se para: sin trabajo real contra la BD
    monkeypatch.setattr(sim, "reparar_demo_en_sesion", lambda: {})
    monkeypatch.setattr(sim, "_relleno_en_sesion", lambda: {})
    monkeypatch.setattr(main.settings, "simulador_minutos", 5)
    with TestClient(main.app) as client:
        assert client.get("/health").status_code == 200


def _siguiente_turno():
    """Primer tick del turno siguiente (06:00 o 14:00 en planta)."""
    from datetime import UTC, datetime, timedelta

    from app.services.shifts import TZ_PLANTA

    local = datetime.now(UTC).astimezone(TZ_PLANTA)
    if local.hour < 6:
        return local.replace(hour=6, minute=1)
    if local.hour < 14:
        return local.replace(hour=14, minute=1)
    return (local + timedelta(days=1)).replace(hour=6, minute=1)


def _balance(db, tenant, desde):
    logs = db.scalars(
        select(ProductionLog).where(
            ProductionLog.tenant_id == tenant.id, ProductionLog.timestamp >= desde
        )
    ).all()
    material = sum(
        float(log.metadata_.get("consumedAmount") or 0)
        for log in logs
        if log.action == "produce" and log.metadata_.get("consumedMaterial") == "kg"
    )
    chatarra = sum(float(log.quantity or 0) for log in logs if log.action == "scrap")
    return material, chatarra


def test_la_chatarra_del_simulador_es_realista(db_session):
    """Balance de masa: el simulador desperdicia un 2-6 % por bobina, que solo
    aparece al medir. Sin restos de cientos de kilos tirados al cambiar de
    bobina (antes, 5,8 %) ni una planta perfecta (0,2 %)."""
    from datetime import UTC, datetime

    tenant = _demo(db_session)
    inicio = datetime.now(UTC)
    rng = random.Random(11)
    for _ in range(150):
        simular_tick(db_session, rng)
    simular_tick(db_session, rng, ahora=_siguiente_turno())  # cierre de turno: se mide

    material, chatarra = _balance(db_session, tenant, inicio)
    assert material > 0
    # Con incidencias y piezas ajustadas a lo que da la bobina hay menos cambios de bobina
    # y la medición los recoge menos veces: sigue lejos de una planta perfecta (0,2 %)
    assert 0.005 < chatarra / (material + chatarra) < 0.07


def test_el_cambio_de_turno_mide_la_bobina_y_la_deja_montada(db_session):
    from app.models import OrderLine, StockItem

    _demo(db_session)
    rng = random.Random(5)
    for _ in range(3):
        simular_tick(db_session, rng)

    acciones = simular_tick(db_session, rng, ahora=_siguiente_turno())["acciones"]

    medidas = [a.split()[4] for a in acciones if a.startswith("cierre de turno")]
    assert medidas, acciones
    sigue = {
        si.coil_id
        for si in db_session.scalars(
            select(StockItem).where(
                StockItem.id.in_(
                    select(OrderLine.active_coil_id).where(OrderLine.active_coil_id.is_not(None))
                )
            )
        )
    }
    for codigo in medidas:  # el relevo encuentra la bobina cargada (salvo que se acabe)
        acabada = any(
            codigo in a and a.startswith(("fin de bobina", "desvincula")) for a in acciones
        )
        assert codigo in sigue or acabada, (codigo, acciones)


def _orden_manual(db, tenant, notas="ES LO QUE HAY"):
    """Orden como la crea un supervisor desde el formulario (no es del simulador)."""
    from app.models import Order, OrderLine, Workstation

    puesto = db.scalars(
        select(Workstation)
        .where(Workstation.tenant_id == tenant.id, Workstation.is_active.is_(True))
        .order_by(Workstation.code)
    ).first()
    assert puesto is not None
    orden = Order(
        tenant_id=tenant.id, numero="OP-MANUAL-1", estado="active", cliente="PRUEBA", notas=notas
    )
    db.add(orden)
    db.flush()
    db.add(
        OrderLine(
            order_id=orden.id,
            linea_numero=1,
            workstation_id=puesto.code,
            estado="pending",
            total_quantity=10,
        )
    )
    db.commit()
    db.refresh(orden)
    return orden


def test_el_simulador_no_toca_las_ordenes_creadas_a_mano(db_session):
    """T-095: una orden de un visitante en la demo debe seguir activa y pendiente
    para que el operario la vea; antes el simulador la arrancaba y la cerraba."""
    tenant = _demo(db_session)
    orden = _orden_manual(db_session, tenant)

    rng = random.Random(7)
    for _ in range(40):
        simular_tick(db_session, rng)

    db_session.refresh(orden)
    assert orden.estado == "active"
    assert [ln.estado for ln in orden.lines] == ["pending"]
    assert all(ln.produced_quantity in (None, 0) for ln in orden.lines)


def test_el_simulador_sigue_trabajando_con_ordenes_propias(db_session):
    """El arreglo no debe dejar la demo parada: sus órdenes siguen produciendo."""
    tenant = _demo(db_session)
    _orden_manual(db_session, tenant)

    resultado = None
    produjo = False
    rng = random.Random(42)
    for _ in range(20):
        resultado = simular_tick(db_session, rng)
        produjo = produjo or any(a.startswith("produce") for a in resultado["acciones"])
    assert produjo, resultado


def test_la_reposicion_copia_la_bobina_de_proveedor_no_un_resto_de_prueba(db_session):
    """El 21-11 entró en producción una bobina de prueba de 40 kg y el simulador la
    copió 1.073 veces: la perfiladora hacía 5 piezas por bobina y la demo se frenó."""
    from decimal import Decimal

    from app.models import Material, StockItem
    from app.services.receiving import receive_coil
    from app.services.simulador import _reponer_bobina

    tenant = _demo(db_session)
    fleje = db_session.scalar(
        select(Material).where(Material.tenant_id == tenant.id, Material.code == "FLEJE-D265-18")
    )
    mayor = max(
        s.cantidad_inicial
        for s in db_session.scalars(select(StockItem).where(StockItem.material_id == fleje.id))
    )
    receive_coil(
        db_session, tenant.id, None,
        material_id=fleje.id, lote="PRUEBA-T162", coil_id="PRUEBA-T162-A", peso=Decimal("40"),
    )
    db_session.commit()

    nueva = _reponer_bobina(db_session, tenant.id, fleje.id, None)

    assert nueva.cantidad_inicial == mayor
    assert nueva.cantidad_inicial > Decimal("1000")


def test_el_relleno_no_produce_con_bobinas_que_aun_no_habian_llegado(db_session):
    """Trazabilidad del relleno: recepción y vinculación de cada bobina quedan antes
    de su primera pieza (antes salían a la hora real, después de la producción)."""
    from datetime import UTC, datetime, timedelta

    from sqlalchemy import func

    from app.models import MaterialTransaction, StockItem
    from app.services.medicion import _utc
    from app.services.simulador import simular_tick

    tenant = _demo(db_session)
    rng = random.Random(3)
    # Un día laborable en el pasado, como hace rellenar_hueco tramo a tramo
    base = datetime.now(UTC) - timedelta(days=3)
    while base.weekday() >= 5:
        base -= timedelta(days=1)
    base = base.replace(hour=9, minute=0, second=0, microsecond=0)
    for i in range(60):
        simular_tick(db_session, rng, minutos_tick=5, ahora=base + timedelta(minutes=5 * i))

    primeras: dict[str, datetime] = {}
    for log in db_session.scalars(
        select(ProductionLog).where(
            ProductionLog.tenant_id == tenant.id,
            ProductionLog.action == "produce",
            ProductionLog.timestamp >= base - timedelta(minutes=5),
        )
    ):
        coil = (log.metadata_ or {}).get("activeCoilId")
        if coil:
            t = _utc(log.timestamp)
            primeras[coil] = min(primeras.get(coil, t), t)
    assert primeras, "el relleno no produjo nada"

    import uuid

    revisadas = 0
    for coil, primera in primeras.items():
        bobina = db_session.get(StockItem, uuid.UUID(coil))
        if bobina.lote.startswith("LT-"):  # las que recibe el propio simulador
            assert _utc(bobina.fecha_entrada) <= primera, bobina.coil_id
        primer_vinculo = db_session.scalar(
            select(func.min(MaterialTransaction.created_at)).where(
                MaterialTransaction.stock_item_id == bobina.id,
                MaterialTransaction.motivo.contains("Bobina vinculada"),
                # El vínculo va 1 min antes de la primera pieza, que puede caer
                # en base - 5 min: el margen tiene que ser mayor
                MaterialTransaction.created_at >= base - timedelta(minutes=10),
            )
        )
        if primer_vinculo is not None:
            revisadas += 1
            assert _utc(primer_vinculo) <= primera, bobina.coil_id
    assert revisadas > 0, "el relleno no vinculó ninguna bobina"


def test_el_arranque_no_pasa_las_reparaciones_de_la_demo(db_session, monkeypatch):
    """Las reparaciones recorren todas las órdenes contra Neon: en el arranque
    retrasaban 30 s el primer acceso. Con reparar=False no se llaman."""
    import app.services.seed_estanterias as se

    _demo(db_session)
    llamadas = []
    for nombre in ("reparar_historico_demo", "reparar_demo_coherente", "reparar_costes_demo"):
        monkeypatch.setattr(se, nombre, lambda *a, n=nombre, **k: llamadas.append(n))

    resultado = se.seed_estanterias(db_session, reparar=False)

    assert resultado["created"] is False
    assert llamadas == []
    se.seed_estanterias(db_session)  # por defecto sí repara
    assert "reparar_costes_demo" in llamadas


def test_el_bucle_repara_la_demo_antes_del_primer_relleno(monkeypatch):
    import asyncio

    import app.services.simulador as sim

    orden = []

    async def falso_bloqueo(trabajo, *args):
        orden.append(trabajo.__name__)
        if trabajo is sim._relleno_en_sesion:
            raise asyncio.CancelledError
        return {}

    monkeypatch.setattr(sim, "_con_bloqueo", falso_bloqueo)
    try:
        asyncio.run(sim.bucle_simulador(5))
    except asyncio.CancelledError:
        pass

    assert orden == ["reparar_demo_en_sesion", "_relleno_en_sesion"]


def test_la_demo_lanza_una_orden_con_el_plazo_apurado_y_solo_una(db_session):
    from datetime import UTC, datetime, timedelta

    from app.models import Order
    from app.services.panel_turno import resumen_turno
    from app.services.simulador import _reponer_ordenes

    tenant = _demo(db_session)
    rng = random.Random(3)

    def activas():
        return db_session.scalars(
            select(Order).where(Order.tenant_id == tenant.id, Order.estado == "active")
        ).all()

    def apuradas():
        return [o for o in activas() if "plazo apurado" in (o.notas or "")]

    def completa(ordenes):
        for o in ordenes:
            o.estado = "completed"
            for ln in o.lines:
                ln.estado = "completed"
        db_session.commit()

    completa(activas())
    _reponer_ordenes(db_session, tenant.id, rng)

    [urgente] = apuradas()
    fila = next(
        o for o in resumen_turno(db_session, tenant.id)["ordenes"] if o["numero"] == urgente.numero
    )
    assert fila["estado"] == "en_riesgo"
    resto = [o for o in activas() if o.id != urgente.id]
    plazo_normal = datetime.now(UTC) + timedelta(days=6)
    assert resto and all(o.fecha_entrega.replace(tzinfo=UTC) > plazo_normal for o in resto)

    completa(resto)
    _reponer_ordenes(db_session, tenant.id, rng)
    assert [o.id for o in apuradas()] == [urgente.id]


def test_horas_de_trabajo_sin_el_fin_de_semana():
    from datetime import datetime
    from zoneinfo import ZoneInfo

    from app.services.shifts import horas_laborables, sumar_horas_laborables

    madrid = ZoneInfo("Europe/Madrid")
    viernes = datetime(2026, 10, 30, 20, 0, tzinfo=madrid)
    lunes = datetime(2026, 11, 2, 0, 0, tzinfo=madrid)
    sabado = datetime(2026, 10, 31, 12, 0, tzinfo=madrid)

    assert horas_laborables(viernes, lunes) == 4
    assert horas_laborables(lunes, viernes) == 0
    assert horas_laborables(sabado, lunes) == 2
    assert sumar_horas_laborables(viernes, 4) == lunes
    assert sumar_horas_laborables(sabado, 1) == datetime(2026, 11, 1, 23, 0, tzinfo=madrid)
