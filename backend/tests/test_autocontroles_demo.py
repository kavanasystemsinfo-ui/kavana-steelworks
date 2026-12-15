"""T-191: el simulador hace autocontroles como en planta (hoja de controles de Jorge):
en los primeros 15 min del turno y luego cada 2 h, con varias cotas por pieza y cada
cota medida por el puesto que la crea."""

import random
from datetime import UTC, datetime, timedelta
from decimal import Decimal

from sqlalchemy import select

from app.models import Workstation
from app.models.quality import ManufacturingModel, QualityPlanCheck, QualityRecord
from app.services import autocontrol_demo as ac
from app.services.quality import evaluar_inspeccion
from app.services.simulador import _autocontroles, _inicio_turno
from tests.helpers import make_order, make_order_line

# Martes 15-12-2026, turno B (14:00 en planta = 13:00 UTC)
INICIO_B = datetime(2026, 12, 15, 13, 0, tzinfo=UTC)


def _puntal(db, tenant):
    modelo = ManufacturingModel(tenant_id=tenant.id, code="MONTANTE-P50", name="Puntal 135x1,8")
    db.add(modelo)
    db.flush()
    for pos, (nombre, tipo, herr, nom, tol) in enumerate(
        [
            ("Largo Total", "numeric", "Cinta metrica", "3000", "2"),
            ("Espesor", "numeric", "Micrometro", "1.8", "0.1"),
            ("Acabado superficial", "visual", None, None, None),
        ],
        start=1,
    ):
        db.add(
            QualityPlanCheck(
                manufacturing_model_id=modelo.id, position=pos, name=nombre, tipo=tipo,
                tool_id=herr, nominal_value=Decimal(nom) if nom else None,
                tolerance_plus=Decimal(tol) if tol else None,
                tolerance_minus=Decimal(tol) if tol else None, is_critical=True,
            )
        )
    db.commit()
    db.refresh(modelo)
    return modelo


def test_los_planes_se_completan_una_vez_y_sin_borrar_nada(db_session, tenant):
    modelo = _puntal(db_session, tenant)

    añadidas = ac.asegurar_planes_cotas(db_session, tenant.id)
    db_session.commit()
    db_session.refresh(modelo)

    nombres = [c.name for c in modelo.quality_plan]
    assert añadidas == len(ac.COTAS_DEMO["MONTANTE-P50"])
    assert nombres[:3] == ["Largo Total", "Espesor", "Acabado superficial"]
    assert {"Cota A · frente", "Cota C · aleta", "Montaje en bastidor"} <= set(nombres)
    # Segunda vez (o con el plan ya tocado): no añade nada
    assert ac.asegurar_planes_cotas(db_session, tenant.id) == 0


def test_cada_cota_la_mide_el_puesto_que_la_crea(db_session, tenant):
    modelo = _puntal(db_session, tenant)
    ac.asegurar_planes_cotas(db_session, tenant.id)
    db_session.commit()
    db_session.refresh(modelo)

    def nombres(puesto):
        pasos = ["P-313", "PU-80", "PL-220", "AR-1"]
        return {c.name for c in ac.checks_del_puesto(modelo, puesto, pasos)}

    forma = nombres("P-313")
    assert {"Largo Total", "Espesor", "Ancho de fleje", "Cota A · frente", "Cota B · lateral",
            "Cota C · aleta", "Fisuras / rebaba"} == forma
    assert nombres("PU-80") == {"Cota D · paso de taladros", "Ranuras punzonadas"}
    assert nombres("PL-220") == {"Ángulo de plegado"}
    assert nombres("AR-1") == {"Montaje en bastidor", "Acabado superficial"}


def test_las_medidas_son_creibles_y_una_fuera_rechaza(db_session, tenant):
    modelo = _puntal(db_session, tenant)
    ac.asegurar_planes_cotas(db_session, tenant.id)
    db_session.commit()
    db_session.refresh(modelo)
    checks = ac.checks_del_puesto(modelo, "P-313", ["P-313", "PU-80"])
    rng = random.Random(7)

    for _ in range(50):
        meds, fuera = ac.mediciones(checks, rng, 0.2, None, "limpio")
        _, estado = evaluar_inspeccion(modelo.quality_plan, meds)
        assert fuera is None and estado == "approved"
        por_nombre = {m["check_name"]: m["value_entered"] for m in meds}
        assert por_nombre["Largo Total"] == int(por_nombre["Largo Total"])  # cinta: al mm
        assert abs(por_nombre["Cota C · aleta"] - 22) <= 0.3

    meds, fuera = ac.mediciones(checks, rng, 0.0, None, "fuera")
    _, estado = evaluar_inspeccion(modelo.quality_plan, meds)
    assert fuera is not None and estado == "rejected"


def test_controles_al_entrar_y_cada_dos_horas(db_session, tenant, user):
    db_session.add(Workstation(tenant_id=tenant.id, code="P-313", name="Perfiladora"))
    modelo = _puntal(db_session, tenant)
    ac.asegurar_planes_cotas(db_session, tenant.id)
    orden = make_order(db_session, tenant, numero="OP-Q1")
    linea = make_order_line(db_session, orden, workstation="P-313", total_quantity=300)
    linea.modelo_id = modelo.id
    linea.meters_per_piece = Decimal("3")
    for n, puesto in enumerate(("PU-80", "PL-220", "AR-1"), start=2):
        make_order_line(db_session, orden, workstation=puesto, linea_numero=n)
    db_session.commit()
    db_session.refresh(orden)
    rng = random.Random(1)
    ac_prob = ac.PROB_FUERA_DE_TOLERANCIA
    ac.PROB_FUERA_DE_TOLERANCIA = 0.0  # este test mira solo la cadencia
    ac_nok = ac.PROB_NOK
    ac.PROB_NOK = 0.0

    def tramo(minuto):
        return _autocontroles(
            db_session, tenant.id, [(linea, orden)], INICIO_B + timedelta(minutes=minuto),
            15, rng, lambda puesto, momento: user,
        )

    try:
        assert _inicio_turno(INICIO_B + timedelta(minutes=15)) == INICIO_B
        hechos = [m for m in range(15, 8 * 60 + 1, 15) if tramo(m)]
    finally:
        ac.PROB_FUERA_DE_TOLERANCIA = ac_prob
        ac.PROB_NOK = ac_nok

    registros = db_session.scalars(
        select(QualityRecord).order_by(QualityRecord.created_at)
    ).all()
    horas = [
        (r.created_at.replace(tzinfo=UTC) - INICIO_B).total_seconds() / 60 for r in registros
    ]
    assert hechos[0] == 15 and 5 <= horas[0] <= 15  # en los primeros 15 min
    huecos = [b - a for a, b in zip(horas, horas[1:], strict=False)]
    assert huecos and all(100 <= h <= 150 for h in huecos), horas  # cada 2 h, más o menos
    assert len(registros) == 4
    assert all(r.overall_status == "approved" for r in registros)
    assert [len(r.measurements) for r in registros] == [7] * 4  # las cotas de la perfiladora
