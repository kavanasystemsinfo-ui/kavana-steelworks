"""Textos internos del simulador que no deben verse en pantalla (T-211).

El simulador marca lo que escribe ("simulador demo", "Orden generada por el
simulador...") porque otras partes necesitan distinguirlo. El registro de
producción es inmutable, así que la marca no se borra: se quita al enseñarla.
Que los datos son de demostración ya lo dice el aviso fijo de la cabecera.
"""

import re

_ENTRE_PARENTESIS = re.compile(r"\s*\((?:simulador )?demo\)")
_NOTA_ORDEN = re.compile(r"^Orden generada por el simulador(?: \(demo\))?[.:]?\s*")


def sin_marca_demo(texto: str | None) -> str | None:
    """El texto sin la marca del simulador; None si no queda nada que decir."""
    if not texto:
        return None
    if texto.strip().lower() == "simulador demo":
        return None
    limpio = _NOTA_ORDEN.sub("", texto)
    limpio = _ENTRE_PARENTESIS.sub("", limpio).strip()
    return limpio[0].upper() + limpio[1:] if limpio else None
