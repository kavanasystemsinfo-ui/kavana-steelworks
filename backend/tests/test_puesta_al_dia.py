"""T-189: al despertar, la demo avisa mientras registra las horas dormidas y deja de
avisar (con la caché limpia) en cuanto termina el primer relleno."""

import asyncio

import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.services import cache, simulador


@pytest.fixture(autouse=True)
def _estado_limpio():
    simulador.marcar_poniendo_al_dia(False)
    yield
    simulador.marcar_poniendo_al_dia(False)


def test_el_endpoint_dice_si_la_demo_se_esta_poniendo_al_dia():
    cliente = TestClient(app)  # sin lifespan: no arranca el simulador
    assert cliente.get("/api/v1/demo/estado").json() == {"poniendo_al_dia": False}
    simulador.marcar_poniendo_al_dia(True)
    assert cliente.get("/api/v1/demo/estado").json() == {"poniendo_al_dia": True}


@pytest.mark.parametrize("falla", [False, True])
def test_el_aviso_se_quita_tras_el_primer_relleno_aunque_falle(monkeypatch, falla):
    vistos = []

    async def con_bloqueo(trabajo, *args):
        if trabajo is simulador._relleno_en_sesion:
            vistos.append(simulador.poniendo_al_dia())  # durante el relleno sigue avisando
            if falla:
                raise RuntimeError("Neon no responde")
            return {"pasos": 3}
        return {}

    async def parar(_segundos):
        raise asyncio.CancelledError

    limpiezas = []
    monkeypatch.setattr(simulador, "_con_bloqueo", con_bloqueo)
    monkeypatch.setattr(simulador.asyncio, "sleep", parar)
    monkeypatch.setattr(cache, "clear_cache", lambda: limpiezas.append(1))
    simulador.marcar_poniendo_al_dia(True)

    with pytest.raises(asyncio.CancelledError):
        asyncio.run(simulador.bucle_simulador(5))

    assert vistos == [True]
    assert simulador.poniendo_al_dia() is False
    assert limpiezas == [1]
