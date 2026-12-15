#!/bin/sh
# Migraciones Alembic y siembra idempotente de la demo. En Fly corre como
# release_command al desplegar; si falla, Fly cancela el despliegue (T-188).
set -e

echo "[entrypoint] aplicando migraciones..."
alembic upgrade head

echo "[entrypoint] sembrando datos demo (idempotente)..."
python - <<'PY'
from sqlalchemy.orm import Session
from app.core.database import engine
from app.services.seed_demo import seed_demo
from app.services.seed_estanterias import seed_estanterias

with Session(engine) as db:
    resultado = seed_demo(db)
    print(f"[seed] created={resultado['created']} tenant={resultado['tenant']}")
    # Sin reparaciones: las hace el simulador con la API ya arrancada (T-186)
    resultado2 = seed_estanterias(db, reparar=False)
    print(f"[seed-estanterias] created={resultado2['created']} tenant={resultado2['tenant']}")
PY
