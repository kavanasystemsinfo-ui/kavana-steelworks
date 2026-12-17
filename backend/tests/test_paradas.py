"""Tests de las paradas con un toque (services/paradas.py, fase 3 del rediseño
del panel de operario, Jorge 28-10)."""

from datetime import UTC, datetime, timedelta

from app.main import app
from app.models import Incidencia, Parada
from app.routers import auth as auth_router
from app.routers import production as production_router
from app.services.paradas import paradas_en
from tests.helpers import authed_client_for


def _cliente(db, user):
    def _gen():
        yield db

    app.dependency_overrides[production_router.get_db] = _gen
    app.dependency_overrides[auth_router.get_db] = _gen
    return authed_client_for(db, user)


def test_parar_y_volver_a_producir(db_session, tenant, user):
    cliente = _cliente(db_session, user)

    r = cliente.post("/api/v1/production/paradas", json={"puesto": "LINEA-1", "motivo": "limpieza"})
    assert r.status_code == 201, r.text
    parada = r.json()
    assert parada["motivo_texto"] == "limpieza" and parada["fin"] is None
    assert cliente.get("/api/v1/production/paradas/abierta").json()["id"] == parada["id"]
    # Una sola parada abierta por operario
    otra = cliente.post(
        "/api/v1/production/paradas", json={"puesto": "LINEA-1", "motivo": "averia"}
    )
    assert otra.status_code == 400

    cambio = cliente.patch(f"/api/v1/production/paradas/{parada['id']}", json={"motivo": "averia"})
    assert cambio.json()["motivo"] == "averia"
    fin = cliente.post(
        f"/api/v1/production/paradas/{parada['id']}/fin", json={"nota": "cuchilla rota"}
    )
    assert fin.status_code == 200
    assert fin.json()["fin"] is not None and fin.json()["nota"] == "cuchilla rota"
    assert cliente.get("/api/v1/production/paradas/abierta").json() is None


def test_motivo_no_valido(db_session, tenant, user):
    cliente = _cliente(db_session, user)
    r = cliente.post("/api/v1/production/paradas", json={"puesto": "LINEA-1", "motivo": "siesta"})
    assert r.status_code == 400


def test_cerrar_la_jornada_cierra_la_parada(db_session, tenant, user):
    cliente = _cliente(db_session, user)
    cliente.post("/api/v1/production/paradas", json={"puesto": "LINEA-1", "motivo": "ajustes"})
    assert cliente.post("/api/v1/auth/close-shift").status_code == 200
    assert db_session.query(Parada).one().fin is not None


def test_paradas_en_suma_paradas_e_incidencias_recortadas(db_session, tenant, user):
    ahora = datetime.now(UTC)
    desde, hasta = ahora - timedelta(hours=2), ahora
    db_session.add_all(
        [
            # Empezó antes de la ventana: cuenta 30 min (desde el inicio)
            Parada(
                tenant_id=tenant.id, puesto="LINEA-1", operario_id=user.id, motivo="cambio_modelo",
                inicio=desde - timedelta(minutes=10), fin=desde + timedelta(minutes=30),
            ),
            # Abierta: cuenta hasta ahora (15 min)
            Parada(
                tenant_id=tenant.id, puesto="LINEA-2", operario_id=user.id, motivo="averia",
                inicio=ahora - timedelta(minutes=15),
            ),
            Incidencia(
                tenant_id=tenant.id, puesto="LINEA-3", operario_id=user.id, descripcion="motor",
                tipo="maquina", estado="cerrada", tiempo_parada_min=20,
                created_at=ahora - timedelta(minutes=50),
            ),
        ]
    )
    db_session.commit()

    paradas = {p["puesto"]: p for p in paradas_en(db_session, tenant.id, desde, hasta)}
    assert round(paradas["LINEA-1"]["minutos"]) == 30
    assert paradas["LINEA-1"]["motivo"] == "cambio de modelo"
    assert round(paradas["LINEA-2"]["minutos"]) == 15 and paradas["LINEA-2"]["abierta"]
    assert paradas["LINEA-3"]["minutos"] == 20


# ── Listado de paradas con hora de inicio, de fin y duración (panel, sección Paradas) ──


def test_listado_paradas_da_inicio_fin_y_duracion_de_cada_una(db_session, tenant, user):
    from app.services.paradas import listado_paradas

    ahora = datetime.now(UTC)
    desde, hasta = ahora - timedelta(days=2), ahora
    db_session.add_all(
        [
            # Cerrada: 40 min, de hace 3 h a hace 2 h 20 min
            Parada(
                tenant_id=tenant.id, puesto="PERF-LAR", operario_id=user.id, motivo="averia",
                inicio=ahora - timedelta(hours=3), fin=ahora - timedelta(hours=2, minutes=20),
            ),
            # Abierta: sin fin, la duración llega hasta ahora (15 min)
            Parada(
                tenant_id=tenant.id, puesto="PIN-1", operario_id=user.id, motivo="limpieza",
                inicio=ahora - timedelta(minutes=15),
            ),
            # Incidencia cerrada: empieza al crearse y dura lo declarado (90 min)
            Incidencia(
                tenant_id=tenant.id, puesto="ROB-1", operario_id=user.id, descripcion="sensor",
                tipo="maquina", estado="resuelta", tiempo_parada_min=90,
                created_at=ahora - timedelta(hours=6),
            ),
            # Incidencia cerrada de antes de la ventana: no sale
            Incidencia(
                tenant_id=tenant.id, puesto="MON-1", operario_id=user.id, descripcion="vieja",
                tipo="otro", estado="cerrada", tiempo_parada_min=30,
                created_at=ahora - timedelta(days=5),
            ),
        ]
    )
    db_session.commit()

    lista = listado_paradas(db_session, tenant.id, desde, hasta)

    assert [p["puesto"] for p in lista] == ["PIN-1", "PERF-LAR", "ROB-1"]  # la más reciente primero
    abierta, cerrada, incidencia = lista
    assert abierta["abierta"] is True and abierta["fin"] is None
    assert round(abierta["minutos"]) == 15
    assert cerrada["abierta"] is False and round(cerrada["minutos"]) == 40
    assert cerrada["fin"] - cerrada["inicio"] == timedelta(minutes=40)
    assert cerrada["motivo"] == "avería"
    assert incidencia["inicio"] == ahora - timedelta(hours=6)
    assert incidencia["fin"] - incidencia["inicio"] == timedelta(minutes=90)
    assert incidencia["minutos"] == 90


def test_listado_paradas_no_mezcla_empresas_y_respeta_el_limite(db_session, tenant, user):
    from app.services.paradas import listado_paradas
    from tests.helpers import make_tenant

    ahora = datetime.now(UTC)
    otra = make_tenant(db_session, slug="otra-empresa")
    for i in range(5):
        db_session.add(
            Parada(
                tenant_id=tenant.id, puesto=f"P-{i}", operario_id=user.id, motivo="ajustes",
                inicio=ahora - timedelta(hours=i + 2), fin=ahora - timedelta(hours=i + 1),
            )
        )
    db_session.add(
        Parada(
            tenant_id=otra.id, puesto="AJENA", operario_id=user.id, motivo="ajustes",
            inicio=ahora - timedelta(hours=2), fin=ahora - timedelta(hours=1),
        )
    )
    db_session.commit()

    lista = listado_paradas(db_session, tenant.id, ahora - timedelta(days=1), ahora, limite=3)
    assert [p["puesto"] for p in lista] == ["P-0", "P-1", "P-2"]


def test_endpoint_paradas_del_supervisor(db_session, tenant):
    from app.routers import supervisor as supervisor_router
    from tests.helpers import make_user

    supervisor = make_user(db_session, tenant, email="sup@test.local", role="supervisor")
    operario = make_user(db_session, tenant, email="op@test.local", role="operator")
    ahora = datetime.now(UTC)
    db_session.add(
        Parada(
            tenant_id=tenant.id, puesto="PERF-LAR", operario_id=operario.id, motivo="averia",
            inicio=ahora - timedelta(minutes=50), fin=ahora - timedelta(minutes=20),
        )
    )
    db_session.commit()

    def _gen():
        yield db_session

    app.dependency_overrides[supervisor_router.get_db] = _gen
    try:
        cliente = authed_client_for(db_session, supervisor)
        r = cliente.get("/api/v1/supervisor/paradas?periodo=8semanas")
        assert r.status_code == 200, r.text
        cuerpo = r.json()
        assert cuerpo["total"] == 1 and cuerpo["periodo"] == "8semanas"
        p = cuerpo["paradas"][0]
        assert p["puesto"] == "PERF-LAR" and p["motivo"] == "avería" and p["abierta"] is False
        assert p["inicio"] and p["fin"] and round(p["minutos"]) == 30

        mal = cliente.get("/api/v1/supervisor/paradas?periodo=zzz")
        assert mal.status_code == 400
        prohibido = authed_client_for(db_session, operario).get("/api/v1/supervisor/paradas")
        assert prohibido.status_code == 403
    finally:
        app.dependency_overrides.clear()
