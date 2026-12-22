"""Modelos de órdenes de producción y sus líneas."""

import uuid
from datetime import datetime
from decimal import Decimal

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Numeric,
    String,
    UniqueConstraint,
    Uuid,
    event,
    inspect,
    select,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base
from app.models.base import TimestampMixin, UUIDMixin

ESTADOS_ORDEN = ("draft", "active", "completed", "cancelled")
ESTADOS_LINEA = ("pending", "in_progress", "stopped", "completed")


class Order(UUIDMixin, TimestampMixin, Base):
    """Orden de fabricación. Ciclo: draft → active → completed/cancelled."""

    __tablename__ = "orders"
    __table_args__ = (CheckConstraint(f"estado IN {ESTADOS_ORDEN}", name="ck_order_estado"),)

    tenant_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("tenants.id"), nullable=False, index=True
    )
    numero: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    estado: Mapped[str] = mapped_column(String(20), nullable=False, default="draft")
    cliente: Mapped[str | None] = mapped_column(String(255))
    fecha_entrega: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    notas: Mapped[str | None] = mapped_column(String(2000))
    # Quién la creó; None en las anteriores a T-211
    creada_por_user_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id")
    )

    # Costes acumulados (roll-up desde material_consumos vía trigger/servicio)
    real_material_cost: Mapped[Decimal] = mapped_column(
        Numeric(14, 4), nullable=False, default=Decimal("0")
    )
    real_total_cost: Mapped[Decimal] = mapped_column(
        Numeric(14, 4), nullable=False, default=Decimal("0")
    )
    estimado_total_cost: Mapped[Decimal] = mapped_column(
        Numeric(14, 4), nullable=False, default=Decimal("0")
    )

    # Ordenadas por paso (linea_numero): lines[0] es siempre el primer puesto
    lines: Mapped[list["OrderLine"]] = relationship(
        back_populates="order",
        cascade="all, delete-orphan",
        order_by="OrderLine.linea_numero",
    )


class OrderLine(UUIDMixin, TimestampMixin, Base):
    """Línea de orden: un producto a fabricar en un puesto."""

    __tablename__ = "order_lines"
    __table_args__ = (
        CheckConstraint(f"estado IN {ESTADOS_LINEA}", name="ck_orderline_estado"),
        UniqueConstraint("order_id", "linea_numero", name="uq_orderline_numero"),
    )

    order_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("orders.id"), nullable=False, index=True
    )
    linea_numero: Mapped[int] = mapped_column(nullable=False)
    product_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("products.id")
    )
    modelo_id: Mapped[uuid.UUID | None] = mapped_column(Uuid(as_uuid=True))
    material_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("materials.id"), index=True
    )  # material que gasta el modelo de la línea (validación de compatibilidad)
    workstation_id: Mapped[str | None] = mapped_column(String(100))
    estado: Mapped[str] = mapped_column(String(20), nullable=False, default="pending")

    # Cantidades y objetivos
    total_quantity: Mapped[Decimal] = mapped_column(
        Numeric(14, 4), nullable=False, default=Decimal("0")
    )
    produced_quantity: Mapped[Decimal] = mapped_column(
        Numeric(14, 4), nullable=False, default=Decimal("0")
    )
    real_time: Mapped[Decimal] = mapped_column(
        Numeric(14, 4), nullable=False, default=Decimal("0")
    )  # minutos de sesión acumulados (spec 02 3.4)
    target_material_qty: Mapped[Decimal | None] = mapped_column(Numeric(14, 4))
    target_material_unit: Mapped[str | None] = mapped_column(String(10))
    meters_per_piece: Mapped[Decimal | None] = mapped_column(Numeric(14, 4))

    # Costes y material real (burbuja de vinculación)
    real_material_qty: Mapped[Decimal] = mapped_column(
        Numeric(14, 4), nullable=False, default=Decimal("0")
    )
    real_material_cost: Mapped[Decimal] = mapped_column(
        Numeric(14, 4), nullable=False, default=Decimal("0")
    )
    real_cost: Mapped[Decimal] = mapped_column(Numeric(14, 4), nullable=False, default=Decimal("0"))
    scrap_material_qty: Mapped[Decimal] = mapped_column(
        Numeric(14, 4), nullable=False, default=Decimal("0")
    )
    # €/kg estándar del material congelado en la línea (estándar con fecha):
    # se guarda al crear la línea o, si entonces no había precio, al completarla.
    # El estimado y la desviación se calculan contra este valor, así que cambiar
    # Material.cost_per_unit hoy no reescribe órdenes pasadas.
    std_cost_per_unit: Mapped[Decimal | None] = mapped_column(Numeric(14, 4))
    active_coil_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("stock_items.id")
    )
    active_coil_code: Mapped[str | None] = mapped_column(String(100))

    order: Mapped[Order] = relationship(back_populates="lines")


def _precio_estandar_vigente(connection, material_id) -> Decimal | None:
    """€/kg estándar actual del material; None si no hay precio (> 0) configurado."""
    from app.models.material import Material

    precio = connection.scalar(select(Material.cost_per_unit).where(Material.id == material_id))
    return precio if precio is not None and precio > 0 else None


@event.listens_for(OrderLine, "before_insert")
def _congelar_estandar_al_crear(mapper, connection, target: OrderLine) -> None:
    if target.std_cost_per_unit is None and target.material_id is not None:
        target.std_cost_per_unit = _precio_estandar_vigente(connection, target.material_id)


@event.listens_for(OrderLine, "before_update")
def _congelar_estandar_al_completar(mapper, connection, target: OrderLine) -> None:
    # Si se corrige el material de la línea, el estándar guardado era el de otro
    # material: se vuelve a tomar el vigente del material nuevo.
    if inspect(target).attrs.material_id.history.has_changes():
        target.std_cost_per_unit = (
            _precio_estandar_vigente(connection, target.material_id)
            if target.material_id is not None
            else None
        )
        return
    if (
        target.std_cost_per_unit is None
        and target.material_id is not None
        and target.estado == "completed"
    ):
        target.std_cost_per_unit = _precio_estandar_vigente(connection, target.material_id)
