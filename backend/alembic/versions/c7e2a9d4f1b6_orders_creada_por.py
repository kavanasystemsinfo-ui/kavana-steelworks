"""orders_creada_por: quién creó cada orden (T-211)

Solo añade una columna que admite nulos: las órdenes anteriores quedan sin autor.

Revision ID: c7e2a9d4f1b6
Revises: b5d1f3a7c2e8
Create Date: 2026-12-22 20:40:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "c7e2a9d4f1b6"
down_revision: Union[str, Sequence[str], None] = "b5d1f3a7c2e8"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "orders",
        sa.Column(
            "creada_por_user_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("users.id", name="fk_orders_creada_por"),
            nullable=True,
        ),
    )


def downgrade() -> None:
    op.drop_constraint("fk_orders_creada_por", "orders", type_="foreignkey")
    op.drop_column("orders", "creada_por_user_id")
