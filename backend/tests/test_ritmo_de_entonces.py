"""Al cambiar el ritmo de un puesto, los días anteriores se miden con el que tenían (T-216)."""

from datetime import UTC, datetime, timedelta
from decimal import Decimal

from app.models import Parada, Workstation
from app.services.panel_planta import resumen_planta
from app.services.seed_planta import RITMOS_ANTERIORES, asegurar_planta_realista
from tests.helpers import make_order, make_order_line
from tests.test_admin_router import _do, admin_user  # noqa: F401 - fixture
from tests.test_panel_planta import AHORA, LUNES, _log, _puesto

# El ritmo cambió el martes 27-10 a las 12:00 en planta
CAMBIO = LUNES + timedelta(hours=36)


def _puesto_db(db, tenant, code="PERF-1"):
    return db.query(Workstation).filter_by(tenant_id=tenant.id, code=code).one()


def _hora(db, tenant, user, cuando, piezas):
    """Una hora de trabajo a `piezas` por hora."""
    orden = make_order(db, tenant, numero=f"OP-{cuando:%d%H}")
    linea = make_order_line(db, orden, workstation="PERF-1", total_quantity=5000)
    _log(db, tenant, user, orden, linea, cuando, piezas, meta={"efficiency": piezas})


def test_cambiar_el_ritmo_desde_admin_no_cambia_los_dias_pasados(
    db_session, tenant, user, admin_user  # noqa: F811
):
    _puesto(db_session, tenant, "PERF-1", ritmo=50)
    ayer = datetime.now(UTC) - timedelta(days=1)
    _hora(db_session, tenant, user, ayer, 45)
    ahora = ayer + timedelta(minutes=1)
    antes = resumen_planta(db_session, tenant.id, "8semanas", ahora)
    assert antes["eficiencia"]["rendimiento"] == 90.0

    ws = _puesto_db(db_session, tenant)
    r = _do(
        db_session, admin_user, "patch", f"/api/v1/admin/workstations/{ws.id}",
        json={"piezas_hora_nominal": 200},
    )
    assert r.status_code == 200

    despues = resumen_planta(db_session, tenant.id, "8semanas", ahora)
    assert despues["eficiencia"] == antes["eficiencia"]
    assert despues["plan"] == antes["plan"]
    assert despues["tendencia"] == antes["tendencia"]


def test_una_ventana_con_el_cambio_en_medio_suma_cada_tramo_a_su_ritmo(db_session, tenant, user):
    from app.services.ritmos import cambiar_ritmo

    _puesto(db_session, tenant, "PERF-1", ritmo=50)
    _hora(db_session, tenant, user, CAMBIO - timedelta(hours=2), 45)
    _hora(db_session, tenant, user, CAMBIO + timedelta(hours=2), 180)
    # Media hora parada antes del cambio y otra media después
    for inicio in (CAMBIO - timedelta(hours=4), CAMBIO + timedelta(hours=4)):
        db_session.add(
            Parada(
                tenant_id=tenant.id, puesto="PERF-1", operario_id=user.id, motivo="ajustes",
                inicio=inicio, fin=inicio + timedelta(minutes=30),
            )
        )
    cambiar_ritmo(_puesto_db(db_session, tenant), Decimal("200"), CAMBIO)
    db_session.commit()

    r = resumen_planta(db_session, tenant.id, "semana", AHORA)

    assert r["eficiencia"]["rendimiento"] == 90.0  # 225 piezas de 50 + 200
    assert r["plan"] == 375  # 50 y 200 trabajando, 25 y 100 en las paradas
    assert r["detalle_puestos"][0]["plan"] == 375


def test_varios_cambios_y_ritmo_repetido(db_session, tenant):
    from app.services.ritmos import cambiar_ritmo, ritmo_en

    _puesto(db_session, tenant, "PERF-1", ritmo=50)
    ws = _puesto_db(db_session, tenant)
    cambiar_ritmo(ws, Decimal("50"), CAMBIO)  # el mismo: no es un cambio
    assert not ws.ritmos_anteriores
    cambiar_ritmo(ws, Decimal("80"), CAMBIO)
    cambiar_ritmo(ws, Decimal("200"), CAMBIO + timedelta(days=1))
    db_session.commit()
    db_session.refresh(ws)

    assert ritmo_en(ws, CAMBIO - timedelta(minutes=1)) == 50
    assert ritmo_en(ws, CAMBIO) == 80
    assert ritmo_en(ws, CAMBIO + timedelta(days=2)) == 200


def test_poner_ritmo_a_un_puesto_que_no_tenia_mide_tambien_lo_anterior(db_session, tenant):
    """Sin ritmo no había medida que conservar: el primero vale para todo."""
    from app.services.ritmos import cambiar_ritmo, ritmo_en

    _puesto(db_session, tenant, "PERF-1")
    ws = _puesto_db(db_session, tenant)
    cambiar_ritmo(ws, Decimal("80"), CAMBIO)
    assert ritmo_en(ws, CAMBIO - timedelta(days=1)) == 80


def test_la_demo_ya_cambiada_recupera_su_ritmo_de_antes(db_session, tenant):
    """La demo pasó a los ritmos de T-212 sin apuntar los anteriores."""
    from app.services.ritmos import ritmo_en
    from app.services.seed_planta import CAMBIO_RITMOS

    asegurar_planta_realista(db_session, tenant.id)
    for ws in db_session.query(Workstation).filter_by(tenant_id=tenant.id):
        assert not ws.ritmos_anteriores  # planta nueva: nada que recuperar
        ws.created_at = CAMBIO_RITMOS - timedelta(days=5)
    db_session.commit()

    for _ in range(2):  # idempotente
        asegurar_planta_realista(db_session, tenant.id)
        db_session.commit()
    for ws in db_session.query(Workstation).filter_by(tenant_id=tenant.id):
        antes = float(RITMOS_ANTERIORES.get(ws.code, ws.piezas_hora_nominal))
        assert ritmo_en(ws, CAMBIO_RITMOS - timedelta(hours=1)) == antes
        assert ritmo_en(ws, CAMBIO_RITMOS) == float(ws.piezas_hora_nominal)
        assert len(ws.ritmos_anteriores or []) == (1 if ws.code in RITMOS_ANTERIORES else 0)
