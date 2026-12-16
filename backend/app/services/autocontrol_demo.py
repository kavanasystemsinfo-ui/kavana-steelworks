"""Autocontroles de calidad del simulador de la demo (T-191).

Como en planta (hoja de controles de Jorge): el operario mide la pieza en los
primeros 15 min de entrar al puesto y después cada 2 h, más o menos. Cada control
mide varias cotas de la pieza (largo, frente, lateral, aleta, paso de taladros...)
más el espesor y el ancho de la chapa y unos controles de bien/mal.

Cada cota la mide el puesto que la crea: el que forma la pieza desde la bobina
(primer paso de la orden) mide largo, espesor, ancho y cotas del perfil; la
punzonadora, el paso de taladros y las ranuras; la plegadora, el ángulo; soldadura,
la soldadura; ensamble y terminación, el montaje y el acabado.

Valores: casi siempre la nominal o una o dos décimas arriba o abajo, con la
resolución de cada herramienta, y una deriva pequeña por puesto y turno (desgaste,
reglaje). Muy de vez en cuando una cota sale fuera de tolerancia: el control queda
rechazado, el operario ajusta la máquina y repite el control, que sale bien.
"""

import random
from datetime import UTC, datetime, timedelta
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.quality import ManufacturingModel, QualityPlanCheck, QualityRecord

FORMA = "forma"  # el puesto del primer paso de la orden (el que transforma la bobina)

# (nombre, tipo, herramienta, nominal, tolerancia ±, crítico, quién lo mide)
COTAS_DEMO: dict[str, list[tuple]] = {
    "MONTANTE-P50": [
        ("Ancho de fleje", "numeric", "Calibre", "265", "0.5", True, FORMA),
        ("Cota A · frente", "numeric", "Calibre", "135", "0.5", True, FORMA),
        ("Cota B · lateral", "numeric", "Calibre", "50", "0.5", True, FORMA),
        ("Cota C · aleta", "numeric", "Calibre", "22", "0.3", True, FORMA),
        ("Fisuras / rebaba", "visual", None, None, None, True, FORMA),
        ("Cota D · paso de taladros", "numeric", "Calibre", "50", "0.2", True, "PU-80"),
        ("Ranuras punzonadas", "pass_fail", "Galga patron", None, None, True, "PU-80"),
        ("Ángulo de plegado", "numeric", "Goniometro", "90", "0.5", True, "PL-220"),
        ("Montaje en bastidor", "pass_fail", "Bastidor patron", None, None, True, "AR-1"),
    ],
    "LARGUERO-E27": [
        ("Ancho de fleje", "numeric", "Calibre", "265", "0.5", True, FORMA),
        ("Cota A · canto", "numeric", "Calibre", "135", "0.5", True, FORMA),
        ("Cota B · ala", "numeric", "Calibre", "45", "0.5", True, FORMA),
        ("Fisuras / rebaba", "visual", None, None, None, True, FORMA),
        ("Ángulo de plegado", "numeric", "Goniometro", "90", "0.5", True, "PL-220"),
        ("Soldadura del conector", "visual", None, None, None, True, "RB-1"),
        ("Montaje en bastidor", "pass_fail", "Bastidor patron", None, None, True, "ES-2"),
    ],
    "VIGA-SIGMA": [
        ("Cota A · desarrollo", "numeric", "Calibre", "400", "0.5", True, FORMA),
        ("Fisuras / rebaba", "visual", None, None, None, True, FORMA),
        ("Cota D · paso de taladros", "numeric", "Calibre", "75", "0.2", True, "PU-80"),
        ("Perforaciones", "pass_fail", "Galga patron", None, None, True, "PU-80"),
        ("Cota B · alma", "numeric", "Calibre", "200", "1", True, "PL-220"),
        ("Cota C · ala", "numeric", "Calibre", "70", "0.5", True, "PL-220"),
        ("Soldadura de cartelas", "visual", None, None, None, True, "RB-1"),
    ],
    "COLUMNA-CNT": [
        ("Cota A · alma", "numeric", "Calibre", "100", "0.5", True, FORMA),
        ("Cota B · ala", "numeric", "Calibre", "50", "0.5", True, FORMA),
        ("Fisuras / rebaba", "visual", None, None, None, True, FORMA),
        ("Soldadura de la base", "visual", None, None, None, True, "RB-1"),
        ("Acabado superficial", "visual", None, None, None, False, "ES-2"),
    ],
    # Planta de estanterías (T-192): cotas de la hoja validada el 15-12
    "PUN-80": [
        ("Le · largo total", "numeric", "Cinta metrica", "3000", "2", True, FORMA),
        ("A · frente", "numeric", "Calibre", "80", "0.5", True, FORMA),
        ("B · lateral", "numeric", "Calibre", "70", "0.5", True, FORMA),
        ("C · aleta", "numeric", "Calibre", "22", "0.3", True, FORMA),
        ("D · paso de taladros", "numeric", "Calibre", "50", "0.2", True, FORMA),
        ("Espesor", "numeric", "Micrometro", "2", "0.1", True, FORMA),
        ("Ancho de fleje", "numeric", "Calibre", "300", "0.5", True, FORMA),
        ("Flecha (rectitud)", "numeric", "Regla y galga", "0", "3", True, FORMA),
        ("Fisuras / rebaba", "visual", None, None, None, True, FORMA),
        ("Espesor de pintura", "numeric", "Medidor de capa", "70", "15", False, "PIN-1"),
        ("Adherencia de pintura", "pass_fail", "Cuadriculado", None, None, False, "PIN-1"),
    ],
    "PUN-50": [
        ("Le · largo total", "numeric", "Cinta metrica", "2000", "2", True, FORMA),
        ("A · frente", "numeric", "Calibre", "50", "0.5", True, FORMA),
        ("B · lateral", "numeric", "Calibre", "30", "0.5", True, FORMA),
        ("C · aleta", "numeric", "Calibre", "15", "0.3", True, FORMA),
        ("D · paso de taladros", "numeric", "Calibre", "50", "0.2", True, FORMA),
        ("Espesor", "numeric", "Micrometro", "1.5", "0.1", True, FORMA),
        ("Fisuras / rebaba", "visual", None, None, None, True, FORMA),
    ],
    "LAR-120": [
        ("Le · largo total", "numeric", "Cinta metrica", "2700", "1.5", True, FORMA),
        ("A · alto del cajón", "numeric", "Calibre", "120", "0.5", True, FORMA),
        ("B · ancho del cajón", "numeric", "Calibre", "50", "0.5", True, FORMA),
        ("Cierre del cajón", "visual", None, None, None, True, FORMA),
        ("Espesor", "numeric", "Micrometro", "1.5", "0.1", True, FORMA),
        ("Ancho de fleje", "numeric", "Calibre", "360", "0.5", True, FORMA),
        ("Fisuras / rebaba", "visual", None, None, None, True, FORMA),
        ("Le · entre ejes de conectores", "numeric", "Cinta metrica", "2700", "2", True, "ROB-1"),
        ("Escuadra del conector", "numeric", "Goniometro", "90", "0.5", True, "ROB-1"),
        ("Cordón de soldadura", "visual", None, None, None, True, "ROB-1"),
        ("Enganche en puntal patrón", "pass_fail", "Puntal patron", None, None, True, "ROB-1"),
        ("Espesor de pintura", "numeric", "Medidor de capa", "70", "15", False, "PIN-1"),
    ],
    "TRA-H": [
        ("Le · largo total", "numeric", "Cinta metrica", "1000", "1", True, FORMA),
        ("A · alma", "numeric", "Calibre", "50", "0.5", True, FORMA),
        ("B · ala", "numeric", "Calibre", "25", "0.5", True, FORMA),
        ("D · entre taladros extremos", "numeric", "Calibre", "970", "0.5", True, FORMA),
        ("Espesor", "numeric", "Micrometro", "1.5", "0.1", True, FORMA),
    ],
    "TRA-D": [
        ("Le · largo total", "numeric", "Cinta metrica", "1250", "1", True, FORMA),
        ("D · entre taladros extremos", "numeric", "Calibre", "1220", "0.5", True, FORMA),
        ("Espesor", "numeric", "Micrometro", "1.5", "0.1", True, FORMA),
    ],
    "PIE-B": [
        ("Le · largo", "numeric", "Calibre", "200", "0.5", True, FORMA),
        ("A · ancho", "numeric", "Calibre", "150", "0.5", True, FORMA),
        ("Ø taladro de anclaje", "numeric", "Calibre", "14", "0.2", True, FORMA),
        ("Espesor", "numeric", "Micrometro", "3", "0.15", True, FORMA),
        ("Ángulo de plegado", "numeric", "Goniometro", "90", "1", True, FORMA),
    ],
    "BAS-1100": [
        ("Fondo exterior", "numeric", "Cinta metrica", "1100", "2", True, "MON-1"),
        ("Altura", "numeric", "Cinta metrica", "3000", "2", True, "MON-1"),
        ("Diferencia de diagonales", "numeric", "Cinta metrica", "0", "3", True, "MON-1"),
        ("Par de apriete", "pass_fail", "Llave dinamometrica", None, None, True, "MON-1"),
    ],
    "EST-1000": [
        # No llamarlo «longitud»: el largo de la orden (chapa desarrollada) pisaría
        # el nominal
        ("Frente", "numeric", "Cinta metrica", "1000", "1", True, FORMA),
        ("Fondo", "numeric", "Cinta metrica", "500", "1", True, FORMA),
        ("Altura del faldón", "numeric", "Calibre", "40", "0.5", True, FORMA),
        ("Diferencia de diagonales", "numeric", "Cinta metrica", "0", "2", True, FORMA),
        ("Espesor", "numeric", "Micrometro", "0.8", "0.05", True, FORMA),
        ("Planitud", "pass_fail", "Regla", None, None, False, FORMA),
    ],
}

# Lo que ya traían los planes de la demo: también lo mide el puesto que forma la pieza,
# salvo los controles que dependen de un paso concreto
PUESTO_CONTROL_EXISTENTE = {
    "Ranuras punzonadas": "PU-80",
    "Perforaciones testa": "PU-80",
    "Verticalidad": "AR-1",
    "Acabado superficial": "ES-2",
    "Estampado visual": "ES-2",
    "Perfilado": "PL-220",
}

PRIMER_CONTROL_MIN = (5, 15)  # al entrar al puesto
INTERVALO_MIN = (105, 135)  # cada 2 h, más o menos
REPETICION_MIN = (8, 20)  # tras ajustar la máquina
PROB_FUERA_DE_TOLERANCIA = 0.03  # por control
PROB_NOK = 0.01  # por control de bien/mal

RESOLUCION = {
    "Cinta metrica": Decimal("1"),
    "Micrometro": Decimal("0.01"),
    "Goniometro": Decimal("0.5"),
    "Medidor de capa": Decimal("1"),
}
RESOLUCION_DEFECTO = Decimal("0.1")  # calibre


def asegurar_planes_cotas(db: Session, tenant_id) -> int:
    """Completa los planes de control de la demo con las cotas de COTAS_DEMO.

    Solo añade, nunca borra ni cambia lo que hay. Si el plan ya tiene alguna de las
    cotas nuevas (ya se completó o el supervisor lo ha tocado), no se toca.
    """
    añadidas = 0
    for code, cotas in COTAS_DEMO.items():
        modelo = db.scalar(
            select(ManufacturingModel).where(
                ManufacturingModel.tenant_id == tenant_id, ManufacturingModel.code == code
            )
        )
        if modelo is None:
            continue
        nombres = {c.name for c in modelo.quality_plan}
        nuevas = [c for c in cotas if c[0] not in nombres]
        if len(nuevas) < len(cotas):
            continue
        posicion = max((c.position for c in modelo.quality_plan), default=0)
        for nombre, tipo, herramienta, nominal, tol, critico, _ in nuevas:
            posicion += 1
            modelo.quality_plan.append(
                QualityPlanCheck(
                    position=posicion,
                    name=nombre,
                    tipo=tipo,
                    tool_id=herramienta,
                    nominal_value=Decimal(nominal) if nominal else None,
                    tolerance_plus=Decimal(tol) if tol else None,
                    tolerance_minus=Decimal(tol) if tol else None,
                    is_critical=critico,
                )
            )
            añadidas += 1
    db.flush()
    return añadidas


def _quien_mide(modelo_code: str, nombre: str) -> str:
    for cota in COTAS_DEMO.get(modelo_code, []):
        if cota[0] == nombre:
            return cota[6]
    return PUESTO_CONTROL_EXISTENTE.get(nombre, FORMA)


def checks_del_puesto(modelo: ManufacturingModel, puesto: str, puestos_orden: list[str]) -> list:
    """Controles del plan que mide `puesto` en una orden que pasa por `puestos_orden`
    (en orden de fabricación). El primer paso mide lo que forma la pieza; un control de
    un puesto por el que no pasa la orden lo hace el último paso (inspección final)."""

    def quien(nombre: str) -> str:
        destino = _quien_mide(modelo.code, nombre)
        if destino == FORMA:
            return puestos_orden[0]
        return destino if destino in puestos_orden else puestos_orden[-1]

    return [c for c in modelo.quality_plan if quien(c.name) == puesto]


def deriva(puesto: str, inicio_turno: datetime) -> float:
    """Desviación sistemática del puesto en el turno (reglaje y desgaste), en fracción
    de la tolerancia: la misma dentro de un turno, distinta entre turnos."""
    semilla = f"{puesto}-{inicio_turno.astimezone(UTC):%Y%m%d%H}"
    return random.Random(semilla).uniform(-0.25, 0.25)


def mediciones(
    checks: list,
    rng: random.Random,
    deriva: float,
    nominal_largo: Decimal | None,
    modo: str = "normal",
) -> tuple[list[dict], str | None]:
    """Valores de un control. Devuelve (mediciones, cota fuera de tolerancia o None).

    modo: "normal" (algún bien/mal puede salir NOK), "fuera" (una cota numérica sale
    fuera de tolerancia) o "limpio" (todo bien: control repetido tras ajustar)."""
    numericos = [c for c in checks if c.tipo == "numeric" and c.nominal_value is not None]
    fuera = rng.choice(numericos).name if modo == "fuera" and numericos else None
    resultado = []
    for c in checks:
        if c.tipo != "numeric" or c.nominal_value is None:
            ok = modo != "normal" or rng.random() >= PROB_NOK
            resultado.append({"check_name": c.name, "value_entered": "OK" if ok else "NOK"})
            continue
        nominal = c.nominal_value
        if nominal_largo is not None and "largo" in c.name.lower():
            nominal = nominal_largo
        tol = float(c.tolerance_plus or 0) or float(nominal) * 0.001
        paso = RESOLUCION.get(c.tool_id or "", RESOLUCION_DEFECTO)
        if c.name == fuera:
            exceso = float(paso) * rng.randint(1, 3)
            desvio = (tol + exceso) * rng.choice((-1, 1))
        else:
            desvio = rng.gauss(deriva * tol, tol / 4)
            desvio = max(min(desvio, tol * 0.9), -tol * 0.9)
        valor = (Decimal(str(float(nominal) + desvio)) / paso).quantize(Decimal("1")) * paso
        if c.name != fuera:  # el redondeo no puede sacar de tolerancia una medida buena
            valor = max(min(valor, nominal + Decimal(str(tol))), nominal - Decimal(str(tol)))
        if nominal == 0:  # flecha o diferencia de diagonales: nunca negativa
            valor = abs(valor)
        resultado.append({"check_name": c.name, "value_entered": float(valor)})
    return resultado, fuera


def ultimos_controles(db: Session, tenant_id, desde: datetime) -> dict[str, datetime]:
    filas = db.execute(
        select(QualityRecord.workstation_id, func.max(QualityRecord.created_at))
        .where(QualityRecord.tenant_id == tenant_id, QualityRecord.created_at >= desde)
        .group_by(QualityRecord.workstation_id)
    ).all()
    return {puesto: (ts if ts.tzinfo else ts.replace(tzinfo=UTC)) for puesto, ts in filas}


def toca_control(
    ultimo: datetime | None, inicio_turno: datetime, rng: random.Random
) -> datetime:
    """Cuándo toca el siguiente control del puesto."""
    if ultimo is None or ultimo < inicio_turno:
        return inicio_turno + timedelta(minutes=rng.randint(*PRIMER_CONTROL_MIN))
    return ultimo + timedelta(minutes=rng.randint(*INTERVALO_MIN))
