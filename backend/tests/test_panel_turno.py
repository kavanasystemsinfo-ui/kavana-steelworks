"""Tests de la vista Turno del panel de mando (services/panel_turno.py)."""

from datetime import UTC, datetime, timedelta
from decimal import Decimal

from app.models import Incidencia, ProductionLog, Workstation
from app.services.panel_turno import resumen_turno, ventana_turno
from tests.helpers import auth_headers, make_order, make_order_line, make_tenant

# Martes 27-10-2026 a las 18:00 en planta (Madrid, UTC+1): turno B, 4 h transcurridas
AHORA = datetime(2026, 10, 27, 17, 0, tzinfo=UTC)
INICIO_B = datetime(2026, 10, 27, 13, 0, tzinfo=UTC)


def _puesto(db, tenant, code, ritmo=None):
    ws = Workstation(
        tenant_id=tenant.id,
        code=code,
        name=f"Puesto {code}",
        piezas_hora_nominal=Decimal(str(ritmo)) if ritmo else None,
    )
    db.add(ws)
    db.commit()
    return ws


def _produce(db, tenant, user, order, line, cuando, piezas, action="produce", meta=None):
    db.add(
        ProductionLog(
            tenant_id=tenant.id,
            order_id=order.id,
            line_id=line.id,
            operator_id=user.id,
            timestamp=cuando,
            action=action,
            quantity=Decimal(str(piezas)),
            metadata_=meta or {},
        )
    )
    db.commit()


def test_ventana_de_cada_turno():
    assert ventana_turno(AHORA) == ("B", INICIO_B, INICIO_B + timedelta(hours=8))
    # 03:00 en planta: turno C que empezó a las 22:00 del día anterior
    codigo, inicio, _ = ventana_turno(datetime(2026, 10, 28, 2, 0, tzinfo=UTC))
    assert codigo == "C"
    assert inicio == datetime(2026, 10, 27, 21, 0, tzinfo=UTC)


def test_sin_ritmo_no_hay_plan(db_session, tenant):
    _puesto(db_session, tenant, "PERF-1")
    order = make_order(db_session, tenant)
    line = make_order_line(db_session, order, workstation="PERF-1", total_quantity=100)
    line.estado = "in_progress"
    db_session.commit()

    r = resumen_turno(db_session, tenant.id, AHORA)

    assert r["turno"]["codigo"] == "B"
    assert r["turno"]["transcurrido_min"] == 240
    assert r["plan_turno"] is None
    assert r["eficiencia"] is None


def test_plan_piezas_y_prevision(db_session, tenant, user):
    _puesto(db_session, tenant, "PERF-1", ritmo=50)
    _puesto(db_session, tenant, "LIBRE-1", ritmo=100)  # sin orden: no cuenta en el plan
    order = make_order(db_session, tenant)
    line = make_order_line(db_session, order, workstation="PERF-1", total_quantity=1000)
    line.estado = "in_progress"
    db_session.commit()
    # Antes del turno: no cuenta
    _produce(db_session, tenant, user, order, line, INICIO_B - timedelta(minutes=5), 99)
    _produce(db_session, tenant, user, order, line, INICIO_B + timedelta(minutes=30), 100)
    _produce(db_session, tenant, user, order, line, AHORA - timedelta(minutes=20), 40)

    r = resumen_turno(db_session, tenant.id, AHORA)

    assert r["piezas"] == 140
    assert r["plan_turno"] == 400  # 50 pz/h × 8 h
    assert r["plan_ahora"] == 200  # 50 pz/h × 4 h
    # Última hora: 40 piezas → 40 pz/h × 4 h restantes
    assert r["prevision_cierre"] == 300
    assert r["serie"][0] == {"minuto": 0, "piezas": 0.0}
    assert r["serie"][-1]["piezas"] == 140
    assert r["eficiencia"]["rendimiento"] == 70.0
    assert r["eficiencia"]["mas_resta"] == "rendimiento"


def test_paradas_del_turno_y_pendientes(db_session, tenant, user):
    _puesto(db_session, tenant, "PUNZ-1", ritmo=40)
    order = make_order(db_session, tenant, numero="2602")
    order.fecha_entrega = AHORA + timedelta(hours=1)
    line = make_order_line(db_session, order, workstation="PUNZ-1", total_quantity=120)
    line.estado = "in_progress"
    db_session.add_all(
        [
            Incidencia(
                tenant_id=tenant.id,
                puesto="PUNZ-1",
                operario_id=user.id,
                descripcion="Bobina agotada",
                tipo="material",
                estado="abierta",
                created_at=AHORA - timedelta(minutes=23),
            ),
            # Cerrada en el turno: cuenta su tiempo declarado
            Incidencia(
                tenant_id=tenant.id,
                puesto="PUNZ-1",
                operario_id=user.id,
                descripcion="Atasco",
                tipo="maquina",
                estado="resuelta",
                tiempo_parada_min=Decimal("10"),
                created_at=INICIO_B + timedelta(minutes=10),
            ),
            # Cerrada en el turno anterior: no cuenta
            Incidencia(
                tenant_id=tenant.id,
                puesto="PUNZ-1",
                operario_id=user.id,
                descripcion="Antigua",
                tipo="maquina",
                estado="cerrada",
                tiempo_parada_min=Decimal("90"),
                created_at=INICIO_B - timedelta(hours=2),
            ),
        ]
    )
    db_session.commit()

    r = resumen_turno(db_session, tenant.id, AHORA)

    assert r["paradas"]["minutos"] == 33
    assert r["paradas"]["numero"] == 2
    assert r["paradas"]["mayor"]["motivo"] == "falta de material"
    [puesto] = r["puestos"]
    assert puesto["estado"] == "parado"
    assert puesto["minutos"] == 23
    [orden] = r["ordenes"]
    assert orden["estado"] == "retraso"  # faltan 3 h de trabajo y queda 1 h
    urgencias = [p["urgencia"] for p in r["pendientes"]]
    assert urgencias == ["urgente", "hoy"]
    assert r["pendientes"][0]["titulo"] == "PUNZ-1 parado · falta de material"


def test_puesto_en_marcha_sin_registrar_se_revisa(db_session, tenant, user):
    _puesto(db_session, tenant, "DOBL-1", ritmo=30)
    order = make_order(db_session, tenant)
    line = make_order_line(db_session, order, workstation="DOBL-1", total_quantity=80)
    line.estado = "in_progress"
    db_session.commit()
    _produce(db_session, tenant, user, order, line, AHORA - timedelta(minutes=45), 5)

    r = resumen_turno(db_session, tenant.id, AHORA)

    assert r["puestos"][0]["estado"] == "sin_registrar"
    assert r["pendientes"][-1]["urgencia"] == "revisar"


def test_chatarra_en_porcentaje_de_los_kilos(db_session, tenant, user):
    _puesto(db_session, tenant, "PERF-1", ritmo=50)
    order = make_order(db_session, tenant)
    line = make_order_line(db_session, order, workstation="PERF-1", total_quantity=100)
    _produce(
        db_session,
        tenant,
        user,
        order,
        line,
        AHORA - timedelta(minutes=10),
        10,
        meta={"consumedMaterial": "kg", "consumedAmount": 97},
    )
    _produce(db_session, tenant, user, order, line, AHORA - timedelta(minutes=5), 3, action="scrap")

    r = resumen_turno(db_session, tenant.id, AHORA)

    assert r["chatarra"] == {"kg": 3.0, "pct": 3.0}


def test_endpoint_turno_solo_supervisor_y_por_tenant(db_session, tenant):
    from tests.test_auth_roles import _client

    _puesto(db_session, tenant, "PERF-1", ritmo=50)
    otro = make_tenant(db_session, name="Otro", slug="otro")
    _puesto(db_session, otro, "AJENO-1", ritmo=50)

    sup = _client(
        db_session, auth_headers(db_session, tenant, role="supervisor", email="s@t.local")
    )
    r = sup.get("/api/v1/supervisor/turno")
    assert r.status_code == 200
    assert [p["code"] for p in r.json()["puestos"]] == ["PERF-1"]

    op = _client(db_session, auth_headers(db_session, tenant, role="operator", email="o@t.local"))
    assert op.get("/api/v1/supervisor/turno").status_code == 403


def test_en_fin_de_semana_la_planta_esta_parada_y_se_resume_el_ultimo_turno(db_session, tenant):
    from zoneinfo import ZoneInfo

    madrid = ZoneInfo("Europe/Madrid")
    sabado = datetime(2026, 10, 31, 12, 0, tzinfo=madrid)

    r = resumen_turno(db_session, tenant.id, sabado)

    assert r["planta_parada"] is True
    assert r["proximo_arranque"] == datetime(2026, 11, 1, 22, 0, tzinfo=madrid).astimezone(
        UTC
    ).isoformat()
    # El último turno trabajado es el B del viernes, cerrado entero
    assert r["turno"]["codigo"] == "B"
    assert r["turno"]["fin"] == datetime(2026, 10, 30, 22, 0, tzinfo=madrid).astimezone(
        UTC
    ).isoformat()
    assert r["turno"]["transcurrido_min"] == r["turno"]["duracion_min"]


def test_en_horario_de_produccion_la_planta_no_esta_parada(db_session, tenant):
    r = resumen_turno(db_session, tenant.id, AHORA)
    assert r["planta_parada"] is False
    assert r["proximo_arranque"] is None


def test_la_orden_enseña_producto_y_cliente_por_separado(db_session, tenant):
    _puesto(db_session, tenant, "PERF-1", ritmo=100)
    order = make_order(db_session, tenant)
    order.cliente = "Metálicas del Sur S.A."
    line = make_order_line(db_session, order, workstation="PERF-1", total_quantity=100)
    line.estado = "in_progress"
    db_session.commit()

    r = resumen_turno(db_session, tenant.id, AHORA)

    fila = r["ordenes"][0]
    assert fila["cliente"] == "Metálicas del Sur S.A."
    assert fila["producto"] != "Metálicas del Sur S.A."  # sin producto es None, no el cliente


def test_entre_ordenes_a_tiempo_va_primero_la_de_menos_margen(db_session, tenant):
    _puesto(db_session, tenant, "PERF-1", ritmo=100)
    for numero, piezas in (("2601", 100), ("2602", 2000)):  # 1 h y 20 h de trabajo
        order = make_order(db_session, tenant, numero=numero)
        order.fecha_entrega = AHORA + timedelta(hours=100)
        line = make_order_line(db_session, order, workstation="PERF-1", total_quantity=piezas)
        line.estado = "in_progress"
    db_session.commit()

    r = resumen_turno(db_session, tenant.id, AHORA)

    assert [o["estado"] for o in r["ordenes"]] == ["a_tiempo", "a_tiempo"]
    assert [o["numero"] for o in r["ordenes"]] == ["2602", "2601"]


def _orden(db, tenant, numero, entrega, *lineas, estado="pending"):
    """Orden con entrega y una línea por cada (puesto, piezas)."""
    order = make_order(db, tenant, numero=numero)
    order.fecha_entrega = entrega
    for i, (puesto, piezas) in enumerate(lineas, start=1):
        line = make_order_line(db, order, workstation=puesto, total_quantity=piezas, linea_numero=i)
        line.estado = estado
    db.commit()
    return order


def test_el_fin_de_semana_no_cuenta_como_tiempo_para_entregar(db_session, tenant):
    viernes = datetime(2026, 10, 30, 16, 0, tzinfo=UTC)  # 17:00 en Madrid
    lunes = datetime(2026, 11, 2, 6, 0, tzinfo=UTC)  # 07:00 en Madrid
    _puesto(db_session, tenant, "PERF-1", ritmo=100)
    _orden(db_session, tenant, "2601", lunes, ("PERF-1", 1500))  # 15 h de trabajo

    [fila] = resumen_turno(db_session, tenant.id, viernes)["ordenes"]

    assert fila["horas_quedan"] == 14  # 5 h del viernes y 9 desde el domingo a las 22:00
    assert fila["estado"] == "retraso"


def test_una_orden_espera_a_las_que_tiene_delante_en_su_puesto(db_session, tenant):
    _puesto(db_session, tenant, "PERF-1", ritmo=100)
    entrega = AHORA + timedelta(hours=10)
    _orden(db_session, tenant, "2601", entrega, ("PERF-1", 600))
    _orden(db_session, tenant, "2602", entrega, ("PERF-1", 600))

    filas = {o["numero"]: o for o in resumen_turno(db_session, tenant.id, AHORA)["ordenes"]}

    assert (filas["2601"]["horas_faltan"], filas["2601"]["estado"]) == (6, "a_tiempo")
    assert (filas["2602"]["horas_faltan"], filas["2602"]["estado"]) == (12, "retraso")


def test_lo_que_ya_esta_en_marcha_en_el_puesto_va_delante(db_session, tenant):
    _puesto(db_session, tenant, "PERF-1", ritmo=100)
    entrega = AHORA + timedelta(hours=30)
    _orden(db_session, tenant, "2601", entrega, ("PERF-1", 200))
    _orden(db_session, tenant, "2602", entrega, ("PERF-1", 500), estado="in_progress")

    filas = {o["numero"]: o for o in resumen_turno(db_session, tenant.id, AHORA)["ordenes"]}

    assert filas["2602"]["horas_faltan"] == 5
    assert filas["2601"]["horas_faltan"] == 7


def test_los_pasos_de_una_orden_se_solapan(db_session, tenant):
    # Cada paso arranca en cuanto le llegan piezas: manda el más lento, no la suma
    _puesto(db_session, tenant, "PERF-1", ritmo=100)
    _puesto(db_session, tenant, "SOLD-1", ritmo=100)
    _orden(
        db_session, tenant, "2601", AHORA + timedelta(hours=40), ("PERF-1", 1000), ("SOLD-1", 400)
    )

    [fila] = resumen_turno(db_session, tenant.id, AHORA)["ordenes"]

    assert fila["horas_faltan"] == 10


def test_un_puesto_que_espera_piezas_no_suma_al_plan(db_session, tenant):
    _puesto(db_session, tenant, "CORTE-1", ritmo=100)
    _puesto(db_session, tenant, "DOBL-1", ritmo=50)
    order = make_order(db_session, tenant)
    corte = make_order_line(db_session, order, workstation="CORTE-1", total_quantity=100)
    corte.estado = "in_progress"
    make_order_line(db_session, order, workstation="DOBL-1", total_quantity=100, linea_numero=2)
    db_session.commit()

    r = resumen_turno(db_session, tenant.id, AHORA)

    estados = {p["code"]: p["estado"] for p in r["puestos"]}
    assert estados["DOBL-1"] == "preparado"
    # Solo CORTE-1, y solo lo que tiene su orden: 100 piezas (no 100 piezas/h x 8 h)
    assert r["plan_turno"] == 100


def test_el_plan_no_pasa_de_las_piezas_que_tienen_las_ordenes(db_session, tenant, user):
    """Regresión 08-12: con órdenes de 80 piezas y ritmos de 120 pz/h el panel planificaba
    8 h a ritmo nominal (1.856 piezas) y daba una velocidad del 4 % con la planta trabajando."""
    _puesto(db_session, tenant, "PERF-1", ritmo=120)
    order = make_order(db_session, tenant)
    line = make_order_line(db_session, order, workstation="PERF-1", total_quantity=80)
    line.estado = "in_progress"
    line.produced_quantity = 60
    db_session.commit()
    _produce(db_session, tenant, user, order, line, INICIO_B + timedelta(minutes=30), 40)
    _produce(db_session, tenant, user, order, line, AHORA - timedelta(minutes=30), 20)

    r = resumen_turno(db_session, tenant.id, AHORA)

    assert r["piezas"] == 60
    assert r["plan_turno"] == 80  # 60 hechas + 20 que faltan, no 120 x 8 = 960
    assert r["plan_ahora"] == 80
    # Al ritmo de la última hora saldrían 140, pero la orden solo tiene 80
    assert r["prevision_cierre"] == 80
    assert r["eficiencia"]["rendimiento"] == 75.0  # 60 de 80, no 60 de 480
    assert r["piezas"] <= r["plan_turno"]


def test_un_puesto_que_ya_cerro_su_orden_cuenta_lo_hecho_en_el_plan(db_session, tenant, user):
    """Sin orden en curso pero con piezas en el turno: el plan no puede quedar por debajo."""
    _puesto(db_session, tenant, "PERF-1", ritmo=120)
    order = make_order(db_session, tenant)
    line = make_order_line(db_session, order, workstation="PERF-1", total_quantity=80)
    line.estado = "completed"
    line.produced_quantity = 80
    db_session.commit()
    _produce(db_session, tenant, user, order, line, INICIO_B + timedelta(minutes=40), 80)

    r = resumen_turno(db_session, tenant.id, AHORA)

    assert r["piezas"] == 80
    assert r["plan_turno"] == 80
    assert r["piezas"] <= r["plan_turno"]

def test_la_alerta_de_stock_bajo_se_lee_con_cantidades_redondeadas():
    from app.services.panel_turno import _cant

    assert _cant(418.341) == "418"
    assert _cant(12500) == "12.500"
    assert _cant(0) == "0"


def test_la_prevision_no_proyecta_un_puesto_rapido_que_acaba_su_orden(db_session, tenant, user):
    """Regresión 15-12 (T-190): la previsión llevaba el ritmo de toda la planta al cierre.
    Una perfiladora rápida a la que le quedaban 20 piezas inflaba el ritmo y el panel
    preveía el 100 % del plan con la planta muy por debajo."""
    _puesto(db_session, tenant, "PERF-1", ritmo=150)
    _puesto(db_session, tenant, "SOLD-1", ritmo=50)
    order = make_order(db_session, tenant)
    rapida = make_order_line(db_session, order, workstation="PERF-1", total_quantity=300)
    rapida.estado = "in_progress"
    rapida.produced_quantity = 280  # le faltan 20
    lenta = make_order_line(
        db_session, order, workstation="SOLD-1", total_quantity=1000, linea_numero=2
    )
    lenta.estado = "in_progress"
    lenta.produced_quantity = 40
    db_session.commit()
    _produce(db_session, tenant, user, order, rapida, AHORA - timedelta(minutes=30), 280)
    _produce(db_session, tenant, user, order, lenta, AHORA - timedelta(minutes=30), 40)

    r = resumen_turno(db_session, tenant.id, AHORA)

    # PERF-1: 280 + las 20 que le faltan. SOLD-1: 40 + 40 pz/h × 4 h = 200.
    # Con el ritmo de toda la planta (320 pz/h) saldrían 320 + 1.280, recortado al plan.
    assert r["piezas"] == 320
    assert r["prevision_cierre"] == 300 + 200
    assert r["prevision_cierre"] < r["plan_turno"]
