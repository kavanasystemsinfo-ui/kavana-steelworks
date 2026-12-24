"""Servicio de autocontrol de calidad (spec 04 §3.2): evaluación y registro.

Portado de QualityService.js y QualityController.js del legacy v2:
- límites inclusivos (min <= valor <= max), tolerancias asimétricas
- checks sin medición entrante se omiten (no bloquean el registro)
- approved (todo pasa) / rejected (falla un crítico) / rework (solo no críticos)
- pass_fail/visual: solo `true`, `'pass'` u `'OK'` pasan (spec 04 §5)
- largos dinámicos de la orden: override del nominal a `meters_per_piece * 1000`
  para checks cuyo nombre matchea /largo\\s*total|longitud/i (spec 04 regla 5)

El registro NUNCA bloquea la producción: un resultado `rejected` se persiste
igual y la trazabilidad es best-effort (log_event traga errores).
"""

import math
import re
import uuid
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.quality import ManufacturingModel, QualityMeasurement, QualityRecord
from app.models.user_shift import UserShift
from app.services import traceability
from app.services.demo_context import resolver_operario, resolver_tenant

_PATRON_LARGO = re.compile(r"largo\s*total|longitud", re.IGNORECASE)


def evaluar_numerico(nominal, tol_plus, tol_minus, valor) -> bool:
    """Límites INCLUSIVOS (spec 04 regla 4): un valor en el límite pasa."""
    if isinstance(valor, float):
        # Se compara lo que se tecleó (50.2), no su aproximación binaria, que es
        # un pelo mayor que el límite Decimal y lo rechazaba
        if not math.isfinite(valor):
            return False
        valor = Decimal(str(valor))
    max_limite = nominal + (tol_plus if tol_plus is not None else 0)
    min_limite = nominal - (tol_minus if tol_minus is not None else 0)
    try:
        return min_limite <= valor <= max_limite
    except TypeError:
        return False  # valor no numérico en check numeric: falla (spec 04 §5)


def evaluar_inspeccion(plan, mediciones, context_overrides=None):
    """Evalúa las mediciones contra el plan y devuelve (procesadas, estado).

    `plan` es la lista de QualityPlanCheck del modelo; `mediciones` es la lista
    entrante `[{check_name, value_entered}]`. Los checks sin medición se omiten.
    """
    overrides = context_overrides or {}
    procesadas: list[dict] = []
    todo_pasa = True
    fallo_critico = False

    for check in plan:
        entrada = next(
            (m for m in mediciones if m["check_name"] == check.name), None
        )
        if entrada is None:
            continue  # check sin medición: no bloquea (spec 04 regla 6)

        valor = entrada["value_entered"]
        nominal_efectivo = overrides.get(check.name, {}).get(
            "nominal_value", check.nominal_value
        )

        if check.tipo == "numeric":
            pasa = evaluar_numerico(
                nominal_efectivo, check.tolerance_plus, check.tolerance_minus, valor
            )
        else:  # pass_fail | visual
            pasa = valor is True or valor == "pass" or valor == "OK"

        procesadas.append(
            {
                "check_name": check.name,
                "value_entered": valor,
                "is_passed": pasa,
                "nominal": nominal_efectivo,
                "tol_plus": check.tolerance_plus,
                "tol_minus": check.tolerance_minus,
            }
        )

        if not pasa:
            todo_pasa = False
            if check.is_critical:
                fallo_critico = True

    estado = "approved" if todo_pasa else ("rejected" if fallo_critico else "rework")
    return procesadas, estado


def _resolver_linea(db: Session, order_id, workstation_id):
    """Línea de la orden en el puesto (para largo dinámico y traza)."""
    from app.models import OrderLine

    return db.scalar(
        select(OrderLine).where(
            OrderLine.order_id == order_id,
            OrderLine.workstation_id == workstation_id,
        )
    )


def _resolver_largo_orden(db: Session, order_id, workstation_id) -> Decimal | None:
    """Largo real de la orden en mm (spec 04 regla 5): meters_per_piece * 1000."""
    linea = _resolver_linea(db, order_id, workstation_id)
    if linea is not None and linea.meters_per_piece is not None:
        return Decimal(str(linea.meters_per_piece)) * Decimal("1000")
    return None


def registrar_autocontrol(
    db: Session,
    *,
    tenant_id: uuid.UUID | None,
    operator_id: uuid.UUID | None,
    order_id: uuid.UUID,
    workstation_id: str,
    manufacturing_model_id: uuid.UUID,
    stock_item_id: uuid.UUID | None = None,
    mediciones: list[dict],
    notes: str | None = None,
    momento=None,
) -> QualityRecord:
    """Orquesta el registro de un autocontrol (spec 04 §3.2.3)."""
    if tenant_id is None:
        tenant = resolver_tenant(db)
        if tenant is None:
            raise ValueError("No hay tenant configurado")
        tenant_id = tenant.id
    if operator_id is None:
        operator_id = resolver_operario(db, tenant_id)

    modelo = db.get(ManufacturingModel, manufacturing_model_id)
    if modelo is None or modelo.tenant_id != tenant_id:
        raise ValueError("Plantilla de calidad no encontrada")
    from app.models import Order

    orden = db.get(Order, order_id)
    if orden is None or orden.tenant_id != tenant_id:
        raise ValueError("Orden no encontrada")

    overrides = {}
    largo = _resolver_largo_orden(db, order_id, workstation_id)
    if largo is not None:
        for check in modelo.quality_plan:
            if _PATRON_LARGO.search(check.name):
                overrides[check.name] = {"nominal_value": largo}

    procesadas, estado = evaluar_inspeccion(modelo.quality_plan, mediciones, overrides)

    record = QualityRecord(
        tenant_id=tenant_id,
        order_id=order_id,
        workstation_id=workstation_id,
        operator_id=operator_id,
        stock_item_id=stock_item_id,
        manufacturing_model_id=modelo.id,
        overall_status=estado,
        notes=notes,
    )
    if momento is not None:  # simulador de la demo: control hecho en un instante pasado
        record.created_at = momento
    db.add(record)
    db.flush()

    for m in procesadas:
        db.add(
            QualityMeasurement(
                quality_record_id=record.id,
                check_name=m["check_name"],
                value_entered=m["value_entered"],
                is_passed=m["is_passed"],
                nominal=m["nominal"],
                tol_plus=m["tol_plus"],
                tol_minus=m["tol_minus"],
            )
        )

    # Trazabilidad best-effort (spec 04 §3.1): si el log falla, no rompe el
    # registro de calidad ni la planta. line_id se resuelve de la línea del
    # puesto (ProductionLog.line_id es NOT NULL en el v2; el legacy usaba null).
    linea = _resolver_linea(db, order_id, workstation_id)
    traceability.log_event(
        db,
        tenant_id=tenant_id,
        order_id=order_id,
        line_id=linea.id if linea is not None else None,
        operator_id=operator_id,
        action="quality_check",
        quantity=0,
        timestamp=momento,
        metadata={
            "workstationId": workstation_id,
            "status": estado,
            "manufacturingModel": modelo.name,
            "measurementsCount": len(procesadas),
            "stockItemId": str(stock_item_id) if stock_item_id else None,
        },
    )

    db.commit()
    db.refresh(record)
    return record


# Tope duro de registros por consulta: el panel del supervisor cuenta los de todo el día.
LIMITE_REGISTROS = 200


def listar_registros(
    db: Session, tenant_id: uuid.UUID, order_id: uuid.UUID | None = None, limit: int = 20
) -> list[QualityRecord]:
    """Registros de calidad del tenant, createdAt desc, límite duro (spec 04)."""
    q = db.query(QualityRecord).filter(QualityRecord.tenant_id == tenant_id)
    if order_id is not None:
        q = q.filter(QualityRecord.order_id == order_id)
    tope = min(max(limit, 1), LIMITE_REGISTROS)
    return q.order_by(QualityRecord.created_at.desc()).limit(tope).all()


def listar_modelos(db: Session, tenant_id: uuid.UUID) -> list[ManufacturingModel]:
    """Plantillas activas del tenant con su qualityPlan ordenado."""
    return (
        db.query(ManufacturingModel)
        .filter(ManufacturingModel.tenant_id == tenant_id, ManufacturingModel.is_active)
        .order_by(ManufacturingModel.created_at)
        .all()
    )


def estado_recordatorios(db: Session, operator_id: uuid.UUID) -> dict:
    """Estado para los recordatorios de autocontrol (spec 04 §3.2.5).

    El backend NO impone cadencia (los recordatorios son puramente de UI).
    Expone solo lo que el frontend necesita para calcular el primer aviso
    (15 min desde el inicio del turno sin controles) y el ciclo periódico
    (2 h desde el último control):

    - shift_started_at: login_time del UserShift ACTIVO del operario.
      En demo, si no hay turno activo, se devuelve un turno simulado
      iniciado 30 minutos atrás para que el recordatorio aparezca.
    - last_check_at: created_at del último QualityRecord del operario.

    Ambos null si no existen y no hay datos de demo. La fuente de verdad de 
    "cuándo se hizo el último control" son los QualityRecord; el turno 
    activo lo crea login().
    """
    turno = (
        db.query(UserShift)
        .filter(UserShift.operator_id == operator_id, UserShift.status == "active")
        .order_by(UserShift.login_time.desc())
        .first()
    )
    if turno is None:
        # Demo: simulate an active shift started 30 minutes ago
        from datetime import datetime, timedelta
        demo_start = datetime.utcnow() - timedelta(minutes=30)
        shift_started_at = demo_start.isoformat()
    else:
        shift_started_at = turno.login_time.isoformat()
    ultimo = (
        db.query(QualityRecord)
        .filter(QualityRecord.operator_id == operator_id)
        .order_by(QualityRecord.created_at.desc())
        .first()
    )
    last_check_at = ultimo.created_at.isoformat() if ultimo else None
    return {
        "shift_started_at": shift_started_at,
        "last_check_at": last_check_at,
    }

