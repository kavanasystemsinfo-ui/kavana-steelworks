"""workstations_ritmos_anteriores: ritmos que tuvo cada puesto y hasta cuándo (T-216)

Solo añade una columna que admite nulos: un puesto sin cambios de ritmo queda a NULL.

Revision ID: d4a6b8c2e1f7
Revises: c7e2a9d4f1b6
Create Date: 2026-12-23 11:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "d4a6b8c2e1f7"
down_revision: Union[str, Sequence[str], None] = "c7e2a9d4f1b6"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("workstations", sa.Column("ritmos_anteriores", sa.JSON(), nullable=True))


def downgrade() -> None:
    op.drop_column("workstations", "ritmos_anteriores")
