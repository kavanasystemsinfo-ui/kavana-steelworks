"""Estándar con fecha: el estimado usa el €/kg congelado en la línea.

Contrato:
- Al crear una línea con material se guarda el €/kg estándar vigente.
- Si al crearla no había precio (> 0), se congela al completarla.
- Cambiar Material.cost_per_unit después no altera estimado ni desviación
  de órdenes ya creadas; las órdenes nuevas sí usan el precio nuevo.
- La migración rellena las líneas existentes con el precio actual.
"""

import importlib.util
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path

import pytest
from sqlalchemy import text

from app.models import Workstation
from app.services.costes import actualizar_costes_orden, costes_por_orden
from app.services.oee_kpis import calcular_kpis
from tests.helpers import make_material, make_order, make_order_line


def _fila(db, tenant, numero):
    return next(f for f in costes_por_orden(db, tenant.id) if f["numero"] == numero)


def _completar_ayer(db, order, line, *, target=100, real_kg=110, real_eur=220):
    line.target_material_qty = Decimal(target)
    line.real_material_qty = Decimal(real_kg)
    line.real_material_cost = Decimal(real_eur)
    line.real_cost = Decimal(real_eur)
    line.estado = "completed"
    order.estado = "completed"
    ayer = datetime.now(UTC) - timedelta(days=1)
    order.updated_at = ayer
    line.updated_at = ayer
    db.commit()


def test_cambiar_precio_hoy_no_altera_desviacion_de_orden_completada_ayer(db_session, tenant):
    material = make_material(db_session, tenant, code="ACERO-FECHA", cost=2.0)
    order = make_order(db_session, tenant, numero="OP-AYER")
    line = make_order_line(db_session, order, material=material)
    _completar_ayer(db_session, order, line)  # 100 kg × 2 €/kg = 200 € estimado
    actualizar_costes_orden(db_session, order)
    db_session.commit()

    antes = _fila(db_session, tenant, "OP-AYER")
    kpis_antes = calcular_kpis(db_session, tenant.id)
    assert antes["estimado_material"] == 200.0
    assert antes["desviacion_material"] == 20.0

    # Hoy el estándar sube a 3 €/kg
    material.cost_per_unit = Decimal("3.00")
    db_session.commit()

    despues = _fila(db_session, tenant, "OP-AYER")
    kpis_despues = calcular_kpis(db_session, tenant.id)
    assert despues["estimado_material"] == 200.0
    assert despues["desviacion_material"] == 20.0
    assert kpis_despues["estimated_cost"] == kpis_antes["estimated_cost"]
    assert kpis_despues["cost_variance"] == kpis_antes["cost_variance"]

    # Recalcular la cabecera tampoco la reescribe
    actualizar_costes_orden(db_session, order)
    db_session.commit()
    db_session.refresh(order)
    assert float(order.estimado_total_cost) == pytest.approx(200.0)


def test_la_linea_guarda_el_precio_vigente_al_crearla(db_session, tenant):
    material = make_material(db_session, tenant, code="ACERO-CREA", cost=2.5)
    order = make_order(db_session, tenant, numero="OP-CREA")
    line = make_order_line(db_session, order, material=material)

    assert line.std_cost_per_unit == Decimal("2.5")


def test_orden_nueva_usa_el_precio_nuevo(db_session, tenant):
    material = make_material(db_session, tenant, code="ACERO-NUEVO", cost=2.0)
    vieja = make_order(db_session, tenant, numero="OP-VIEJA")
    linea_vieja = make_order_line(db_session, vieja, material=material)
    _completar_ayer(db_session, vieja, linea_vieja)

    material.cost_per_unit = Decimal("3.00")
    db_session.commit()

    nueva = make_order(db_session, tenant, numero="OP-NUEVA")
    linea_nueva = make_order_line(db_session, nueva, material=material)
    linea_nueva.target_material_qty = Decimal("100")
    db_session.commit()

    assert _fila(db_session, tenant, "OP-VIEJA")["estimado_material"] == 200.0
    assert _fila(db_session, tenant, "OP-NUEVA")["estimado_material"] == 300.0


def test_sin_precio_al_crear_se_congela_al_completar(db_session, tenant):
    material = make_material(db_session, tenant, code="ACERO-TARDE", cost=0)
    order = make_order(db_session, tenant, numero="OP-TARDE")
    line = make_order_line(db_session, order, material=material)
    assert line.std_cost_per_unit is None

    material.cost_per_unit = Decimal("2.00")  # se configura el precio a mitad
    db_session.commit()
    _completar_ayer(db_session, order, line)
    assert line.std_cost_per_unit == Decimal("2.00")

    material.cost_per_unit = Decimal("5.00")
    db_session.commit()

    fila = _fila(db_session, tenant, "OP-TARDE")
    assert fila["estimado_material"] == 200.0
    assert fila["desviacion_material"] == 20.0


def test_corregir_el_material_toma_el_estandar_del_material_nuevo(db_session, tenant):
    equivocado = make_material(db_session, tenant, code="ACERO-MAL", cost=9.0)
    correcto = make_material(db_session, tenant, code="ACERO-BIEN", cost=2.0)
    order = make_order(db_session, tenant, numero="OP-CORRIGE")
    line = make_order_line(db_session, order, material=equivocado)
    _completar_ayer(db_session, order, line)

    line.material_id = correcto.id
    db_session.commit()

    assert line.std_cost_per_unit == Decimal("2.00")
    assert _fila(db_session, tenant, "OP-CORRIGE")["estimado_material"] == 200.0


def test_chatarra_sin_coste_real_usa_el_estandar_congelado(db_session, tenant):
    material = make_material(db_session, tenant, code="ACERO-SCRAP", cost=2.0)
    order = make_order(db_session, tenant, numero="OP-SCRAP")
    line = make_order_line(db_session, order, material=material)
    line.scrap_material_qty = Decimal("5")
    db_session.commit()

    material.cost_per_unit = Decimal("9.00")
    db_session.commit()

    assert _fila(db_session, tenant, "OP-SCRAP")["scrap_coste"] == 10.0  # 5 kg × 2 €/kg


def test_api_crear_y_completar_orden_congela_el_estandar(db_session, tenant):
    """Camino real: POST /orders con material y transición a completed."""
    from app.main import app
    from app.routers import orders as orders_router
    from tests.helpers import authed_client_for, make_user

    ws = Workstation(tenant_id=tenant.id, code="LINEA-1", name="Puesto", hourly_cost=0)
    db_session.add(ws)
    material = make_material(db_session, tenant, code="ACERO-API", cost=2.0)
    user = make_user(db_session, tenant, email="sup-std@test.local", role="supervisor")

    def _gen():
        yield db_session

    app.dependency_overrides[orders_router.get_db] = _gen
    try:
        client = authed_client_for(db_session, user)
        r = client.post(
            "/api/v1/orders",
            json={
                "estado_inicial": "active",
                "lines": [
                    {
                        "workstation_id": "LINEA-1",
                        "total_quantity": 10,
                        "material_id": str(material.id),
                    }
                ],
            },
        )
        assert r.status_code == 201, r.text
        order_id = r.json()["id"]
        numero = r.json()["numero"]

        import uuid

        from sqlalchemy import select

        from app.models import OrderLine

        line = db_session.scalars(
            select(OrderLine).where(OrderLine.order_id == uuid.UUID(order_id))
        ).one()
        assert line.std_cost_per_unit == Decimal("2.0000")

        line.target_material_qty = Decimal("100")
        line.real_material_qty = Decimal("110")
        line.real_material_cost = Decimal("220")
        line.real_cost = Decimal("220")
        db_session.commit()
        r = client.post(f"/api/v1/orders/{order_id}/transition", json={"to": "completed"})
        assert r.status_code == 200, r.text
    finally:
        app.dependency_overrides.pop(orders_router.get_db, None)

    material.cost_per_unit = Decimal("3.00")
    db_session.commit()

    fila = _fila(db_session, tenant, numero)
    assert fila["estimado_material"] == 200.0
    assert fila["desviacion_material"] == 20.0


def _cargar_migracion():
    ruta = (
        Path(__file__).resolve().parents[1]
        / "alembic"
        / "versions"
        / "a8c4e2f6b9d1_order_lines_std_cost_per_unit.py"
    )
    spec = importlib.util.spec_from_file_location("migracion_std_cost", ruta)
    modulo = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(modulo)
    return modulo


def test_migracion_rellena_lineas_existentes_con_el_precio_actual(db_session, tenant):
    migracion = _cargar_migracion()
    con_precio = make_material(db_session, tenant, code="ACERO-MIG", cost=2.0)
    sin_precio = make_material(db_session, tenant, code="ACERO-MIG0", cost=0)
    order = make_order(db_session, tenant, numero="OP-MIG")
    l1 = make_order_line(db_session, order, material=con_precio, linea_numero=1)
    l2 = make_order_line(db_session, order, material=sin_precio, linea_numero=2)
    l3 = make_order_line(db_session, order, material=None, linea_numero=3)
    # Simula datos anteriores a la columna
    db_session.execute(text("UPDATE order_lines SET std_cost_per_unit = NULL"))
    db_session.commit()

    db_session.execute(text(migracion.RELLENO_SQL))
    db_session.commit()
    for linea in (l1, l2, l3):
        db_session.refresh(linea)

    assert l1.std_cost_per_unit == Decimal("2.0000")
    assert l2.std_cost_per_unit is None
    assert l3.std_cost_per_unit is None
