"""Seguimiento de la orden para el supervisor (T-211): quién hizo qué, cuándo y en qué
turno, sin rastros del simulador, y buscador que llega a cualquier orden."""

from datetime import UTC, datetime, timedelta

import pytest

from app.main import app
from app.models import Incidencia, MaterialConsumo, Order, Parada, ProductionLog
from app.routers import incidencias as incidencias_router
from app.routers import orders as orders_router
from app.services import traceability
from app.services.ficha_orden import ficha_orden
from app.services.incidencias import crear_incidencia
from app.services.textos_demo import sin_marca_demo
from tests.helpers import (
    authed_client,
    make_material,
    make_order,
    make_order_line,
    make_stock_item,
    make_tenant,
    make_user,
)

# 12:00 en planta (Madrid, invierno): turno A
MANANA = datetime(2026, 11, 10, 11, 0, tzinfo=UTC)
TARDE = MANANA + timedelta(hours=4)


@pytest.fixture()
def ana(db_session, tenant):
    u = make_user(db_session, tenant, email="ana@test.local", role="operator")
    u.name = "Ana Peñalver"
    db_session.commit()
    return u


@pytest.fixture()
def luis(db_session, tenant):
    u = make_user(db_session, tenant, email="luis@test.local", role="operator")
    u.name = "Luis Romero"
    db_session.commit()
    return u


def _produce(db, tenant, user, orden, linea, ts, piezas, bobina="CH-101126-01"):
    traceability.log_event(
        db, tenant_id=tenant.id, order_id=orden.id, line_id=linea.id, operator_id=user.id,
        action="produce", quantity=piezas, timestamp=ts,
        metadata={
            "activeCoilCode": bobina, "consumedAmount": 1234.5, "consumedMaterial": "kg",
            "observaciones": "simulador demo",
        },
    )


@pytest.fixture()
def orden(db_session, tenant, ana, luis):
    o = make_order(db_session, tenant, numero="OP-REC")
    corte = make_order_line(db_session, o, workstation="PLE-1", total_quantity=20)
    pintura = make_order_line(
        db_session, o, workstation="PIN-1", total_quantity=20, linea_numero=2
    )
    _produce(db_session, tenant, ana, o, corte, MANANA, 5)
    _produce(db_session, tenant, ana, o, corte, MANANA + timedelta(minutes=30), 5)
    _produce(db_session, tenant, luis, o, corte, TARDE, 10)
    _produce(db_session, tenant, luis, o, pintura, TARDE + timedelta(minutes=30), 10)
    _produce(db_session, tenant, luis, o, pintura, TARDE + timedelta(minutes=90), 10)
    db_session.commit()
    return o


@pytest.fixture()
def cliente(db_session, tenant):
    def _db():
        yield db_session

    app.dependency_overrides[orders_router.get_db] = _db
    app.dependency_overrides[incidencias_router.get_db] = _db
    yield authed_client(db_session, tenant, role="supervisor")
    app.dependency_overrides.clear()


def test_el_recorrido_dice_quien_en_que_turno_y_cuanto_en_cada_puesto(
    db_session, tenant, orden
):
    pasos = ficha_orden(db_session, tenant.id, orden.id)["recorrido"]

    assert [p["puesto"] for p in pasos] == ["PLE-1", "PIN-1"]
    corte = [(s["operario"], s["turno"], s["piezas"]) for s in pasos[0]["sesiones"]]
    assert corte == [("Ana Peñalver", "A", 10), ("Luis Romero", "B", 10)]
    assert pasos[0]["sesiones"][0]["minutos"] == 30
    assert len(pasos[0]["sesiones"][0]["eventos"]) == 2


def test_cada_evento_lleva_puesto_y_turno_y_no_nombra_al_simulador(db_session, tenant, orden):
    ficha = ficha_orden(db_session, tenant.id, orden.id)

    producciones = [e for e in ficha["linea_tiempo"] if e["categoria"] == "produccion"]
    assert {(e["puesto"], e["turno"]) for e in producciones} == {
        ("PLE-1", "A"), ("PLE-1", "B"), ("PIN-1", "B"),
    }
    assert "simulador" not in str(ficha).lower()
    assert "1.234,5 kg consumidos" in producciones[0]["detalle"]
    # El registro no se ha tocado: la marca sigue guardada
    assert db_session.query(ProductionLog).first().metadata_["observaciones"] == "simulador demo"


def test_la_parada_sin_orden_cuenta_si_pillo_al_puesto_trabajando_en_ella(
    db_session, tenant, orden, luis
):
    def parada(inicio):
        return Parada(
            tenant_id=tenant.id, puesto="PIN-1", operario_id=luis.id, motivo="cambio_modelo",
            inicio=inicio, fin=inicio + timedelta(minutes=20),
        )

    from app.models import Workstation

    db_session.add(Workstation(tenant_id=tenant.id, code="PIN-1", name="Pintura"))
    db_session.add_all(
        [parada(TARDE + timedelta(minutes=50)), parada(TARDE + timedelta(hours=9))]
    )
    db_session.commit()

    ficha = ficha_orden(db_session, tenant.id, orden.id)

    assert ficha["resumen"]["paradas_minutos"] == 20
    assert len([e for e in ficha["linea_tiempo"] if e["categoria"] == "parada"]) == 1


def test_la_incidencia_va_a_la_orden_que_se_trabaja_no_a_la_ultima_creada(
    db_session, tenant, orden, luis
):
    en_cola = make_order(db_session, tenant, numero="OP-COLA")
    en_cola.created_at = orden.created_at + timedelta(hours=1)
    make_order_line(db_session, en_cola, workstation="PIN-1")
    db_session.commit()

    inc = crear_incidencia(
        db_session, tenant_id=tenant.id, operario_id=luis.id, linea_id="PIN-1",
        descripcion="Boquilla atascada", tipo="maquina",
    )

    assert inc.order_id == orden.id


def test_crear_una_orden_guarda_quien_la_creo(db_session, tenant, cliente):
    r = cliente.post(
        "/api/v1/orders", json={"lines": [{"workstation_id": "PLE-1", "total_quantity": 5}]}
    )
    if r.status_code == 400:  # el puesto tiene que existir
        from app.models import Workstation

        db_session.add(Workstation(tenant_id=tenant.id, code="PLE-1", name="Plegadora"))
        db_session.commit()
        r = cliente.post(
            "/api/v1/orders", json={"lines": [{"workstation_id": "PLE-1", "total_quantity": 5}]}
        )
    assert r.status_code == 201, r.text
    creada = db_session.query(Order).filter(Order.numero == r.json()["numero"]).one()
    assert creada.creada_por_user_id is not None
    ficha = ficha_orden(db_session, tenant.id, creada.id)
    evento = next(e for e in ficha["linea_tiempo"] if e["titulo"] == "Orden creada")
    assert evento["quien"]


@pytest.mark.parametrize(
    "texto", ["op-antigua", "logistica", "CH-ANT", "lote-ant", "penalver", "plegadora", "ple-1"]
)
def test_el_buscador_llega_a_una_orden_fuera_de_las_ultimas_50(
    db_session, tenant, ana, cliente, texto
):
    from app.models import Workstation

    db_session.add(Workstation(tenant_id=tenant.id, code="PLE-1", name="Plegadora"))
    material = make_material(db_session, tenant)
    antigua = make_order(db_session, tenant, numero="OP-ANTIGUA")
    antigua.cliente = "Logística y Montajes"
    antigua.created_at = MANANA - timedelta(days=60)
    linea = make_order_line(db_session, antigua, workstation="PLE-1", material=material)
    bobina = make_stock_item(
        db_session, tenant, material, cantidad=500, lote="LOTE-ANT", coil_id="CH-ANT-01"
    )
    db_session.add(
        MaterialConsumo(
            tenant_id=tenant.id, order_id=antigua.id, order_line_id=linea.id,
            workstation_id="PLE-1", material_id=material.id, stock_item_id=bobina.id,
            lote="LOTE-ANT", consumed_quantity=1, unit="kg", produced_quantity=1,
            kg_por_pieza=1, calculation_method="density_formula", cost_per_unit=1, total_cost=1,
        )
    )
    _produce(db_session, tenant, ana, antigua, linea, MANANA, 1)
    db_session.add_all(
        Order(tenant_id=tenant.id, numero=f"OP-{n:03d}", estado="active") for n in range(55)
    )
    db_session.commit()

    ultimas = [o["numero"] for o in cliente.get("/api/v1/orders").json()]
    assert len(ultimas) == 50 and "OP-ANTIGUA" not in ultimas

    encontradas = cliente.get("/api/v1/orders", params={"q": texto}).json()
    assert [o["numero"] for o in encontradas] == ["OP-ANTIGUA"]


def test_el_buscador_no_ensena_ordenes_de_otra_empresa_ni_trata_el_porcentaje_como_comodin(
    db_session, tenant, orden, cliente
):
    otra = make_tenant(db_session, name="Otra", slug="otra")
    make_order(db_session, otra, numero="OP-REC-AJENA")

    assert [o["numero"] for o in cliente.get("/api/v1/orders?q=op-rec").json()] == ["OP-REC"]
    assert cliente.get("/api/v1/orders", params={"q": "%"}).json() == []


def test_guardar_la_cabecera_no_borra_la_marca_que_usa_el_simulador(
    db_session, tenant, orden, cliente
):
    orden.notas = "Orden generada por el simulador (demo): plazo apurado."
    db_session.commit()

    assert cliente.get(f"/api/v1/orders/{orden.id}").json()["notas"] == "Plazo apurado."
    r = cliente.put(
        f"/api/v1/orders/{orden.id}", json={"cliente": "Nuevo", "notas": "Plazo apurado."}
    )
    assert r.status_code == 200, r.text
    db_session.refresh(orden)
    assert orden.cliente == "Nuevo"
    assert orden.notas.startswith("Orden generada por el simulador")


def test_la_incidencia_antigua_se_ensena_sin_la_marca(db_session, tenant, luis, cliente):
    db_session.add(
        Incidencia(
            tenant_id=tenant.id, puesto="PIN-1", operario_id=luis.id, descripcion="Fuga",
            tipo="maquina", estado="resuelta",
            resolucion_descripcion="Resuelta en planta (simulador demo).",
        )
    )
    db_session.commit()
    r = cliente.get("/api/v1/incidencias").json()
    assert r["incidencias"][0]["resolucion_descripcion"] == "Resuelta en planta."


@pytest.mark.parametrize(
    ("texto", "visible"),
    [
        (None, None),
        ("simulador demo", None),
        ("Orden generada por el simulador (demo).", None),
        ("Cliente pide entrega por la tarde", "Cliente pide entrega por la tarde"),
        ("Orden del catalogo de estanterias (demo).", "Orden del catalogo de estanterias."),
    ],
)
def test_sin_marca_demo(texto, visible):
    assert sin_marca_demo(texto) == visible


@pytest.mark.parametrize("semilla", [1, 5, 9])
def test_al_rellenar_un_hueco_la_orden_se_crea_antes_de_trabajarla(
    db_session, monkeypatch, semilla
):
    """La demo duerme y luego recupera horas: una orden no puede nacer después de su trabajo."""
    import random

    from app.services import simulador
    from app.services.seed_demo import buscar_tenant_demo, seed_demo
    from app.services.seed_estanterias import seed_estanterias
    from app.services.shifts import TZ_PLANTA

    monkeypatch.setattr(simulador, "_ultimo_relleno", None)
    seed_demo(db_session)
    seed_estanterias(db_session)
    seed_estanterias(db_session)
    ahora = datetime(2030, 1, 15, 12, tzinfo=TZ_PLANTA)
    simulador.rellenar_hueco(db_session, ahora, random.Random(semilla))

    tenant = buscar_tenant_demo(db_session)
    lanzadas = db_session.query(Order).filter(
        Order.tenant_id == tenant.id, Order.notas.like("Orden generada por el simulador%")
    ).all()
    revisadas = 0
    for o in lanzadas:
        eventos = ficha_orden(db_session, tenant.id, o.id)["linea_tiempo"]
        if len(eventos) > 1:
            assert eventos[-1]["titulo"] == "Orden creada", o.numero
            assert eventos[-1]["quien"] == "Ramón Gil Tormo"
            revisadas += 1
    assert revisadas > 5
