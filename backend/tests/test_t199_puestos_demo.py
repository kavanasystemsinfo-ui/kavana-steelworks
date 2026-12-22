"""T-199: un visitante no puede parar la planta de la demo desde Admin."""

import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.routers import admin as admin_router
from tests.helpers import auth_headers_for, make_tenant, make_user
from tests.test_panel_turno import _puesto

RUTA = "/api/v1/admin/workstations"


@pytest.fixture(autouse=True)
def _bd(db_session):
    app.dependency_overrides[admin_router.get_db] = lambda: db_session
    yield
    app.dependency_overrides.clear()


@pytest.fixture()
def demo(db_session):
    return make_tenant(db_session, name="Demo Aceros", slug="demo")


def _admin(db, tenant):
    admin = make_user(db, tenant, email=f"admin@{tenant.slug}.local", role="admin")
    cliente = TestClient(app)
    cliente.headers.update(auth_headers_for(db, admin))
    return cliente


@pytest.mark.parametrize(
    "cambio", [{"is_active": False}, {"consume_bobina": False}, {"piezas_hora_nominal": 1}]
)
def test_demo_no_deja_cambiar_un_puesto_de_la_planta(db_session, demo, cambio):
    ws = _puesto(db_session, demo, "PERF-LAR", ritmo=70)
    r = _admin(db_session, demo).patch(f"{RUTA}/{ws.id}", json=cambio)
    assert r.status_code == 403, r.text
    db_session.refresh(ws)
    assert ws.is_active and ws.consume_bobina and ws.piezas_hora_nominal == 70


def test_demo_no_deja_desactivar_un_puesto_de_la_planta(db_session, demo):
    ws = _puesto(db_session, demo, "PERF-LAR", ritmo=70)
    r = _admin(db_session, demo).delete(f"{RUTA}/{ws.id}")
    assert r.status_code == 403, r.text
    db_session.refresh(ws)
    assert ws.is_active


def test_demo_no_deja_reactivar_un_puesto_retirado(db_session, demo):
    ws = _puesto(db_session, demo, "LINEA-1")
    ws.is_active = False
    db_session.commit()
    r = _admin(db_session, demo).patch(f"{RUTA}/{ws.id}", json={"is_active": True})
    assert r.status_code == 403, r.text


def test_demo_si_deja_crear_y_cambiar_un_puesto_propio(db_session, demo):
    cliente = _admin(db_session, demo)
    r = cliente.post(RUTA, json={"code": "PRUEBA-1", "name": "Mi puesto"})
    assert r.status_code == 201, r.text
    ruta = f"{RUTA}/{r.json()['id']}"
    assert cliente.patch(ruta, json={"consume_bobina": False}).status_code == 200
    assert cliente.delete(ruta).status_code == 200


def test_una_empresa_real_si_puede_desactivar_sus_puestos(db_session, tenant):
    ws = _puesto(db_session, tenant, "PERF-LAR", ritmo=70)
    r = _admin(db_session, tenant).delete(f"{RUTA}/{ws.id}")
    assert r.status_code == 200, r.text
