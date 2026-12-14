"""workstations.consume_bobina: el puesto transforma material de bobina (T-187)

Solo los puestos donde entra la materia prima (corte, perfilado) vinculan
bobina. Los demás trabajan las piezas del paso anterior. Por defecto TRUE: se
mantiene la regla estricta D-018 hasta que el supervisor marque el puesto.

Revision ID: b5d1f3a7c2e8
Revises: a8c4e2f6b9d1
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "b5d1f3a7c2e8"
down_revision: str | Sequence[str] | None = "a8c4e2f6b9d1"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "workstations",
        sa.Column("consume_bobina", sa.Boolean(), nullable=False, server_default=sa.true()),
    )


def downgrade() -> None:
    op.drop_column("workstations", "consume_bobina")
