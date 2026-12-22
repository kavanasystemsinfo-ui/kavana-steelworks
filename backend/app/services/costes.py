"""Coste de producción por orden (adopción del centro de costes del legacy).

Frontera MES/ERP (ISA-95): aquí solo se VALORA lo que pasa en planta con dos
tablas de precios que ya existen en el modelo:
- Material.cost_per_unit (€/kg estándar del material), congelado en cada
  línea como OrderLine.std_cost_per_unit al crearla (o al completarla si
  entonces no había precio). El estimado usa el valor congelado: cambiar el
  estándar hoy no reescribe la desviación de órdenes pasadas. Solo una línea
  aún sin congelar cae al precio actual del material.
- Workstation.hourly_cost (€/h del puesto)

Nada de facturas, clientes ni contabilidad: eso es del ERP del cliente.

Todo se calcula desde las líneas de orden (la misma fuente que el panel de
operario), nunca desde contadores duplicados. Sin precio configurado el coste
es 0 y el estimado queda como None: nunca se inventa una cifra.
"""

import uuid
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Material, Order, OrderLine, Tenant, Workstation

ESTADOS_CON_COSTE = ("active", "completed")


def coste_hora_puesto(db: Session, tenant_id, workstation_code: str | None) -> Decimal:
    """€/h del puesto; si no tiene, el coste global de mano de obra de la
    empresa (Admin → Empresa, finances.overhead_hourly_cost); si tampoco, 0."""
    coste = None
    if workstation_code:
        coste = db.scalar(
            select(Workstation.hourly_cost).where(
                Workstation.tenant_id == tenant_id,
                Workstation.code == workstation_code,
            )
        )
    if coste:
        return coste
    tenant = db.get(Tenant, tenant_id)
    global_hora = (tenant.finances or {}).get("overhead_hourly_cost") if tenant else None
    try:
        return max(Decimal(str(global_hora or 0)), Decimal("0"))
    except ArithmeticError:
        return Decimal("0")


def precio_estandar_linea(linea: OrderLine, material: Material | None) -> Decimal:
    """€/kg estándar de la línea: el congelado en la línea; si aún no tiene, el
    actual del material; si tampoco, 0."""
    if linea.std_cost_per_unit is not None:
        return linea.std_cost_per_unit
    if material is not None:
        return material.cost_per_unit or Decimal("0")
    return Decimal("0")


def _coste_kg_linea(linea: OrderLine, material: Material | None) -> Decimal:
    """€/kg real de la línea (lo pagado por las bobinas); si no hay, el estándar."""
    real_qty = linea.real_material_qty or Decimal("0")
    real_cost = linea.real_material_cost or Decimal("0")
    if real_qty > 0 and real_cost > 0:
        return real_cost / real_qty
    return precio_estandar_linea(linea, material)


def costes_linea(linea: OrderLine, material: Material | None) -> dict:
    """Desglose de coste de una línea. estimado_material es None si no hay base."""
    real_material = linea.real_material_cost or Decimal("0")
    real_total = linea.real_cost or Decimal("0")
    mano_obra = max(real_total - real_material, Decimal("0"))
    scrap_kg = linea.scrap_material_qty or Decimal("0")
    scrap_coste = scrap_kg * _coste_kg_linea(linea, material)

    estimado = None
    precio_std = precio_estandar_linea(linea, material)
    if linea.target_material_qty and linea.target_material_qty > 0 and precio_std > 0:
        estimado = linea.target_material_qty * precio_std

    return {
        "real_material": real_material,
        "mano_obra": mano_obra,
        "real_total": real_total,
        "estimado_material": estimado,
        "scrap_kg": scrap_kg,
        "scrap_coste": scrap_coste,
    }


def _r(valor: Decimal | None) -> float | None:
    return None if valor is None else float(round(valor, 2))


def costes_por_orden(db: Session, tenant_id: uuid.UUID) -> list[dict]:
    """Coste real vs estimado de cada orden activa o completada."""
    ordenes = db.scalars(
        select(Order)
        .where(Order.tenant_id == tenant_id, Order.estado.in_(ESTADOS_CON_COSTE))
        .order_by(Order.created_at.desc())
    ).all()
    materiales = {
        m.id: m for m in db.scalars(select(Material).where(Material.tenant_id == tenant_id))
    }

    # Todas las líneas de una vez: una consulta por orden costaba 12 s en producción (T-198)
    lineas_de: dict[uuid.UUID, list[OrderLine]] = {}
    for linea in db.scalars(
        select(OrderLine)
        .join(Order, Order.id == OrderLine.order_id)
        .where(Order.tenant_id == tenant_id, Order.estado.in_(ESTADOS_CON_COSTE))
    ):
        lineas_de.setdefault(linea.order_id, []).append(linea)

    resultado = []
    for orden in ordenes:
        lineas = lineas_de.get(orden.id, [])
        real_material = mano_obra = real_total = scrap_kg = scrap_coste = Decimal("0")
        estimado: Decimal | None = None
        real_material_con_estimado = Decimal("0")
        piezas = objetivo = Decimal("0")
        for linea in lineas:
            c = costes_linea(linea, materiales.get(linea.material_id))
            real_material += c["real_material"]
            mano_obra += c["mano_obra"]
            real_total += c["real_total"]
            scrap_kg += c["scrap_kg"]
            scrap_coste += c["scrap_coste"]
            if c["estimado_material"] is not None:
                estimado = (estimado or Decimal("0")) + c["estimado_material"]
                real_material_con_estimado += c["real_material"]
            piezas += linea.produced_quantity or Decimal("0")
            objetivo += linea.total_quantity or Decimal("0")

        # Desviación solo en órdenes completadas y sobre las líneas con estimado.
        # En curso no es comparable: la bobina se carga entera al vincularla
        # (cobro bulk, spec 01 3.6) y se reembolsa al cerrarla.
        desviacion = (
            real_material_con_estimado - estimado
            if estimado is not None and orden.estado == "completed"
            else None
        )
        resultado.append(
            {
                "order_id": str(orden.id),
                "numero": orden.numero,
                "cliente": orden.cliente,
                "estado": orden.estado,
                "piezas": float(piezas),
                "objetivo": float(objetivo),
                "real_material": _r(real_material),
                "mano_obra": _r(mano_obra),
                "real_total": _r(real_total),
                "estimado_material": _r(estimado),
                "desviacion_material": _r(desviacion),
                "real_material_comparable": _r(real_material_con_estimado),
                "scrap_kg": _r(scrap_kg),
                "scrap_coste": _r(scrap_coste),
            }
        )
    return resultado


def actualizar_costes_orden(db: Session, order: Order) -> None:
    """Roll-up de las líneas a la cabecera de la orden (no hace commit)."""
    lineas = db.scalars(select(OrderLine).where(OrderLine.order_id == order.id)).all()
    ids_material = {ln.material_id for ln in lineas if ln.material_id is not None}
    materiales = (
        {
            m.id: m
            for m in db.scalars(
                select(Material).where(
                    Material.tenant_id == order.tenant_id, Material.id.in_(ids_material)
                )
            )
        }
        if ids_material
        else {}
    )
    real_material = real_total = estimado = Decimal("0")
    for linea in lineas:
        c = costes_linea(linea, materiales.get(linea.material_id))
        real_material += c["real_material"]
        real_total += c["real_total"]
        estimado += c["estimado_material"] or Decimal("0")
    order.real_material_cost = real_material
    order.real_total_cost = real_total
    order.estimado_total_cost = estimado
