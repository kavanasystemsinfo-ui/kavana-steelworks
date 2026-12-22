"""T-212: ritmos por puesto con fuentes públicas y cambio de bobina como parada.

De dónde sale cada rango: docs/ritmos-planta-estanterias.md.
"""

import math
import random
from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest
from sqlalchemy import func, select

from app.models import Order, OrderLine, Parada, ProductionLog, StockItem, User, Workstation
from app.services import simulador
from app.services.paradas import listado_paradas, parada_abierta
from app.services.production import DENSIDAD_CALIBRADA_KAVANA_KG_DM3
from app.services.receiving import receive_coil
from app.services.seed_catalogo_planta import MATERIALES_PLANTA, PESO_BOBINA
from app.services.seed_demo import buscar_tenant_demo, seed_demo
from app.services.seed_estanterias import seed_estanterias
from app.services.seed_planta import (
    PUESTOS_PLANTA,
    RECETAS_PLANTA,
    asegurar_planta_realista,
    email_operario,
    turno_de,
)

RITMO = {p[0]: float(p[6]) for p in PUESTOS_PLANTA}
# Lunes 14-12-2026, 06:00 en planta: turno A
INICIO = datetime(2026, 12, 14, 5, 0, tzinfo=UTC)


def _demo(db):
    seed_demo(db)
    seed_estanterias(db)
    seed_estanterias(db)  # segunda pasada: se carga la planta
    return buscar_tenant_demo(db)


def _utc(ts):
    return ts if ts.tzinfo else ts.replace(tzinfo=UTC)


def _simular(db, horas, semilla=4, paso=15):
    rng = random.Random(semilla)
    for n in range(1, horas * 60 // paso + 1):
        simulador.simular_tick(
            db, rng, minutos_tick=paso, ahora=INICIO + timedelta(minutes=paso * n)
        )


def _cambios(db, puesto=None):
    consulta = select(Parada).where(Parada.nota.startswith("Cambio de bobina"))
    if puesto:
        consulta = consulta.where(Parada.puesto == puesto)
    return db.scalars(consulta.order_by(Parada.inicio)).all()


def _piezas(db, puesto):
    return db.scalars(
        select(ProductionLog)
        .join(OrderLine, OrderLine.id == ProductionLog.line_id)
        .where(
            OrderLine.workstation_id == puesto,
            ProductionLog.action == "produce",
            ProductionLog.timestamp >= INICIO,
        )
        .order_by(ProductionLog.timestamp)
    ).all()


# --- Los números cuadran entre sí -------------------------------------------


@pytest.mark.parametrize(
    "puesto, minimo, maximo",
    [("PERF-PUN", 5, 15), ("PERF-LAR", 5, 20), ("PERF-TRA", 3, 22)],
)
def test_la_velocidad_de_cada_perfiladora_esta_en_lo_publicado(puesto, minimo, maximo):
    largos = [float(r[5]) for r in RECETAS_PLANTA if r[7][0] == puesto]
    assert largos
    for largo in largos:
        assert minimo <= RITMO[puesto] * largo / 60 <= maximo


def test_ninguna_bobina_pesa_mas_de_lo_que_cabe_en_el_desbobinador():
    """Mandril de 508 mm y 1.600 mm de diámetro exterior: el peso máximo sale del ancho."""
    seccion_m2 = math.pi / 4 * (1.6**2 - 0.508**2)
    for code, _n, unidad, _c, _m, ancho, _e, peso in MATERIALES_PLANTA:
        if unidad == "kg":
            tope = seccion_m2 * float(ancho) * float(DENSIDAD_CALIBRADA_KAVANA_KG_DM3)
            assert 1000 <= float(peso) <= tope, code


def test_los_puestos_encadenados_estan_equilibrados():
    assert RITMO["ROB-1"] >= RITMO["PERF-LAR"]
    # Pintura recibe todos los largueros y los puntales de 80, y pierde los cambios de color
    parado = 3 * sum(simulador.CAMBIO_COLOR_MIN) / 2 / 480
    assert RITMO["PIN-1"] * (1 - parado) >= RITMO["PERF-LAR"] + RITMO["PERF-PUN"] / 2


# --- El ritmo llega a la base ya sembrada ------------------------------------


def test_el_ritmo_antiguo_se_actualiza_y_el_configurado_no_se_toca(db_session):
    tenant = _demo(db_session)
    puestos = {
        w.code: w
        for w in db_session.scalars(select(Workstation).where(Workstation.tenant_id == tenant.id))
    }
    puestos["PERF-PUN"].piezas_hora_nominal = Decimal("50")  # el de la siembra anterior
    puestos["PERF-LAR"].piezas_hora_nominal = Decimal("95")  # puesto por un admin
    db_session.commit()

    asegurar_planta_realista(db_session, tenant.id)

    assert puestos["PERF-PUN"].piezas_hora_nominal == Decimal("200")
    assert puestos["PERF-LAR"].piezas_hora_nominal == Decimal("95")


def test_las_bobinas_nuevas_llegan_con_el_peso_del_catalogo(db_session):
    """En la base ya sembrada quedan bobinas de 5.000 kg: no marcan las siguientes."""
    tenant = _demo(db_session)
    vieja = db_session.scalar(select(StockItem).where(StockItem.coil_id == "COIL-FL-PUN-20-001"))
    receive_coil(
        db_session, tenant.id, None, material_id=vieja.material_id, lote="ANTES",
        coil_id="ANTES-1", peso=Decimal("5000"),
    )
    nueva = simulador._reponer_bobina(db_session, tenant.id, vieja.material_id, None)
    assert nueva.cantidad_inicial == PESO_BOBINA["FL-PUN-20"]


# --- Cambio de bobina --------------------------------------------------------


def test_cada_cambio_de_bobina_es_una_parada_con_duracion_y_operario(db_session):
    tenant = _demo(db_session)
    _simular(db_session, 16)
    correos = {u.id: u.email for u in db_session.scalars(select(User))}

    for puesto in ("PERF-PUN", "PERF-LAR", "PERF-TRA"):
        cambios = _cambios(db_session, puesto)
        registros = _piezas(db_session, puesto)
        bobinas = [r.metadata_["activeCoilId"] for r in registros]
        saltos = sum(a != b for a, b in zip(bobinas, bobinas[1:], strict=False))
        assert saltos >= 1
        # Uno puede quedar a medias al acabar la simulación
        assert saltos <= len(cambios) <= saltos + 1, puesto
        for p in cambios:
            assert p.motivo == "ajustes" and p.order_id and p.line_id
            assert correos[p.operario_id] == email_operario(puesto, turno_de(_utc(p.inicio)))
            if p.fin is None:
                continue
            assert 10 <= (p.fin - p.inicio).total_seconds() / 60 <= 20
            dentro = [r for r in registros if _utc(p.inicio) < _utc(r.timestamp) < _utc(p.fin)]
            assert dentro == [], puesto

    # El supervisor lo ve en su listado de paradas, con las bobinas que salen y entran
    vistas = listado_paradas(db_session, tenant.id, INICIO, INICIO + timedelta(hours=16))
    assert any(
        v["descripcion"].startswith("Cambio de bobina: sale ")
        and v["minutos"] >= 10
        and v["operario"]
        for v in vistas
    )


def test_bobinas_por_turno_creibles(db_session):
    """Tres turnos: la de puntales gasta entre 2 y 6 bobinas por turno (antes, una)."""
    _demo(db_session)
    _simular(db_session, 24)
    por_turno = len(_cambios(db_session, "PERF-PUN")) / 3
    assert 2 <= por_turno <= 6
    # Y ninguna máquina supera su ritmo nominal
    piezas = float(sum(r.quantity for r in _piezas(db_session, "PERF-PUN")))
    assert piezas <= RITMO["PERF-PUN"] * 24


def test_seguir_con_la_misma_bobina_en_otra_orden_no_es_un_cambio(db_session):
    tenant = _demo(db_session)
    _simular(db_session, 2)
    linea = db_session.scalar(
        select(OrderLine)
        .join(Order, Order.id == OrderLine.order_id)
        .where(
            Order.tenant_id == tenant.id, OrderLine.workstation_id == "PERF-LAR",
            OrderLine.active_coil_id.is_not(None),
        )
    )
    montada = db_session.get(StockItem, linea.active_coil_id)
    otra = db_session.scalar(
        select(StockItem).where(
            StockItem.material_id == montada.material_id, StockItem.id != montada.id
        )
    )
    assert simulador._bobina_que_sale(db_session, tenant.id, "PERF-LAR", montada) is None
    assert simulador._bobina_que_sale(db_session, tenant.id, "PERF-LAR", otra) is montada


@pytest.mark.parametrize("puesto, abierta", [("PERF-PUN", False), ("PERF-LAR", True)])
def test_un_cambio_a_medias_no_tapa_la_pantalla_de_la_visita(db_session, puesto, abierta):
    """La visita entra como el operario de puntales de la mañana: una parada abierta le
    ocuparía la pantalla. En los demás puestos sí queda abierta y el supervisor la ve."""
    tenant = _demo(db_session)
    rng = random.Random(1)
    operario = db_session.scalar(
        select(User).where(User.email == email_operario(puesto, "A"))
    )
    linea = db_session.scalar(select(OrderLine).where(OrderLine.workstation_id == puesto))
    sale, entra = db_session.scalars(select(StockItem).limit(2)).all()

    fin = simulador._parar_por_cambio_de_bobina(
        db_session, tenant.id, linea, sale, entra, INICIO, INICIO + timedelta(minutes=5),
        operario, rng,
    )
    assert (parada_abierta(db_session, operario.id) is not None) == abierta

    # Mientras dura, el puesto está parado; al acabar se cierra a su hora
    def en_curso(minutos):
        ahora = INICIO + timedelta(minutes=minutos)
        return simulador._cambios_de_bobina_en_curso(
            db_session, tenant.id, ahora - timedelta(minutes=5), ahora
        )

    assert en_curso(8) == {puesto: fin}
    en_curso(25)
    assert parada_abierta(db_session, operario.id) is None
    assert _utc(_cambios(db_session, puesto)[0].fin) == fin
    assert db_session.scalar(select(func.count()).select_from(Parada)) == 1
