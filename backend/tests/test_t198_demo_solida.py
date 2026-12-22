"""T-198: fallos de la demo vistos en la auditoría del 2026-12-22."""

from datetime import UTC, timedelta
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import event, select

from app.main import app
from app.models import User
from app.routers import admin as admin_router
from app.services import panel_turno, simulador
from app.services.panel_costes import panel_costes
from app.services.panel_turno import momento_de_la_demo, resumen_turno
from tests.helpers import auth_headers_for, make_order, make_order_line, make_tenant, make_user
from tests.test_panel_turno import AHORA, INICIO_B, _produce, _puesto

# ── Las cuentas compartidas de la demo no se pueden romper desde Admin ──


@pytest.fixture()
def demo(db_session):
    return make_tenant(db_session, name="Demo Aceros", slug="demo")


def _admin(db, tenant, email="admin@demo.local"):
    admin = db.scalar(select(User).where(User.email == email)) or make_user(
        db, tenant, email=email, role="admin"
    )
    cliente = TestClient(app)
    cliente.headers.update(auth_headers_for(db, admin))
    return cliente


@pytest.fixture(autouse=True)
def _bd(db_session):
    app.dependency_overrides[admin_router.get_db] = lambda: db_session
    yield
    app.dependency_overrides.clear()


@pytest.mark.parametrize(
    "cambio", [{"password": "otra1234"}, {"role": "materials"}, {"is_active": False}]
)
def test_demo_no_deja_romper_las_cuentas_compartidas(db_session, demo, cambio):
    operario = make_user(db_session, demo, email="operario@demo.local")
    r = _admin(db_session, demo).patch(f"/api/v1/admin/users/{operario.id}", json=cambio)
    assert r.status_code == 403, r.text


def test_demo_no_deja_eliminar_una_cuenta_compartida(db_session, demo):
    operario = make_user(db_session, demo, email="operario@demo.local")
    r = _admin(db_session, demo).delete(f"/api/v1/admin/users/{operario.id}")
    assert r.status_code == 403, r.text
    db_session.refresh(operario)
    assert operario.is_active


@pytest.mark.parametrize("cambio", [{"slug": "x"}, {"name": "x"}, {"status": "suspended"}])
def test_demo_no_deja_cambiar_la_identidad_de_la_empresa(db_session, demo, cambio):
    r = _admin(db_session, demo).put("/api/v1/admin/tenant", json=cambio)
    assert r.status_code == 403, r.text


def test_demo_si_deja_probar_el_resto_de_admin(db_session, demo):
    """El formulario manda siempre nombre, slug, estado y rol aunque no cambien."""
    operario = make_user(db_session, demo, email="operario@demo.local")
    cliente = _admin(db_session, demo)
    r = cliente.put(
        "/api/v1/admin/tenant",
        json={
            "name": "Demo Aceros",
            "slug": "demo",
            "status": "active",
            "finances": {"mostrar_costes": True},
        },
    )
    assert r.status_code == 200, r.text
    r = cliente.patch(
        f"/api/v1/admin/users/{operario.id}", json={"role": "operator", "employee_number": "7"}
    )
    assert r.status_code == 200, r.text


def test_una_empresa_real_si_puede_cambiar_sus_usuarios(db_session, tenant, user):
    cliente = _admin(db_session, tenant, "admin@test.local")
    r = cliente.patch(f"/api/v1/admin/users/{user.id}", json={"password": "otra1234"})
    assert r.status_code == 200, r.text


# ── El panel de costes no hace una consulta por orden ──


def _consultas_de_costes(db, tenant) -> int:
    db.expire_all()
    sql = []

    def contar(_c, _cur, sentencia, *_):
        sql.append(sentencia)

    event.listen(db.get_bind(), "before_cursor_execute", contar)
    try:
        panel_costes(db, tenant.id, "mes")
    finally:
        event.remove(db.get_bind(), "before_cursor_execute", contar)
    return len(sql)


def test_costes_hace_las_mismas_consultas_con_2_ordenes_que_con_12(db_session, tenant):
    def ordenes(desde, hasta):
        for i in range(desde, hasta):
            orden = make_order(db_session, tenant, numero=f"OP-{i}")
            linea = make_order_line(db_session, orden)
            linea.real_cost = Decimal("10")
            orden.estado = "completed"
        db_session.commit()

    tenant_ref = tenant
    ordenes(0, 2)
    pocas = _consultas_de_costes(db_session, tenant_ref)
    ordenes(2, 12)
    assert _consultas_de_costes(db_session, tenant_ref) == pocas


# ── La gráfica y la tarjeta usan el mismo plan ──


def test_plan_de_la_grafica_pasa_por_el_plan_a_esta_hora(db_session, tenant):
    """Un puesto acaba su orden en 1 h: a mitad de turno el plan ya no es una recta."""
    for code, ritmo, total in (("RAPIDO", 100, 100), ("LENTO", 10, 1000)):
        _puesto(db_session, tenant, code, ritmo=ritmo)
        orden = make_order(db_session, tenant, numero=code)
        linea = make_order_line(db_session, orden, workstation=code, total_quantity=total)
        linea.estado = "in_progress"
    db_session.commit()

    r = resumen_turno(db_session, tenant.id, AHORA)

    serie = {p["minuto"]: p["piezas"] for p in r["plan_serie"]}
    assert r["plan_turno"] == 180
    assert serie[0] == 0
    assert serie[240] == r["plan_ahora"] == 140  # la recta daba 90
    assert serie[480] == r["plan_turno"]


# ── Mientras la demo se pone al día se enseña el último registro, no un turno a cero ──


@pytest.fixture()
def despertando(monkeypatch):
    monkeypatch.setattr(simulador, "_poniendo_al_dia", True)
    monkeypatch.setattr(panel_turno, "en_horario_laboral", lambda _ahora: True)


def _con_produccion(db, tenant):
    usuario = make_user(db, tenant, email=f"op-{tenant.slug}@test.local")
    _puesto(db, tenant, "PERF-1", ritmo=50)
    orden = make_order(db, tenant)
    linea = make_order_line(db, orden, workstation="PERF-1", total_quantity=1000)
    linea.estado = "in_progress"
    db.commit()
    _produce(db, tenant, usuario, orden, linea, INICIO_B + timedelta(hours=2), 90)


def test_despertando_se_ensena_el_ultimo_registro(db_session, demo, despertando):
    _con_produccion(db_session, demo)
    momento = momento_de_la_demo(db_session, demo.id)
    assert momento.replace(tzinfo=UTC) == INICIO_B + timedelta(hours=2)
    r = resumen_turno(db_session, demo.id, momento)
    assert r["piezas"] == 90
    assert r["plan_ahora"] == 100


def test_despierta_o_empresa_real_usan_la_hora_actual(db_session, demo, tenant, monkeypatch):
    _con_produccion(db_session, demo)
    monkeypatch.setattr(panel_turno, "en_horario_laboral", lambda _ahora: True)
    monkeypatch.setattr(simulador, "_poniendo_al_dia", False)
    assert momento_de_la_demo(db_session, demo.id) is None
    monkeypatch.setattr(simulador, "_poniendo_al_dia", True)
    assert momento_de_la_demo(db_session, tenant.id) is None
