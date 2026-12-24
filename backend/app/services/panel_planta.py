"""Vista Planta del panel de mando: ¿cómo va la planta y dónde perdemos?

Para el jefe de planta o el CTO: el periodo (hoy, esta semana, últimas 8
semanas) frente a la misma franja del periodo anterior, con datos
registrados y nada supuesto:
- horas trabajadas de cada puesto: piezas / eficiencia de cada evento
  `produce` (la eficiencia la guarda record_production como piezas/hora);
- paradas: incidencias del periodo (cerradas, con su tiempo declarado;
  abiertas, hasta ahora), recortadas a la ventana;
- eficiencia (OEE) = tiempo en marcha × velocidad × calidad:
  tiempo en marcha = horas trabajadas / (trabajadas + paradas),
  velocidad = piezas / (ritmo nominal × horas trabajadas), con el ritmo que el
  puesto tenía en ese momento (services/ritmos),
  calidad = 1 − kg de chatarra / kg de material;
- entregas: órdenes cuya última producción cae en el periodo, a tiempo si fue
  antes de su fecha de entrega.

Un puesto sin ritmo nominal no entra en la velocidad; sin horas registradas
no hay eficiencia y el panel lo dice.
"""

import uuid
from collections import defaultdict
from datetime import UTC, datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import Order, OrderLine, ProductionLog, Tenant, Workstation
from app.services.objetivos import objetivos_tenant
from app.services.panel_turno import _utc, resumen_turno
from app.services.paradas import paradas_en
from app.services.ritmos import ritmo_en, tramos_de_ritmo
from app.services.shifts import TZ_PLANTA

PERIODOS = ("hoy", "semana", "8semanas")
SEMANAS_TENDENCIA = 8


def ventana_periodo(periodo: str, ahora: datetime) -> tuple[datetime, datetime]:
    """Inicio (UTC) del periodo en horario de planta y su fin (ahora)."""
    if periodo not in PERIODOS:
        raise ValueError(f"Periodo no válido: {periodo}")
    local = _utc(ahora).astimezone(TZ_PLANTA)
    dia = local.replace(hour=0, minute=0, second=0, microsecond=0)
    lunes = dia - timedelta(days=dia.weekday())
    inicio = {
        "hoy": dia,
        "semana": lunes,
        "8semanas": lunes - timedelta(weeks=SEMANAS_TENDENCIA - 1),
    }[periodo]
    return inicio.astimezone(UTC), _utc(ahora)


def ventana_anterior(periodo: str, desde: datetime, hasta: datetime) -> tuple[datetime, datetime]:
    """Franja con la que se compara, del mismo largo y en el mismo punto del ciclo.

    - semana: la misma franja de la semana pasada (lunes 00:00 hasta esta hora).
      Antes se tomaban las horas justo anteriores al lunes (el fin de semana) y
      el panel decía «la semana anterior: 13 piezas» con 2.370 fabricadas.
    - hoy: la misma franja del último día laborable (el lunes se compara con
      el viernes, no con el domingo parado).
    - 8semanas: las 8 semanas anteriores.
    """
    if periodo == "semana":
        return desde - timedelta(days=7), hasta - timedelta(days=7)
    if periodo == "hoy":
        dia = desde.astimezone(TZ_PLANTA).weekday()
        atras = timedelta(days={0: 3, 6: 2}.get(dia, 1))
        return desde - atras, hasta - atras
    return desde - (hasta - desde), desde


def _pct(parte: float, total: float) -> float | None:
    return round(parte / total * 100, 1) if total > 0 else None


def _medir(db: Session, tenant_id: uuid.UUID, desde: datetime, hasta: datetime) -> dict:
    """Producción, paradas y eficiencia de una ventana, global y por puesto."""
    activos_ws = db.scalars(
        select(Workstation).where(
            Workstation.tenant_id == tenant_id, Workstation.is_active.is_(True)
        )
    ).all()
    activos = {w.code for w in activos_ws}
    con_ritmo = {w.code: (w, tramos_de_ritmo(w)) for w in activos_ws if w.piezas_hora_nominal}

    def ritmo_de(code: str | None, momento: datetime) -> float:
        """Ritmo nominal del puesto entonces; 0 si no tiene."""
        if code not in con_ritmo:
            return 0.0
        ws, tramos = con_ritmo[code]
        return ritmo_en(ws, momento, tramos) or 0.0

    por_puesto: dict[str, dict] = defaultdict(
        lambda: {
            "piezas": 0.0,
            "horas": 0.0,
            "piezas_medidas": 0.0,
            "nominal": 0.0,  # piezas a ritmo nominal en las horas trabajadas
            "nominal_paradas": 0.0,  # y en las paradas
            "paradas_min": 0.0,
            "paradas_n": 0,
            "kg_material": 0.0,
            "kg_chatarra": 0.0,
        }
    )
    kg_material = 0.0
    kg_chatarra = 0.0
    # Optimizado: solo columnas necesarias
    filas = db.execute(
        select(
            ProductionLog.timestamp,
            ProductionLog.action,
            ProductionLog.quantity,
            # Del JSON solo se leen estas claves (el JSON entero pesaba ~400 B por registro)
            ProductionLog.metadata_["consumedMaterial"].as_string().label("consumo_tipo"),
            ProductionLog.metadata_["consumedAmount"].as_string().label("consumo_cantidad"),
            ProductionLog.metadata_["efficiency"].as_string().label("eficiencia"),
            OrderLine.workstation_id,
        )
        .join(OrderLine, OrderLine.id == ProductionLog.line_id)
        .where(
            ProductionLog.tenant_id == tenant_id,
            ProductionLog.timestamp >= desde,
            ProductionLog.timestamp < hasta,
            ProductionLog.action.in_(("produce", "scrap")),
        )
    ).all()
    for log in filas:
        cantidad = float(log.quantity or 0)
        p = por_puesto[log.workstation_id or "—"]
        if log.action == "scrap":
            kg_chatarra += cantidad
            p["kg_chatarra"] += cantidad
            continue
        if log.consumo_tipo == "kg":
            consumo = float(log.consumo_cantidad or 0)
            kg_material += consumo
            p["kg_material"] += consumo
        p["piezas"] += cantidad
        eficiencia = float(log.eficiencia) if log.eficiencia else 0.0
        if eficiencia:
            horas = cantidad / eficiencia
            p["horas"] += horas
            p["nominal"] += ritmo_de(log.workstation_id, log.timestamp) * horas
            p["piezas_medidas"] += cantidad

    # Incidencias y paradas del operario (avería, ajustes, limpieza...)
    paradas_causa: dict[str, float] = defaultdict(float)
    numero_paradas = 0
    for parada in paradas_en(db, tenant_id, desde, hasta):
        numero_paradas += 1
        paradas_causa[parada["motivo"]] += parada["minutos"]
        por_puesto[parada["puesto"]]["paradas_min"] += parada["minutos"]
        por_puesto[parada["puesto"]]["paradas_n"] += 1
        por_puesto[parada["puesto"]]["nominal_paradas"] += (
            ritmo_de(parada["puesto"], parada["desde"]) * parada["minutos"] / 60
        )

    calidad = 1 - (kg_chatarra / (kg_material + kg_chatarra)) if kg_material + kg_chatarra else 1.0

    def factores(
        horas: float,
        paradas_min: float,
        piezas_medidas: float,
        nominal: float,
        calidad: float = calidad,
    ):
        if horas <= 0:
            return None
        marcha = horas / (horas + paradas_min / 60)
        velocidad = min(piezas_medidas / nominal, 1.0) if nominal > 0 else None
        if velocidad is None:
            return None
        return {
            "oee": round(marcha * velocidad * calidad * 100, 1),
            "disponibilidad": round(marcha * 100, 1),
            "rendimiento": round(velocidad * 100, 1),
            "calidad": round(calidad * 100, 1),
        }

    puestos = []
    detalle = []
    horas_tot = paradas_tot = medidas_tot = nominal_tot = 0.0
    plan = 0.0
    for code in sorted(set(por_puesto) | set(con_ritmo)):
        p = por_puesto[code]
        ritmo = code in con_ritmo
        nominal = p["nominal"]
        # La calidad de un puesto es la suya: su chatarra sobre su material
        kg_p = p["kg_material"] + p["kg_chatarra"]
        calidad_p = 1 - p["kg_chatarra"] / kg_p if kg_p else 1.0
        f = factores(p["horas"], p["paradas_min"], p["piezas_medidas"], nominal, calidad_p)
        plan_p = nominal + p["nominal_paradas"] if ritmo else None
        # Un puesto dado de baja no sale en la comparativa (su producción sí cuenta en la planta)
        if code in activos:
            detalle.append(
                {
                    "puesto": code,
                    "piezas": round(p["piezas"]),
                    "plan": round(plan_p) if plan_p else None,
                    "eficiencia": f,
                    "paradas_min": round(p["paradas_min"]),
                    "paradas_n": p["paradas_n"],
                    "kg_material": round(p["kg_material"], 1),
                    "chatarra_kg": round(p["kg_chatarra"], 1),
                    "chatarra_pct": _pct(p["kg_chatarra"], kg_p),
                }
            )
        if ritmo:
            horas_tot += p["horas"]
            paradas_tot += p["paradas_min"]
            medidas_tot += p["piezas_medidas"]
            nominal_tot += nominal
            plan += plan_p
        if f is not None:
            puestos.append({"puesto": code, **f})
    puestos.sort(key=lambda x: x["oee"])

    piezas = sum(p["piezas"] for p in por_puesto.values())
    minutos_parado = sum(paradas_causa.values())
    return {
        "piezas": round(piezas),
        "plan": round(plan) if plan else None,
        "eficiencia": factores(horas_tot, paradas_tot, medidas_tot, nominal_tot),
        "paradas": {
            "minutos": round(minutos_parado),
            "numero": numero_paradas,
            "media_min": round(minutos_parado / numero_paradas) if numero_paradas else None,
            "por_causa": sorted(
                (
                    {
                        "causa": causa,
                        "minutos": round(m),
                        "pct": _pct(m, minutos_parado),
                    }
                    for causa, m in paradas_causa.items()
                ),
                key=lambda x: x["minutos"],
                reverse=True,
            ),
        },
        "chatarra_pct": _pct(kg_chatarra, kg_material + kg_chatarra),
        "puestos": puestos,
        "detalle_puestos": detalle,
    }


def _entregas(db: Session, tenant_id: uuid.UUID, desde: datetime, hasta: datetime) -> dict:
    """Órdenes terminadas en la ventana (última producción) y cuántas a tiempo."""
    ultimas = db.execute(
        select(Order, func.max(ProductionLog.timestamp))
        .join(ProductionLog, ProductionLog.order_id == Order.id)
        .where(
            Order.tenant_id == tenant_id,
            Order.estado == "completed",
            ProductionLog.action == "produce",
        )
        .group_by(Order.id)
    ).all()
    total = a_tiempo = 0
    tarde = []
    for orden, ultima in ultimas:
        ultima = _utc(ultima)
        if not (desde <= ultima < hasta) or orden.fecha_entrega is None:
            continue
        total += 1
        if ultima <= _utc(orden.fecha_entrega):
            a_tiempo += 1
        else:
            tarde.append(orden.numero)
    return {"total": total, "a_tiempo": a_tiempo, "tarde": tarde}


def _semanas(db: Session, tenant_id: uuid.UUID, ahora: datetime) -> list[dict]:
    """Eficiencia de las últimas 8 semanas (lunes a domingo, horario de planta)."""
    local = _utc(ahora).astimezone(TZ_PLANTA)
    lunes = (local - timedelta(days=local.weekday())).replace(
        hour=0, minute=0, second=0, microsecond=0
    )
    serie = []
    for i in range(SEMANAS_TENDENCIA - 1, -1, -1):
        inicio = lunes - timedelta(weeks=i)
        fin = min(inicio + timedelta(weeks=1), local)
        medida = _medir(db, tenant_id, inicio.astimezone(UTC), fin.astimezone(UTC))
        serie.append(
            {
                "semana": f"S{inicio.isocalendar().week}",
                "oee": medida["eficiencia"]["oee"] if medida["eficiencia"] else None,
            }
        )
    return serie


def resumen_planta(
    db: Session, tenant_id: uuid.UUID, periodo: str, ahora: datetime | None = None
) -> dict:
    ahora = _utc(ahora or datetime.now(UTC))
    desde, hasta = ventana_periodo(periodo, ahora)
    actual = _medir(db, tenant_id, desde, hasta)
    anterior = _medir(db, tenant_id, *ventana_anterior(periodo, desde, hasta))
    entregas = _entregas(db, tenant_id, desde, hasta)

    ordenes = [
        o
        for o in resumen_turno(db, tenant_id, ahora)["ordenes"]
        if o["estado"] in ("retraso", "en_riesgo", "a_tiempo")
    ]

    return {
        "periodo": periodo,
        "desde": desde.isoformat(),
        "hasta": hasta.isoformat(),
        **actual,
        "anterior": {
            "eficiencia": anterior["eficiencia"]["oee"] if anterior["eficiencia"] else None,
            "piezas": anterior["piezas"],
            "paradas_min": anterior["paradas"]["minutos"],
        },
        "entregas": entregas,
        "tendencia": _semanas(db, tenant_id, ahora),
        "ordenes": ordenes,
        "objetivos": objetivos_tenant(db.get(Tenant, tenant_id)),
    }
