"""order_lines: estándar con fecha (std_cost_per_unit)

Revision ID: a8c4e2f6b9d1
Revises: f1a2b3c4d5e6
Create Date: 2026-12-14 12:00:00.000000

Guarda en cada línea el €/kg estándar vigente del material para que el
estimado y la desviación no cambien cuando se edita Material.cost_per_unit.

Datos existentes: no hay histórico de precios estándar, así que se rellena con
el precio actual del material (solo si es > 0). Ninguna cifra mostrada cambia
con la migración; desde aquí, cada línea queda fijada a ese valor.
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "a8c4e2f6b9d1"
down_revision: Union[str, Sequence[str], None] = "f1a2b3c4d5e6"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


RELLENO_SQL = """
UPDATE order_lines
SET std_cost_per_unit = (
    SELECT m.cost_per_unit FROM materials m
    WHERE m.id = order_lines.material_id AND m.cost_per_unit > 0
)
WHERE material_id IS NOT NULL AND std_cost_per_unit IS NULL
"""


def upgrade() -> None:
    """Upgrade schema."""
    op.add_column("order_lines", sa.Column("std_cost_per_unit", sa.Numeric(14, 4), nullable=True))
    op.execute(RELLENO_SQL)


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_column("order_lines", "std_cost_per_unit")
