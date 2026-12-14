"""Motor de consumo FIFO de bobinas (corazón del sistema).

Contrato extraído de la spec 01 (InventoryService.consumeStockFIFO):
- Cascada FIFO por fecha_entrada ASC dentro de la burbuja de vinculación.
- Hereda entre bobinas sin mutar el conjunto elegible.
- Permite saldo negativo solo en la bobina prioritaria (modo auditoría).
- coste_real_total = Σ cantidad_tomada × coste_por_unidad del lote.
"""

from decimal import Decimal
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Material, MaterialConsumo, StockItem

# Tolerancias de compatibilidad dimensional al vincular bobina (visión Jorge,
# anexo A punto 8). El ancho de banda se corta con precisión (±2 mm típico
# comercial); el espesor tiene tolerancia de laminación del ±10 %.
TOLERANCIA_ANCHO_MM = 2.0
TOLERANCIA_ESPESOR_PCT = 0.10


def validar_material_compatible(db: Session, bobina: StockItem, linea) -> None:
    """No deja vincular una bobina de características incompatibles.

    Regla de Jorge (anexo A, punto 8): el sistema sabe qué material gasta el
    modelo según la orden y no permite vincular otro material. Si la línea NO
    declara material, no hay restricción (compatibilidad hacia atrás).
    """
    if linea.material_id is None:
        return

    requerido = db.get(Material, linea.material_id)
    if requerido is None:
        raise ValueError("El material requerido por la línea no existe")

    # Tipo de material: la bobina debe ser del material que gasta el modelo
    if bobina.material_id != linea.material_id:
        code_bobina = bobina.material.code if bobina.material else "?"
        raise ValueError(
            f"Material incompatible: la orden requiere {requerido.code} "
            f"pero la bobina es {code_bobina}"
        )

    # Dimensiones nominales del material requerido vs reales de la bobina
    if requerido.dimension_ancho_mm and bobina.width_mm:
        diff = abs(float(bobina.width_mm) - float(requerido.dimension_ancho_mm))
        if diff > TOLERANCIA_ANCHO_MM:
            raise ValueError(
                f"Ancho incompatible: la orden requiere {requerido.dimension_ancho_mm} mm "
                f"y la bobina mide {bobina.width_mm} mm"
            )
    if requerido.dimension_espesor_mm and bobina.thickness_mm:
        diff = abs(float(bobina.thickness_mm) - float(requerido.dimension_espesor_mm))
        tolerancia = float(requerido.dimension_espesor_mm) * TOLERANCIA_ESPESOR_PCT
        if diff > tolerancia:
            raise ValueError(
                f"Espesor incompatible: la orden requiere {requerido.dimension_espesor_mm} mm "
                f"y la bobina mide {bobina.thickness_mm} mm"
            )


def _elegibles_fifo(
    db: Session,
    tenant_id,
    material_id,
    *,
    order_id=None,
    order_line_id=None,
    priority_stock_item_id=None,
    workstation_id=None,
) -> list[StockItem]:
    """Bobinas elegibles del material, ordenadas por fecha_entrada ASC (FIFO).

    Modo simple (sin burbuja): todas las activas/pico del material.
    Modo auditoría (con priority_stock_item_id): solo las de la burbuja de
    vinculación (coil_links de la orden/línea) + la prioritaria, que siempre
    se inyecta aunque el vínculo no esté registrado (spec 01, sección 3.2).
    """
    stmt = (
        select(StockItem)
        .where(
            StockItem.tenant_id == tenant_id,
            StockItem.material_id == material_id,
            StockItem.estado.in_(("activo", "pico")),
        )
        .order_by(StockItem.fecha_entrada.asc(), StockItem.id.asc())
    )

    if priority_stock_item_id:
        from app.models import CoilLink

        burbuja_ids = set(
            db.scalars(
                select(CoilLink.stock_item_id).where(
                    CoilLink.tenant_id == tenant_id,
                    CoilLink.order_id == order_id,
                    CoilLink.order_line_id == order_line_id,
                    CoilLink.estado.in_(("vinculada", "consumida")),
                )
            )
        )
        burbuja_ids.add(priority_stock_item_id)
        stmt = stmt.where(StockItem.id.in_(burbuja_ids))
    elif workstation_id:
        # Modo simple con filtro de puesto: solo bobinas físicamente aquí
        # (normalización legacy: sin espacios, case-insensitive)
        from sqlalchemy import func as sa_func

        normalized = workstation_id.replace(" ", "").upper()
        stmt = stmt.where(
            sa_func.upper(sa_func.replace(StockItem.ubicacion, " ", "")) == normalized
        )

    # Bloqueo de filas (PostgreSQL): dos puestos que consumen a la vez la misma
    # bobina se serializan en vez de pisarse el saldo. SQLite lo ignora.
    stmt = stmt.with_for_update()
    return list(db.scalars(stmt))


def consume_stock_fifo(
    db: Session,
    tenant_id,
    user_id,
    *,
    material_id,
    cantidad_requerida: Decimal | float,
    order_id,
    order_line_id,
    workstation_id=None,
    priority_stock_item_id=None,
    produced_quantity: Decimal | float | None = None,
    kg_por_pieza: Decimal | float | None = None,
    calculation_method: str | None = None,
    consumo_tipo: str = "automatico",
    meters_per_piece: Decimal | float | None = None,
    commit: bool = True,
) -> dict[str, Any]:
    """Consume cantidad_requerida aplicando cascada FIFO.

    commit=False deja el consumo pendiente en la sesión del llamador (flush,
    sin commit) para que consumo y registro de producción se confirmen juntos
    en una sola transacción. Si lanza ValueError, deja las bobinas como estaban.

    workstation_id + priority_stock_item_id activan el modo auditoría
    (burbuja de vinculación): solo las bobinas vinculadas a la orden y la
    prioritaria son elegibles. Devuelve dict con `consumos` (por bobina) y
    `coste_real_total`.

    Contexto de producción opcional (spec 01 3.12): produced_quantity,
    kg_por_pieza, calculation_method y meters_per_piece se escriben en los
    MaterialConsumo para trazabilidad real por lote; consumo_tipo permite
    'auto_audit' en modo auditoría.
    """
    requerida = Decimal(str(cantidad_requerida))
    if requerida <= Decimal("0"):
        raise ValueError("cantidad_requerida debe ser mayor que cero")
    elegibles = _elegibles_fifo(
        db,
        tenant_id,
        material_id,
        order_id=order_id,
        order_line_id=order_line_id,
        priority_stock_item_id=priority_stock_item_id,
        workstation_id=workstation_id,
    )
    if not elegibles:
        raise ValueError("Sin stock disponible para el material")
    # Estado original por si hay que deshacer el descuento en memoria
    originales = [(b, b.cantidad_disponible, b.estado, b.ubicacion) for b in elegibles]

    # JIT Move: si la bobina prioritaria está en otro puesto, se mueve al actual
    # (spec 01, sección 3.2 punto 1: "JIT Move para la bobina actual")
    if priority_stock_item_id and workstation_id:
        prioritaria = next((b for b in elegibles if b.id == priority_stock_item_id), None)
        if prioritaria and prioritaria.ubicacion != workstation_id:
            prioritaria.ubicacion = workstation_id

    material = db.get(Material, material_id)
    restante = requerida
    consumos: list[dict] = []
    coste_total = Decimal("0")

    for bobina in elegibles:
        if restante <= 0:
            break
        tomada = min(bobina.cantidad_disponible, restante)
        if tomada > 0:
            cantidad_anterior = bobina.cantidad_disponible
            bobina.cantidad_disponible -= tomada
            coste_total += tomada * bobina.coste_por_unidad
            consumos.append(
                {
                    "stock_item_id": bobina.id,
                    "lote": bobina.lote,
                    "cantidad": tomada,
                    "coste_por_unidad": bobina.coste_por_unidad,
                    "cantidad_anterior": cantidad_anterior,
                    "cantidad_nueva": bobina.cantidad_disponible,
                }
            )
            restante -= tomada
            if bobina.cantidad_disponible <= 0:
                bobina.estado = "agotado"
        elif restante > 0:
            # bobina agotada en la lista: salta a la siguiente (sin mutar)
            continue

    # Saldo negativo solo en la última bobina prioritaria si aún falta
    if restante > 0 and elegibles:
        ultima = elegibles[-1]
        if ultima.cantidad_disponible >= 0 and ultima.estado != "agotado":
            # permitir negativo (tolerancia de superávit, modo auditoría)
            tomada = restante
            cantidad_anterior = ultima.cantidad_disponible
            ultima.cantidad_disponible -= tomada
            coste_total += tomada * ultima.coste_por_unidad
            consumos.append(
                {
                    "stock_item_id": ultima.id,
                    "lote": ultima.lote,
                    "cantidad": tomada,
                    "coste_por_unidad": ultima.coste_por_unidad,
                    "cantidad_anterior": cantidad_anterior,
                    "cantidad_nueva": ultima.cantidad_disponible,
                }
            )
            restante = Decimal("0")

    if restante > 0:
        for b, cant, estado, ubic in originales:
            b.cantidad_disponible = cant
            b.estado = estado
            b.ubicacion = ubic
        raise ValueError(f"Stock insuficiente: faltan {restante} kg de material")

    # Registrar consumos en material_consumos (auditoría / roll-up)
    from app.models import MaterialTransaction

    for c in consumos:
        db.add(
            MaterialConsumo(
                tenant_id=tenant_id,
                order_id=order_id,
                order_line_id=order_line_id,
                workstation_id=workstation_id or "reconciliacion",
                material_id=material_id,
                stock_item_id=c["stock_item_id"],
                lote=c["lote"],
                consumed_quantity=c["cantidad"],
                unit=material.unit if material else "kg",
                cost_per_unit=c["coste_por_unidad"],
                total_cost=round(c["cantidad"] * c["coste_por_unidad"], 2),
                produced_quantity=produced_quantity or 0,
                kg_por_pieza=kg_por_pieza or 0,
                calculation_method=calculation_method or "none",
                meters_per_piece=meters_per_piece,
                tipo=consumo_tipo,
                operator_id=user_id,
            )
        )
        # Kardex inmutable: snapshot antes/después del lote
        db.add(
            MaterialTransaction(
                tenant_id=tenant_id,
                material_id=material_id,
                stock_item_id=c["stock_item_id"],
                tipo="salida_produccion",
                cantidad=c["cantidad"],
                cantidad_anterior=c["cantidad_anterior"],
                cantidad_nueva=c["cantidad_nueva"],
                orden_id=order_id,
                linea_orden_id=order_line_id,
                motivo=f"Consumo FIFO (Parte de {cantidad_requerida})",
                realizado_por=user_id,
            )
        )

    # Actualizar stock agregado del material padre (spec 01, updateMaterialAggregates)
    if material is not None:
        material.stock_current = max(material.stock_current - requerida, Decimal("0"))

    if commit:
        db.commit()
    else:
        db.flush()
    return {
        "consumos": consumos,
        "coste_real_total": coste_total,
    }


def find_coil(
    db,
    tenant_id,
    *,
    coil_id=None,
    lote=None,
):
    """Escaneo de bobina (anexo A): busca por coil_id o lote.

    Contrato (T-044):
    - coil_id: devuelve UNA bobina (formato legacy, compatible).
    - lote: devuelve TODAS las bobinas del lote del tenant.
      - Si hay 1 bobina: formato legacy (dict con campos de ficha_bobina + nuevos).
      - Si hay N bobinas: dict con clave "bobinas" conteniendo lista de fichas.
    None si no existe.
    """
    from sqlalchemy import select

    from app.models import StockItem

    stmt = select(StockItem)
    if tenant_id is not None:
        stmt = stmt.where(StockItem.tenant_id == tenant_id)
    if coil_id:
        stmt = stmt.where(StockItem.coil_id == coil_id)
    elif lote:
        stmt = stmt.where(StockItem.lote == lote)
    else:
        raise ValueError("Indica coil_id o lote")
    if tenant_id is None:
        raise ValueError("tenant_id es requerido")

    if coil_id:
        bobina = db.scalar(stmt)
        if bobina is None:
            return None
        return ficha_bobina(db, bobina)

    # lote: devolver todas
    bobinas = db.scalars(stmt).all()
    if not bobinas:
        return None
    fichas = [ficha_bobina(db, b) for b in bobinas]
    if len(fichas) == 1:
        return fichas[0]  # compatibilidad: una sola bobina → formato legacy
    return {"bobinas": fichas}  # varias bobinas → lista bajo clave "bobinas"


def ficha_bobina(db, bobina) -> dict:
    """Datos de una bobina para el panel de operario (escaneo o lista).
    T-044: incluye origen, pendiente_verificacion, creada_por (nombre)."""
    from app.models import User

    creador = db.get(User, bobina.creada_por_user_id) if bobina.creada_por_user_id else None
    return {
        "id": str(bobina.id),
        "lote": bobina.lote,
        "coil_id": bobina.coil_id,
        "peso_kg": float(bobina.cantidad_disponible),
        "ancho_mm": float(bobina.width_mm) if bobina.width_mm else None,
        "espesor_mm": float(bobina.thickness_mm) if bobina.thickness_mm else None,
        "material_code": bobina.material.code if bobina.material else None,
        "material_name": bobina.material.name if bobina.material else None,
        "estado": bobina.estado,
        "ubicacion": bobina.ubicacion,
        "modo": "auto",
        # T-044 nuevos campos
        "origen": bobina.origen,
        "pendiente_verificacion": bobina.pendiente_verificacion,
        "creada_por": creador.name if creador else None,
    }


def create_retal(
    db: Session,
    tenant_id,
    user_id,
    *,
    stock_item_id,
    radio_mm: float,
    order_id,
    line_id,
    momento=None,
) -> dict:
    """Fin de bobina (spec 01 3.9): mide los milímetros de radio y reconcilia.

    El operario MIDE LOS MILÍMETROS DE RADIO de la bobina con un metro (en
    planta no se puede pesar una bobina montada en la máquina). El sistema
    convierte radio → kg con la fórmula v2 (coil_math, Densidad Calibrada
    Kavana) y compara con lo que el FIFO cree que queda: la diferencia es
    merma invisible. El sobrante NO es merma: queda como pico en el puesto
    y pasa al siguiente turno como material FIFO (visión Jorge, anexo A).
    """
    from decimal import Decimal

    from app.models import MaterialConsumo, MaterialTransaction, Order, OrderLine
    from app.services.coil_math import (
        medida_supera_saldo,
        mensaje_medida_supera_saldo,
        peso_desde_radio_mm,
    )

    if tenant_id is None:
        raise ValueError("tenant_id es requerido")
    # FOR UPDATE: serializa con el FIFO de producción y otras mediciones
    bobina = db.get(StockItem, stock_item_id, with_for_update=True)
    if bobina is None or bobina.tenant_id != tenant_id:
        raise ValueError("Bobina no encontrada")

    if user_id is None:
        from app.services.receiving import _system_user

        user_id = _system_user(db, tenant_id)

    order = db.get(Order, order_id)
    if order is None or order.tenant_id != tenant_id:
        raise ValueError(f"Orden {order_id} no existe")
    linea = db.get(OrderLine, line_id)
    if linea is None or linea.order_id != order.id:
        raise ValueError("Línea no encontrada para la orden")
    if linea.active_coil_id != bobina.id:
        raise ValueError("La bobina no está vinculada a esa línea")

    # Fórmula v2: radio medido → kg restantes (densidad calibrada del material)
    densidad = (
        bobina.material.density_calibrada
        if bobina.material and bobina.material.density_calibrada
        else None
    )
    real_remaining = Decimal(
        str(
            peso_desde_radio_mm(
                radio_mm=radio_mm,
                width_mm=bobina.width_mm,
                densidad_kg_dm3=densidad if densidad is not None else 7.7807,
            )
        )
    )
    system_remaining = bobina.cantidad_disponible
    if medida_supera_saldo(real_remaining, system_remaining):
        raise ValueError(mensaje_medida_supera_saldo(real_remaining, system_remaining))
    hidden_merma = max(Decimal("0"), system_remaining - real_remaining)
    merma_cost = hidden_merma * bobina.coste_por_unidad
    coste_reembolso = real_remaining * bobina.coste_por_unidad

    # 1) Merma invisible (reconciliación ISO 9001)
    if hidden_merma > Decimal("0.01"):
        db.add(
            MaterialConsumo(
                tenant_id=tenant_id,
                order_id=order_id,
                order_line_id=line_id,
                workstation_id="reconciliacion",
                material_id=bobina.material_id,
                stock_item_id=bobina.id,
                lote=bobina.lote,
                consumed_quantity=hidden_merma,
                unit=bobina.unit or "kg",
                produced_quantity=Decimal("0"),
                kg_por_pieza=Decimal("0"),
                calculation_method="coil_end_scrap",
                cost_per_unit=bobina.coste_por_unidad,
                total_cost=merma_cost,
                tipo="merma_puntas",
                observaciones=(
                    f"Merma de Fin de Bobina: {bobina.lote}. "
                    f"Sistema: {system_remaining}kg → Real: {real_remaining}kg. "
                    f"Diferencia: {hidden_merma}kg ({merma_cost:.2f}€)"
                ),
                operator_id=user_id,
            )
        )

    # 2) Actualizar la bobina física: el sobrante QUEDA EN EL PUESTO como pico
    #    (material FIFO para el siguiente turno, visión Jorge). Solo el botón
    #    "Retirar" lo devuelve al inventario.
    bobina.cantidad_disponible = real_remaining
    if real_remaining > 0:
        bobina.estado = "pico"  # sobrante que sigue en la máquina
        bobina.es_pico = True
        # NO se mueve a 'Retales': sigue en su puesto (workstation)
    else:
        bobina.estado = "agotado"
        bobina.es_pico = False

    # 3) Kardex de ajuste de inventario
    db.add(
        MaterialTransaction(
            tenant_id=tenant_id,
            material_id=bobina.material_id,
            stock_item_id=bobina.id,
            tipo="ajuste_inventario",
            cantidad=real_remaining,
            cantidad_anterior=system_remaining,
            cantidad_nueva=real_remaining,
            motivo=(
                f"Fin de Bobina. Queda en puesto: {real_remaining}kg. "
                f"Merma detectada: {hidden_merma}kg ({merma_cost:.2f}€)."
            ),
            realizado_por=user_id,
        )
    )

    # 4) Reembolsar a la línea lo que deja de estar comprometido + merma a scrap
    linea.real_material_qty = (linea.real_material_qty or Decimal("0")) - real_remaining
    linea.real_material_cost = (linea.real_material_cost or Decimal("0")) - coste_reembolso
    linea.real_cost = (linea.real_cost or Decimal("0")) - coste_reembolso
    order.real_total_cost = (order.real_total_cost or Decimal("0")) - coste_reembolso
    if hidden_merma > Decimal("0.01"):
        linea.scrap_material_qty = (linea.scrap_material_qty or Decimal("0")) + hidden_merma
    linea.active_coil_id = None
    linea.active_coil_code = None

    db.commit()
    db.refresh(bobina)
    db.refresh(linea)

    # Trazabilidad ISO 9001 (spec 04): evento scrap con la reconciliación real
    from app.services.traceability import log_event

    log_event(
        db,
        tenant_id=tenant_id,
        order_id=order_id,
        line_id=line_id,
        operator_id=user_id,
        action="scrap",
        quantity=float(hidden_merma),
        # Hora del fin de bobina: la real, o la simulada cuando el simulador rellena un hueco
        timestamp=momento,
        metadata={
            "radio_mm": radio_mm,
            "peso_restante_kg": float(real_remaining),
            "system_remaining_kg": float(system_remaining),
            "merma_cost": float(merma_cost),
            "reason": "fin_bobina",
            "activeCoilId": str(bobina.id),
            "activeCoilCode": bobina.coil_id,
        },
    )

    return {
        "success": True,
        "merma_kg": float(hidden_merma),
        "merma_cost": float(merma_cost),
        "radio_mm": radio_mm,
        "peso_restante_kg": float(real_remaining),
        "msg": ("Pico retirado a inventario" if real_remaining > 0 else "Bobina agotada"),
    }


def retirar_pico(
    db: Session,
    tenant_id,
    user_id,
    *,
    stock_item_id,
    order_id=None,
    line_id=None,
) -> dict:
    """Botón 'Retirar' (segunda opción del fin de bobina, visión Jorge).

    Devuelve el pico al inventario (ubicación 'Retales'). A diferencia del
    fin de bobina (que deja el pico en la máquina para el siguiente turno),
    Retirar saca el material del puesto y lo pone como sugerencia de uso en
    el almacén. Si la bobina aún está vinculada a una línea, la desvincula
    y reembolsa lo que deja de estar comprometido.
    """
    from decimal import Decimal

    from sqlalchemy import select

    from app.models import MaterialTransaction, Order, OrderLine

    if tenant_id is None:
        raise ValueError("tenant_id es requerido")
    # FOR UPDATE: serializa con el FIFO de producción y otras mediciones
    bobina = db.get(StockItem, stock_item_id, with_for_update=True)
    if bobina is None or bobina.tenant_id != tenant_id:
        raise ValueError("Bobina no encontrada")

    if user_id is None:
        from app.services.receiving import _system_user

        user_id = _system_user(db, tenant_id)

    if bobina.estado not in ("activo", "pico") or bobina.cantidad_disponible <= 0:
        raise ValueError("La bobina no tiene material retirable")

    peso = bobina.cantidad_disponible
    coste_reembolso = peso * bobina.coste_por_unidad

    # Si sigue vinculada a una línea activa, desvincular y reembolsar
    if order_id and line_id:
        orden = db.get(Order, order_id)
        if orden is None or orden.tenant_id != tenant_id:
            raise ValueError(f"Orden {order_id} no existe")
        linea = db.get(OrderLine, line_id)
        if linea is not None and linea.order_id == order_id:
            if linea.active_coil_id == bobina.id:
                linea.real_material_qty = (linea.real_material_qty or Decimal("0")) - peso
                linea.real_cost = (linea.real_cost or Decimal("0")) - coste_reembolso
                linea.active_coil_id = None
                linea.active_coil_code = None
        lineas_log = [(order_id, line_id)]
    else:
        # El panel del operario solo manda stock_item_id: localizar las líneas
        # (del mismo tenant) que aún tienen esta bobina montada y desvincularlas
        # con el mismo reembolso proporcional de unlink_coil, en esta transacción.
        vinculadas = db.scalars(
            select(OrderLine)
            .join(Order, Order.id == OrderLine.order_id)
            .where(OrderLine.active_coil_id == bobina.id, Order.tenant_id == tenant_id)
        ).all()
        lineas_log = []
        for lin in list(vinculadas):
            unlink_coil(
                db, tenant_id, user_id,
                stock_item_id=bobina.id, order_id=lin.order_id, line_id=lin.id,
                commit=False,
            )
            lineas_log.append((lin.order_id, lin.id))

    # Devuelve al inventario como retal/pico sugerible
    bobina.estado = "pico"
    bobina.es_pico = True
    bobina.ubicacion = "Retales"

    db.add(
        MaterialTransaction(
            tenant_id=tenant_id,
            material_id=bobina.material_id,
            stock_item_id=bobina.id,
            tipo="traslado",
            cantidad=Decimal("0"),
            cantidad_anterior=Decimal("0"),
            cantidad_nueva=Decimal("0"),
            motivo=f"Pico retirado de la máquina a inventario: {peso}kg ({coste_reembolso:.2f}€)",
            realizado_por=user_id,
        )
    )

    db.commit()
    db.refresh(bobina)

    # Trazabilidad ISO 9001 (spec 04): la línea deja de usar el material
    for log_order_id, log_line_id in lineas_log:
        from app.services.traceability import log_event

        log_event(
            db,
            tenant_id=tenant_id,
            order_id=log_order_id,
            line_id=log_line_id,
            operator_id=user_id,
            action="finish",
            quantity=float(peso),
            metadata={
                "reason": "retirar_pico",
                "activeCoilId": str(bobina.id),
                "activeCoilCode": bobina.coil_id,
                "ubicacion": "Retales",
            },
        )

    return {
        "success": True,
        "peso_kg": float(peso),
        "ubicacion": "Retales",
        "msg": f"Pico retirado a inventario: {peso}kg ({coste_reembolso:.2f}€)",
    }


def reparar_codigos_duplicados_demo(db, tenant_id=None) -> int:
    """Renombra los códigos de bobina de simulador (``SIM-…``) que están repetidos.

    Antes de que el código fuese único (PR 57) el simulador dejó pares con el mismo
    código, y escanear uno es ambiguo. Se conserva el código en la bobina más antigua
    y a las demás se les añade ``-2``, ``-3``… No borra nada, solo toca códigos que
    empiezan por ``SIM-`` (los del simulador de la demo) y es idempotente.
    Devuelve cuántas bobinas se han renombrado.
    """
    from sqlalchemy import func, select

    from app.models import OrderLine, StockItem

    consulta = (
        select(StockItem.tenant_id, StockItem.coil_id)
        .where(StockItem.coil_id.like("SIM-%"))
        .group_by(StockItem.tenant_id, StockItem.coil_id)
        .having(func.count() > 1)
    )
    if tenant_id is not None:
        consulta = consulta.where(StockItem.tenant_id == tenant_id)

    renombradas = 0
    for tenant, codigo in db.execute(consulta).all():
        bobinas = db.scalars(
            select(StockItem)
            .where(StockItem.tenant_id == tenant, StockItem.coil_id == codigo)
            .order_by(StockItem.fecha_entrada.asc(), StockItem.created_at.asc(), StockItem.id)
        ).all()
        usados = {
            c
            for c in db.scalars(
                select(StockItem.coil_id).where(
                    StockItem.tenant_id == tenant, StockItem.coil_id.like(f"{codigo}-%")
                )
            ).all()
        }
        for bobina in bobinas[1:]:
            n = 2
            while f"{codigo}-{n}" in usados:
                n += 1
            nuevo = f"{codigo}-{n}"
            usados.add(nuevo)
            bobina.coil_id = nuevo
            for linea in db.scalars(
                select(OrderLine).where(OrderLine.active_coil_id == bobina.id)
            ).all():
                linea.active_coil_code = nuevo
            renombradas += 1
    if renombradas:
        db.commit()
    return renombradas


# Motivos de un toque para elegir una bobina nueva habiendo picos (D-019)
MOTIVOS_SALTO_PICO = {
    "pico_corto": "El pico no llega para la orden",
    "pico_danado": "El pico está en mal estado",
    "no_localizado": "No encuentro el pico",
    "otro": "Otro motivo",
}


def picos_pendientes(db, tenant_id, linea, bobina) -> list:
    """Picos del mismo material que se podrían usar antes de abrir ``bobina``.

    Lista vacía si no hay nada que avisar: la bobina ya es un pico, ya está montada
    en la línea o ya está en su puesto (la dejó allí el turno anterior), o no hay
    picos libres de ese material. Un pico montado en otra máquina no cuenta.
    """
    from sqlalchemy import select

    from app.models import OrderLine, StockItem

    if bobina.estado == "pico" or bobina.id == linea.active_coil_id:
        return []
    if linea.workstation_id and bobina.ubicacion == linea.workstation_id:
        return []
    montadas_fuera = select(OrderLine.active_coil_id).where(
        OrderLine.active_coil_id.is_not(None),
        OrderLine.id != linea.id,
    )
    return list(
        db.scalars(
            select(StockItem)
            .where(
                StockItem.tenant_id == tenant_id,
                StockItem.material_id == bobina.material_id,
                StockItem.estado == "pico",
                StockItem.cantidad_disponible > 0,
                StockItem.id != bobina.id,
                StockItem.id.not_in(montadas_fuera),
            )
            .order_by(StockItem.fecha_entrada.asc())
        ).all()
    )


def link_coil(db, tenant_id, user_id, **kwargs) -> dict:
    """Vincula la bobina a la orden con cobro BULK por adelantado (spec 01 3.6).

    Atómico: si algo falla a mitad (p. ej. tras desvincular de la orden
    anterior en la misma máquina), se deshace toda la transacción.
    """
    try:
        return _link_coil(db, tenant_id, user_id, **kwargs)
    except Exception:
        db.rollback()
        raise


def _link_coil(
    db,
    tenant_id,
    user_id,
    *,
    stock_item_id,
    order_id,
    line_id,
    momento=None,
) -> dict:
    from sqlalchemy import select

    from app.models import MaterialTransaction, Order, OrderLine, StockItem

    # Hora de los movimientos de kardex: la real, salvo el simulador al rellenar huecos
    fecha_mov = {"created_at": momento} if momento is not None else {}

    if user_id is None:
        from app.services.receiving import _system_user

        user_id = _system_user(db, tenant_id)

    # FOR UPDATE: dos vinculaciones simultáneas de la misma bobina se
    # serializan y la segunda ve la primera (PostgreSQL; SQLite lo ignora)
    bobina = db.get(StockItem, stock_item_id, with_for_update=True)
    if (
        bobina is None
        or bobina.tenant_id != tenant_id
        or bobina.estado not in ("activo", "pico")
    ):
        raise ValueError("Bobina no encontrada o inactiva")

    order = db.get(Order, order_id)
    if order is None or order.tenant_id != tenant_id:
        raise ValueError(f"Orden {order_id} no existe")

    linea = db.get(OrderLine, line_id)
    if linea is None or linea.order_id != order.id:
        raise ValueError("Línea no encontrada para la orden")

    # Una bobina física está en un solo sitio (decisión Jorge 2026-10-26):
    # si ya está activa en otra línea, se rechaza. Vincularla en dos líneas
    # cobraba la bobina entera en cada una (coste duplicado). Para moverla,
    # se desvincula (reembolso de lo no consumido, ADR-019) y se vincula.
    otra = db.scalar(
        select(OrderLine).where(
            OrderLine.active_coil_id == bobina.id, OrderLine.id != linea.id
        )
    )
    if otra is not None and linea.workstation_id and otra.workstation_id == linea.workstation_id:
        # Misma máquina: el operario cambia de orden y sigue con la bobina
        # montada (Jorge 28-10, sin medir si el material es el mismo). Se
        # desvincula de la orden anterior (reembolso de lo no consumido) y se
        # vincula aquí; la chatarra se reconcilia en la siguiente medición.
        validar_material_compatible(db, bobina, linea)
        unlink_coil(
            db, tenant_id, user_id,
            stock_item_id=bobina.id, order_id=otra.order_id, line_id=otra.id,
            commit=False,
        )
        db.refresh(bobina)
        otra = None
    if otra is not None:
        otra_orden = db.get(Order, otra.order_id)
        raise ValueError(
            f"La bobina {bobina.coil_id or bobina.lote} ya está vinculada a la orden "
            f"{otra_orden.numero if otra_orden else '?'} en el puesto "
            f"{otra.workstation_id or '?'}. Desvincúlala allí antes de usarla aquí."
        )

    # Validación de compatibilidad (visión Jorge, anexo A punto 8): el modelo
    # de la orden declara el material que gasta; no se vincula una bobina de
    # otro tipo o de dimensiones incompatibles.
    validar_material_compatible(db, bobina, linea)

    # JIT: reubicar al puesto de la línea
    workstation = linea.workstation_id
    if workstation and bobina.ubicacion != workstation:
        bobina.ubicacion = workstation
        db.add(
            MaterialTransaction(
                tenant_id=tenant_id,
                material_id=bobina.material_id,
                stock_item_id=bobina.id,
                tipo="traslado",
                cantidad=Decimal("0"),
                cantidad_anterior=Decimal("0"),
                cantidad_nueva=Decimal("0"),
                motivo=f"Ubicada en {workstation} (Vinculada a orden {order.numero})",
                realizado_por=user_id,
                **fecha_mov,
            )
        )

    # Idempotencia: si ya está vinculada, no volver a cobrar
    ya_vinculada = db.scalar(
        select(MaterialTransaction).where(
            MaterialTransaction.tenant_id == tenant_id,
            MaterialTransaction.stock_item_id == bobina.id,
            MaterialTransaction.orden_id == order_id,
            MaterialTransaction.linea_orden_id == line_id,
            MaterialTransaction.tipo == "salida_produccion",
            MaterialTransaction.motivo.contains("Bobina vinculada"),
        )
    )
    # Solo es idempotente si la bobina sigue siendo la activa: tras un
    # unlink (Fase 1) hay que poder re-vincular y volver a cobrar.
    if ya_vinculada is not None and linea.active_coil_id == bobina.id:
        return {
            "success": True,
            "coil_weight": float(bobina.cantidad_disponible),
            "msg": "Bobina ya estaba vinculada.",
        }

    # Cobro BULK: la orden paga toda la bobina por adelantado
    coil_weight = bobina.cantidad_disponible
    coil_cost = coil_weight * bobina.coste_por_unidad
    linea.real_material_qty = (linea.real_material_qty or Decimal("0")) + coil_weight
    linea.real_material_cost = (linea.real_material_cost or Decimal("0")) + coil_cost
    linea.real_cost = (linea.real_cost or Decimal("0")) + coil_cost
    order.real_total_cost = (order.real_total_cost or Decimal("0")) + coil_cost
    linea.active_coil_id = bobina.id
    linea.active_coil_code = bobina.coil_id or bobina.lote

    # Kardex de vinculación (salida virtual: el material está en la línea)
    db.add(
        MaterialTransaction(
            tenant_id=tenant_id,
            material_id=bobina.material_id,
            stock_item_id=bobina.id,
            orden_id=order_id,
            linea_orden_id=line_id,
            tipo="salida_produccion",
            cantidad=coil_weight,
            cantidad_anterior=coil_weight,
            cantidad_nueva=coil_weight,
            motivo=f"Bobina vinculada a la Línea. Carga total de Entrada: {coil_weight:.2f}kg",
            realizado_por=user_id,
            **fecha_mov,
        )
    )

    db.commit()
    db.refresh(linea)
    return {
        "success": True,
        "coil_weight": float(coil_weight),
        "order": str(order.id),
    }


def unlink_coil(
    db,
    tenant_id,
    user_id,
    *,
    stock_item_id,
    order_id,
    line_id,
    commit: bool = True,
) -> dict:
    """Desvincula la bobina de la linea reembolsando solo lo no consumido.

    Reversion proporcional (ADR-019): al vincular la orden pago la bobina
    entera por adelantado (BULK); si se consumo parcialmente en produccion,
    solo se devuelve a la linea lo que queda fisicamente (cantidad_disponible)
    y su coste. El stock fisico no se toca y el kardex es inmutable (fila
    nueva, nunca update).
    """
    from sqlalchemy import select

    from app.models import CoilLink, MaterialTransaction, Order, OrderLine, StockItem

    bobina = db.get(StockItem, stock_item_id, with_for_update=True)
    if bobina is None or bobina.tenant_id != tenant_id:
        raise ValueError("Bobina no encontrada")

    order = db.get(Order, order_id)
    if order is None or order.tenant_id != tenant_id:
        raise ValueError(f"Orden {order_id} no existe")

    linea = db.get(OrderLine, line_id)
    if linea is None or linea.order_id != order.id:
        raise ValueError("Línea no encontrada para la orden")

    if linea.active_coil_id != bobina.id:
        raise ValueError("La bobina no está vinculada a esta línea")

    restante = bobina.cantidad_disponible or Decimal("0")
    reembolso = restante * bobina.coste_por_unidad
    linea.real_material_qty = (linea.real_material_qty or Decimal("0")) - restante
    linea.real_material_cost = (linea.real_material_cost or Decimal("0")) - reembolso
    linea.real_cost = (linea.real_cost or Decimal("0")) - reembolso
    order.real_total_cost = (order.real_total_cost or Decimal("0")) - reembolso
    linea.active_coil_id = None
    linea.active_coil_code = None

    db.add(
        MaterialTransaction(
            tenant_id=tenant_id,
            material_id=bobina.material_id,
            stock_item_id=bobina.id,
            orden_id=order_id,
            linea_orden_id=line_id,
            tipo="devolucion",
            cantidad=restante,
            cantidad_anterior=restante,
            cantidad_nueva=restante,
            motivo=f"Bobina desvinculada de la Línea. Reembolso de {restante:.2f}kg",
            realizado_por=user_id,
        )
    )

    burbuja = db.scalar(
        select(CoilLink).where(
            CoilLink.tenant_id == tenant_id,
            CoilLink.stock_item_id == bobina.id,
            CoilLink.order_id == order_id,
            CoilLink.order_line_id == line_id,
            CoilLink.estado.in_(("vinculada", "consumida")),
        )
    )
    if burbuja is not None:
        burbuja.estado = "desvinculada"

    if commit:
        db.commit()
        db.refresh(linea)
    else:
        db.flush()
    return {
        "success": True,
        "refunded_qty": float(restante),
        "refunded_cost": float(reembolso),
    }

