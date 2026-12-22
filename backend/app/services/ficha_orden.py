"""Ficha de trazabilidad de una orden (T-045).

Une en una sola respuesta lo que hoy está repartido: el registro inmutable de
producción (ProductionLog), las vinculaciones y altas de bobina, las paradas,
las incidencias y la creación de la orden. Devuelve:

- ``resumen``: piezas, merma, kilos por bobina, personas y paradas.
- ``recorrido``: los puestos de la orden, en su orden, y dentro de cada uno las
  sesiones de trabajo (quién, turno, de qué hora a qué hora, piezas, bobinas, controles).
- ``linea_tiempo``: eventos de más reciente a más antiguo, cada uno con su
  categoría (produccion, calidad, bobina, parada, incidencia, estado) para poder
  filtrar en pantalla.

Solo lectura. Todo se filtra por ``tenant_id``.
"""

from __future__ import annotations

from collections import defaultdict
from datetime import UTC, datetime

from sqlalchemy import or_, select
from sqlalchemy.orm import Session, joinedload, selectinload

from app.models import (
    Incidencia,
    MaterialConsumo,
    MaterialTransaction,
    Order,
    OrderLine,
    Parada,
    ProductionLog,
    StockItem,
    User,
    Workstation,
)
from app.models.parada import MOTIVOS_PARADA
from app.models.quality import QualityRecord
from app.services.ficha_puesto import agrupar_sesiones
from app.services.shifts import turno_desde
from app.services.textos_demo import sin_marca_demo

CATEGORIAS = ("produccion", "calidad", "bobina", "parada", "incidencia", "estado")

_TITULOS_ACCION = {
    "start": "Inicio de línea",
    "pause": "Pausa",
    "resume": "Reanudación",
    "finish": "Línea terminada",
    "stopped": "Parada",
    "setup_start": "Inicio de preparación",
    "setup_finish": "Fin de preparación",
    "close_shift": "Cierre de turno",
}

_ESTADOS_INCIDENCIA = {
    "abierta": "abierta",
    "en_revision": "en revisión",
    "resuelta": "resuelta",
    "cerrada": "cerrada",
}
_TIPOS_INCIDENCIA = {"maquina": "máquina", "material": "material", "seguridad": "seguridad",
                     "otro": "otro tipo"}

_MOTIVOS_MERMA = {
    "fin_bobina": "fin de bobina",
    "cierre_turno": "cierre de turno",
    "cierre_sin_medir": "cierre de jornada sin medir",
}


def _num(valor) -> float:
    return float(valor) if valor is not None else 0.0


def _aware(ts: datetime | None) -> datetime | None:
    if ts is None:
        return None
    return ts if ts.tzinfo is not None else ts.replace(tzinfo=UTC)


def _fmt(valor: float, decimales: int = 1) -> str:
    """Número en formato español (1.234,5), sin ceros de sobra."""
    texto = f"{valor:,.{decimales}f}"
    if "." in texto:
        texto = texto.rstrip("0").rstrip(".")
    return texto.replace(",", "_").replace(".", ",").replace("_", ".")


def _evento(
    id_: str,
    ts: datetime,
    categoria: str,
    titulo: str,
    detalle: str = "",
    quien: str | None = None,
    cantidad: float | None = None,
    unidad: str | None = None,
    puesto: str | None = None,
) -> dict:
    return {
        "id": id_,
        "timestamp": _aware(ts).isoformat(),
        "categoria": categoria,
        "titulo": titulo,
        "detalle": detalle,
        "quien": quien,
        "turno": turno_desde(ts),
        "puesto": puesto,
        "cantidad": cantidad,
        "unidad": unidad,
    }


def _evento_de_log(log: ProductionLog) -> dict:
    meta = dict(log.metadata_ or {})
    quien = log.operator.name if log.operator is not None else None
    cantidad = _num(log.quantity)
    bobina = meta.get("activeCoilCode")
    razon = meta.get("reason")
    detalle: list[str] = []

    if log.action == "produce":
        if bobina:
            detalle.append(f"bobina {bobina}")
        if meta.get("consumedAmount"):
            detalle.append(f"{_fmt(_num(meta['consumedAmount']), 2)} kg consumidos")
        if meta.get("efficiency") is not None:
            detalle.append(f"{_fmt(_num(meta['efficiency']), 1)} uds/h")
        nota = sin_marca_demo(meta.get("observaciones"))
        if nota:
            detalle.append(nota)
        return _evento(
            f"log-{log.id}", log.timestamp, "produccion", "Producción", " · ".join(detalle),
            quien, cantidad, "uds",
        )

    if log.action == "scrap":
        if razon in _MOTIVOS_MERMA:
            base = f"Merma de bobina {bobina}" if bobina else "Merma de bobina"
            detalle.append(_MOTIVOS_MERMA[razon])
            if meta.get("merma_cost") is not None:
                detalle.append(f"{_fmt(_num(meta['merma_cost']), 2)} €")
            return _evento(
                f"log-{log.id}", log.timestamp, "bobina", base, " · ".join(detalle),
                quien, cantidad, "kg",
            )
        return _evento(
            f"log-{log.id}", log.timestamp, "produccion", "Chatarra", "", quien, cantidad, "kg"
        )

    if log.action == "finish" and razon == "retirar_pico":
        titulo = f"Pico retirado de la bobina {bobina}" if bobina else "Pico retirado"
        return _evento(
            f"log-{log.id}", log.timestamp, "bobina", titulo,
            "devuelto a Retales", quien, cantidad, "kg",
        )

    if log.action == "quality_check":
        estado = meta.get("status")
        if meta.get("manufacturingModel"):
            detalle.append(str(meta["manufacturingModel"]))
        if meta.get("measurementsCount") is not None:
            n = meta["measurementsCount"]
            detalle.append(f"{n} {'medición' if n == 1 else 'mediciones'}")
        estado = {"approved": "conforme", "rejected": "no conforme"}.get(estado, estado)
        titulo = "Autocontrol de calidad" + (f": {estado}" if estado else "")
        return _evento(
            f"log-{log.id}", log.timestamp, "calidad", titulo, " · ".join(detalle), quien
        )

    if log.action == "setup_start" and razon == "salto_pico":
        detalle.append(f"motivo: {meta.get('motivo_texto') or meta.get('motivo')}")
        if meta.get("picos_omitidos"):
            detalle.append("picos sin usar: " + ", ".join(str(c) for c in meta["picos_omitidos"]))
        titulo = f"Bobina nueva {bobina} con picos disponibles" if bobina else (
            "Bobina nueva con picos disponibles"
        )
        return _evento(
            f"log-{log.id}", log.timestamp, "bobina", titulo, " · ".join(detalle), quien
        )

    titulo = _TITULOS_ACCION.get(log.action, log.action)
    if meta.get("reason"):
        detalle.append(f"motivo: {meta['reason']}")
    return _evento(f"log-{log.id}", log.timestamp, "estado", titulo, " · ".join(detalle), quien)


def _recorrido(db: Session, tenant_id, orden, lineas, logs, nombre_puesto) -> list[dict]:
    """Los pasos de la orden con las sesiones de trabajo de cada uno, en orden cronológico."""
    controles = list(
        db.scalars(
            select(QualityRecord)
            .where(QualityRecord.tenant_id == tenant_id, QualityRecord.order_id == orden.id)
            .options(selectinload(QualityRecord.measurements))
        )
    )
    por_linea: dict = defaultdict(list)
    for lg in sorted(logs, key=lambda x: _aware(x.timestamp)):
        por_linea[lg.line_id].append(lg)
    pasos = []
    for ln in lineas:
        filas = [(lg, orden.numero, ln.linea_numero) for lg in por_linea[ln.id]]
        sesiones = agrupar_sesiones(
            filas, [c for c in controles if c.workstation_id == ln.workstation_id]
        )
        sesiones.reverse()  # dentro del paso se lee como ocurrió
        pasos.append(
            {
                "linea": ln.linea_numero,
                "puesto": ln.workstation_id,
                "nombre": nombre_puesto.get(ln.workstation_id),
                "estado": ln.estado,
                "producidas": _num(ln.produced_quantity),
                "total": _num(ln.total_quantity),
                "sesiones": sesiones,
            }
        )
    return pasos


def _durante_el_trabajo(parada: Parada, recorrido: list[dict]) -> bool:
    """Si la parada empezó mientras alguien trabajaba en esta orden en ese puesto."""
    inicio = _aware(parada.inicio)
    return any(
        paso["puesto"] == parada.puesto
        and datetime.fromisoformat(s["inicio"]) <= inicio <= datetime.fromisoformat(s["fin"])
        for paso in recorrido
        for s in paso["sesiones"]
    )


def ficha_orden(db: Session, tenant_id, order_id) -> dict | None:
    """Ficha completa de la orden, o None si no existe o es de otro tenant."""
    orden = db.get(Order, order_id)
    if orden is None or orden.tenant_id != tenant_id:
        return None

    lineas = list(
        db.scalars(
            select(OrderLine).where(OrderLine.order_id == orden.id).order_by(OrderLine.linea_numero)
        ).all()
    )
    logs = list(
        db.scalars(
            select(ProductionLog)
            .where(ProductionLog.tenant_id == tenant_id, ProductionLog.order_id == orden.id)
            .options(joinedload(ProductionLog.operator))
        ).all()
    )
    consumos = list(
        db.scalars(
            select(MaterialConsumo).where(
                MaterialConsumo.tenant_id == tenant_id, MaterialConsumo.order_id == orden.id
            )
        ).all()
    )
    nombre_puesto = {
        w.code: w.name
        for w in db.scalars(
            select(Workstation).where(
                Workstation.tenant_id == tenant_id,
                Workstation.code.in_({ln.workstation_id for ln in lineas if ln.workstation_id}),
            )
        )
    }
    recorrido = _recorrido(db, tenant_id, orden, lineas, logs, nombre_puesto)
    # Una parada puede no llevar orden (cambio de color en pintura): cuenta si pilló al
    # puesto mientras trabajaba en esta
    paradas = [
        p
        for p in db.scalars(
            select(Parada).where(
                Parada.tenant_id == tenant_id,
                or_(
                    Parada.order_id == orden.id,
                    Parada.order_id.is_(None) & Parada.puesto.in_(nombre_puesto),
                ),
            )
        )
        if p.order_id == orden.id or _durante_el_trabajo(p, recorrido)
    ]
    incidencias = list(
        db.scalars(
            select(Incidencia).where(
                Incidencia.tenant_id == tenant_id, Incidencia.order_id == orden.id
            )
        ).all()
    )
    # Vinculación de bobinas: queda en el kardex (MaterialTransaction), que es lo que
    # escribe siempre el flujo de planta al vincular.
    vinculos = list(
        db.scalars(
            select(MaterialTransaction).where(
                MaterialTransaction.tenant_id == tenant_id,
                MaterialTransaction.orden_id == orden.id,
                MaterialTransaction.tipo == "salida_produccion",
                MaterialTransaction.motivo.contains("Bobina vinculada"),
            )
        ).all()
    )

    ids_usuarios = (
        {p.operario_id for p in paradas}
        | {i.operario_id for i in incidencias}
        | {v.realizado_por for v in vinculos if v.realizado_por}
        | ({orden.creada_por_user_id} if orden.creada_por_user_id else set())
    )
    nombres = {
        u.id: u.name
        for u in db.scalars(select(User).where(User.id.in_(ids_usuarios))).all()
    } if ids_usuarios else {}

    # Bobinas implicadas: las que consumieron material y las vinculadas
    ids_bobinas = {c.stock_item_id for c in consumos if c.stock_item_id} | {
        v.stock_item_id for v in vinculos
    }
    bobinas = {
        b.id: b
        for b in db.scalars(select(StockItem).where(StockItem.id.in_(ids_bobinas))).all()
        if b.tenant_id == tenant_id
    } if ids_bobinas else {}
    ids_creadores = {b.creada_por_user_id for b in bobinas.values() if b.creada_por_user_id} | {
        b.verificada_por_user_id for b in bobinas.values() if b.verificada_por_user_id
    }
    ids_creadores -= set(nombres)
    if ids_creadores:
        nombres.update(
            {u.id: u.name for u in db.scalars(select(User).where(User.id.in_(ids_creadores))).all()}
        )

    # ---------------- Resumen ----------------
    ultima = lineas[-1] if lineas else None
    piezas_producidas = _num(ultima.produced_quantity) if ultima else 0.0
    piezas_objetivo = _num(ultima.total_quantity) if ultima else 0.0

    merma_kg = sum(_num(lg.quantity) for lg in logs if lg.action == "scrap")

    kg_por_bobina: dict = defaultdict(lambda: {"kg": 0.0, "lote": None, "coil_id": None})
    for c in consumos:
        if c.unit != "kg":
            continue
        clave = c.stock_item_id or f"sin-bobina-{c.lote}"
        fila = kg_por_bobina[clave]
        fila["kg"] += _num(c.consumed_quantity)
        fila["lote"] = c.lote
        fila["stock_item_id"] = str(c.stock_item_id) if c.stock_item_id else None
    por_bobina = []
    for clave, fila in kg_por_bobina.items():
        b = bobinas.get(clave) if not isinstance(clave, str) else None
        por_bobina.append(
            {
                "stock_item_id": fila.get("stock_item_id"),
                "coil_id": b.coil_id if b else None,
                "lote": b.lote if b else fila["lote"],
                "kg": round(fila["kg"], 2),
                "origen": b.origen if b else None,
                "pendiente_verificacion": bool(b.pendiente_verificacion) if b else False,
            }
        )
    por_bobina.sort(key=lambda f: -f["kg"])

    personas_map: dict = {}
    for lg in logs:
        if lg.operator is None:
            continue
        p = personas_map.setdefault(
            lg.operator.id, {"id": str(lg.operator.id), "nombre": lg.operator.name,
                             "eventos": 0, "piezas": 0.0}
        )
        p["eventos"] += 1
        if lg.action == "produce":
            p["piezas"] += _num(lg.quantity)
    personas = sorted(personas_map.values(), key=lambda p: -p["eventos"])

    ahora = datetime.now(UTC)
    paradas_cerradas_min = 0.0
    paradas_abiertas = 0
    for p in paradas:
        if p.fin is not None:
            paradas_cerradas_min += max((_aware(p.fin) - _aware(p.inicio)).total_seconds(), 0) / 60
        else:
            paradas_abiertas += 1
    # Una incidencia también para el puesto: cuenta lo que declaró quien la cerró
    paradas_cerradas_min += sum(_num(i.tiempo_parada_min) for i in incidencias)

    eficiencias = [
        float(m["efficiency"])
        for m in (dict(lg.metadata_ or {}) for lg in logs if lg.action == "produce")
        if m.get("efficiency") is not None
    ]

    resumen = {
        "numero": orden.numero,
        "estado": orden.estado,
        "cliente": orden.cliente,
        "fecha_entrega": _aware(orden.fecha_entrega).isoformat() if orden.fecha_entrega else None,
        "piezas_producidas": round(piezas_producidas, 2),
        "piezas_objetivo": round(piezas_objetivo, 2),
        "merma_kg": round(merma_kg, 2),
        "kg_consumidos": round(sum(f["kg"] for f in por_bobina), 2),
        "kg_por_bobina": por_bobina,
        "personas": personas,
        "paradas_minutos": round(paradas_cerradas_min, 1),
        "paradas_abiertas": paradas_abiertas,
        "incidencias": len(incidencias),
        "eficiencia_media_uds_h": round(sum(eficiencias) / len(eficiencias), 1)
        if eficiencias
        else None,
        "lineas": [
            {
                "numero": ln.linea_numero,
                "puesto": ln.workstation_id,
                "estado": ln.estado,
                "producidas": _num(ln.produced_quantity),
                "total": _num(ln.total_quantity),
            }
            for ln in lineas
        ],
        "generada_en": ahora.isoformat(),
    }

    # ---------------- Línea de tiempo ----------------
    puesto_de = {ln.id: ln.workstation_id for ln in lineas}
    eventos: list[dict] = [
        {**_evento_de_log(lg), "puesto": puesto_de.get(lg.line_id)} for lg in logs
    ]

    eventos.append(
        _evento(
            f"orden-{orden.id}", orden.created_at, "estado", "Orden creada",
            f"cliente {orden.cliente}" if orden.cliente else "",
            nombres.get(orden.creada_por_user_id),
        )
    )

    for v in vinculos:
        b = bobinas.get(v.stock_item_id)
        codigo = b.coil_id if b else "?"
        eventos.append(
            _evento(
                f"vinculo-{v.id}", v.created_at, "bobina", f"Bobina {codigo} vinculada",
                f"carga de {_fmt(_num(v.cantidad), 1)} kg a la orden",
                nombres.get(v.realizado_por),
                puesto=puesto_de.get(v.linea_orden_id),
            )
        )

    for b in bobinas.values():
        if b.origen == "alta_manual":
            quien = nombres.get(b.creada_por_user_id)
            donde = b.alta_ubicacion or "ubicación sin indicar"
            estado = "pendiente de verificar" if b.pendiente_verificacion else "verificada"
            eventos.append(
                _evento(
                    f"alta-{b.id}", b.created_at, "bobina",
                    f"Bobina {b.coil_id} dada de alta a mano",
                    f"en {donde} · {estado}", quien, _num(b.cantidad_inicial), "kg",
                )
            )
        if b.verificada_en is not None:
            eventos.append(
                _evento(
                    f"verif-{b.id}", b.verificada_en, "bobina",
                    f"Bobina {b.coil_id} verificada", "", nombres.get(b.verificada_por_user_id),
                )
            )

    for p in paradas:
        quien = nombres.get(p.operario_id)
        detalle = [f"motivo: {MOTIVOS_PARADA.get(p.motivo, p.motivo)}"]
        if p.nota:
            detalle.append(p.nota)
        if p.fin is not None:
            minutos = max((_aware(p.fin) - _aware(p.inicio)).total_seconds(), 0) / 60
            detalle.append(f"duró {_fmt(minutos, 0)} min")
        else:
            detalle.append("sigue abierta")
        eventos.append(
            _evento(f"parada-{p.id}", p.inicio, "parada", f"Parada en {p.puesto}",
                    " · ".join(detalle), quien, puesto=p.puesto)
        )

    for i in incidencias:
        detalle = [i.descripcion]
        if i.estado:
            detalle.append(_ESTADOS_INCIDENCIA.get(i.estado, i.estado))
        if i.tiempo_parada_min:
            detalle.append(f"{_fmt(_num(i.tiempo_parada_min), 0)} min de parada")
        eventos.append(
            _evento(f"inc-{i.id}", i.created_at, "incidencia",
                    f"Incidencia de {_TIPOS_INCIDENCIA.get(i.tipo, i.tipo)}",
                    " · ".join(detalle), nombres.get(i.operario_id), puesto=i.puesto or None)
        )

    eventos.sort(key=lambda e: e["timestamp"], reverse=True)
    return {
        "resumen": resumen,
        "recorrido": recorrido,
        "linea_tiempo": eventos,
        "categorias": list(CATEGORIAS),
    }

