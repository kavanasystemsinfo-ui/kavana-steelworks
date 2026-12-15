#!/bin/sh
# Arranca uvicorn (en local, antes migra y siembra con release.sh).
# La BD se crea desde Fly (fly postgres) y la URL llega en DATABASE_URL / STEELWORKS_DATABASE_URL.
set -e

# En Fly las migraciones y la siembra van en el release_command (una vez por despliegue,
# fly.toml), no en cada arranque en frío: STEELWORKS_MIGRAR_AL_ARRANCAR=0 (T-188).
# En local (docker compose) se siguen haciendo al arrancar.
if [ "${STEELWORKS_MIGRAR_AL_ARRANCAR:-1}" = "1" ]; then
  /release.sh
fi

echo "[entrypoint] arrancando uvicorn en 0.0.0.0:8000"
# --proxy-headers + --forwarded-allow-ips: tras el edge de Fly.io, request.client.host
# refleja la IP real del cliente (X-Forwarded-For) para que el rate limit sea efectivo.
# Trust boundary documentada en ADR-016: solo entra tráfico por el edge de Fly.
# El valor es configurable (FORWARDED_ALLOW_IPS); "*" sigue siendo válido porque
# el contenedor no expone puertos más allá del proxy de Fly.
FORWARDED_ALLOW_IPS="${FORWARDED_ALLOW_IPS:-*}"
exec uvicorn app.main:app --host 0.0.0.0 --port 8000 --proxy-headers --forwarded-allow-ips="$FORWARDED_ALLOW_IPS"
