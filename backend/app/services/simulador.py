"""Simulador de planta para la demo (adopción del simulador cron del legacy).

Una demo con todo a cero parece muerta; una con cifras inventadas miente.
El simulador hace lo que haría un operario, con los MISMOS servicios:
vincula una bobina (link_coil) y registra producción (record_production).
Así cada dato pasa por las mismas reglas, guardias y trazabilidad que en
planta, y queda marcado en el ProductionLog con source=simulador.

Solo actúa sobre el tenant demo (buscar_tenant_demo). Un tick:
0. Reposición para que la demo no se agote: si quedan menos de
   ORDENES_ACTIVAS_MIN órdenes activas, lanza una nueva copiando una
   completada (número de la secuencia real); si un material no tiene bobina
   libre, recibe una nueva igual a la última (receive_coil, con su kardex).
   Cambio de bobina (T-212): montar una bobina distinta de la última del puesto para la
   máquina de 10 a 20 min y queda como parada del operario (motivo ajustes).
1. Si un puesto no tiene línea en curso, arranca la siguiente pendiente.
   Cierre de turno: la bobina usada en el turno anterior se mide (radio) y
   sigue montada; la chatarra queda en ese turno.
2. A cada línea en curso sin bobina le vincula la bobina FIFO de su material.
3. Registra piezas: si el puesto tiene ritmo nominal, entre el 80 % y el 100 %
   de su ritmo en el intervalo del tick; si no, unas pocas (1-4).
Desperdicio (balance de masa, Jorge 28-10): como en planta, no todo lo que
sale de la bobina acaba en piezas registradas; el simulador pierde un 2-6 %
por bobina que el sistema solo ve al medir (cierre de turno o fin de bobina).
Lo que el sistema rechace (guardia de kilos, WIP) se salta y se informa: el
simulador nunca fuerza datos.

Programación (ADR-021): bucle dentro del backend (bucle_simulador), activado
con STEELWORKS_SIMULADOR_MINUTOS > 0 y solo en horario laboral de planta
(domingo 22:00 a viernes 22:00, turnos A/B/C). Corre mientras la máquina está
despierta, es decir, cuando alguien usa la demo. Un tick suelto a mano:
    python -m app.services.simulador

Al despertar la máquina (rellenar_hueco): recupera el hueco desde la última producción
(máx. 7 días y desde el inicio de la semana de producción) repitiendo el tick por
tramos de tiempo simulado, con la hora del registro dentro del tramo. Pasa por los
mismos servicios que un operario, así que stock, kardex y costes cuadran.
"""

import asyncio
import hashlib
import logging
import math
import random
import time
import uuid
from datetime import UTC, datetime, timedelta
from decimal import ROUND_DOWN, Decimal

from sqlalchemy import func, or_, select, text
from sqlalchemy.orm import Session, selectinload

from app.models import (
    MaterialTransaction,
    Order,
    OrderLine,
    Parada,
    ProductionLog,
    StockItem,
    User,
    Workstation,
)
from app.services import cache
from app.services.medicion import OBSERVACION_SIMULADOR, _utc
from app.services.plazos import horas_previstas
from app.services.production import _calcular_kg_por_pieza
from app.services.seed_catalogo_planta import PESO_BOBINA
from app.services.seed_planta import (
    EMAIL_FIJO,
    OPERARIOS,
    PIEZAS_POR_PUESTO,
    PUESTOS_ENTRADA_SIN_BOBINA,
    operario_de,
)
from app.services.shifts import TZ_PLANTA, en_horario_laboral, sumar_horas_laborables

MINUTOS_POR_PIEZA = Decimal("3")
# Una orden de fabricación lleva cientos de piezas (Jorge, 14-12). Las pequeñas
# solo son repasos: piezas con defecto que vuelven a soldadura.
PIEZAS_ORDEN = (200, 600)
PIEZAS_REPASO = (20, 60)
PROB_REPASO = 0.12
PUESTO_REPASO = "ROB-1"
MARCA_REPASO = "repaso"
ORDENES_ACTIVAS_MIN = 7
# En planta, en cuanto el corte o una perfiladora acaban su orden se les lanza la
# siguiente: no esperan a que salga otra orden entera por expedición (T-188). El tope
# evita acumular órdenes sin fin delante del cuello de botella.
ORDENES_ACTIVAS_MAX = 9

# Con una semana de plazo ninguna orden peligra nunca y el panel no enseña nada. Siempre
# hay una (solo una) con la fecha justa: lo que tardará, cola incluida, más un 15 %.
ANTELACION_LANZAMIENTO = timedelta(minutes=5)
RESOLUCION_INCIDENCIA = "Resuelta en planta."
NOTA_APURADA = "Orden generada por el simulador (demo): plazo apurado."
MARGEN_APURADO = 1.15

# Solo las órdenes de la propia demo (simulador y semillas) las mueve el simulador.
# Una orden creada a mano por un visitante (formulario del supervisor) no lleva estas
# notas y se queda como está: así el operario puede verla y trabajarla (T-095).
MARCAS_ORDEN_DEMO = (
    "Orden generada por el simulador",
    "Orden de demostración",
    "Orden del catalogo",
    "Plantilla de flujo",
)


def _es_orden_de_demo():
    """Condición SQL: la orden es de la demo y no creada a mano."""
    return or_(*(Order.notas.startswith(m) for m in MARCAS_ORDEN_DEMO))

logger = logging.getLogger(__name__)


# Estructura de las plantillas (qué puestos pisa cada orden completada). Se guarda en memoria
# porque es casi estática: se vuelve a leer si caduca o si cambia el número de plantillas.
# Evita traer cientos de órdenes y líneas en cada tick (la transferencia de Neon es limitada).
PLANTILLAS_TTL_S = 3600
# tenant_id -> (instante, n_plantillas, {order_id: frozenset(puestos)})
_plantillas_cache: dict = {}
# order_id -> {(puesto, modelo)}: qué se fabrica, para repartir por producto
_receta_plantilla: dict = {}


def _condicion_plantilla(tenant_id):
    return (
        Order.tenant_id == tenant_id,
        Order.estado == "completed",
        Order.cliente != "Cliente demo",
        _es_orden_de_demo(),
        ~Order.notas.contains(MARCA_REPASO),
    )


def _estructura_plantillas(db: Session, tenant_id) -> dict:
    """{order_id: frozenset(workstation_id)} de las plantillas, con una caché de 1 h."""
    n_plantillas = db.scalar(
        select(func.count()).select_from(Order).where(*_condicion_plantilla(tenant_id))
    )
    ahora = time.monotonic()
    hit = _plantillas_cache.get(tenant_id)
    if hit and hit[1] == n_plantillas and ahora - hit[0] < PLANTILLAS_TTL_S:
        return hit[2]
    filas = db.execute(
        select(Order.id, OrderLine.workstation_id, OrderLine.modelo_id)
        .join(OrderLine, OrderLine.order_id == Order.id)
        .where(*_condicion_plantilla(tenant_id))
        .order_by(Order.created_at.asc(), Order.id)
    ).all()
    puestos: dict = {}
    recetas: dict = {}
    for order_id, puesto, modelo_id in filas:
        puestos.setdefault(order_id, set()).add(puesto)
        recetas.setdefault(order_id, set()).add((puesto, modelo_id))
    _receta_plantilla.update({oid: frozenset(r) for oid, r in recetas.items()})
    estructura = {oid: frozenset(ws) for oid, ws in puestos.items()}
    _plantillas_cache[tenant_id] = (ahora, n_plantillas, estructura)
    return estructura


def _hay_apurada(db: Session, tenant_id) -> bool:
    return (
        db.scalar(
            select(Order.id)
            .where(
                Order.tenant_id == tenant_id,
                Order.estado == "active",
                Order.notas == NOTA_APURADA,
            )
            .limit(1)
        )
        is not None
    )


def _reponer_ordenes(
    db: Session, tenant_id, rng: random.Random, ahora: datetime | None = None
) -> list[str]:
    """Lanza órdenes nuevas copiando completadas hasta tener el mínimo activo.

    Ligera con la base: en régimen normal (ya hay órdenes activas de sobra) solo hace un
    COUNT. Si hay que reponer, elige la plantilla con la estructura en memoria y carga
    únicamente la elegida.

    `ahora` es la hora simulada: al rellenar un hueco, la orden se crea antes de trabajarla.
    """
    ahora = _aware(ahora or datetime.now(UTC))
    from app.services.sequences import next_sequence

    n_activas = (
        db.scalar(
            select(func.count())
            .select_from(Order)
            .where(Order.tenant_id == tenant_id, Order.estado == "active", _es_orden_de_demo())
        )
        or 0
    )
    faltan = ORDENES_ACTIVAS_MIN - n_activas
    # Puestos de cabecera (los que transforman la bobina) sin ninguna orden por hacer
    cabeceras_libres: set = set()
    if n_activas < ORDENES_ACTIVAS_MAX:
        pendientes = (
            select(OrderLine.workstation_id)
            .join(Order, Order.id == OrderLine.order_id)
            .where(
                Order.tenant_id == tenant_id,
                Order.estado == "active",
                OrderLine.estado != "completed",
            )
        )
        cabeceras_libres = set(
            db.scalars(
                select(Workstation.code).where(
                    Workstation.tenant_id == tenant_id,
                    Workstation.is_active.is_(True),
                    or_(
                        Workstation.consume_bobina.is_(True),
                        Workstation.code.in_(PUESTOS_ENTRADA_SIN_BOBINA),
                    ),
                    Workstation.code.not_in(pendientes),
                )
            )
        )
    if faltan <= 0 and not cabeceras_libres:
        return []
    activos = {
        w.code
        for w in db.scalars(
            select(Workstation).where(
                Workstation.tenant_id == tenant_id, Workstation.is_active.is_(True)
            )
        )
    }
    plantillas = {
        oid: ws for oid, ws in _estructura_plantillas(db, tenant_id).items() if ws and ws <= activos
    }
    # Solo cuentan las cabeceras que alguna plantilla sabe usar
    cabeceras_libres &= set().union(*plantillas.values()) if plantillas else set()
    sin_bobina = {
        w.code
        for w in db.scalars(
            select(Workstation).where(
                Workstation.tenant_id == tenant_id, Workstation.consume_bobina.is_(False)
            )
        )
    }
    ocupados = {
        ln.workstation_id
        for o in db.scalars(
            select(Order)
            .where(Order.tenant_id == tenant_id, Order.estado == "active", _es_orden_de_demo())
            .options(selectinload(Order.lines))
        )
        for ln in o.lines
        if ln.estado != "completed"
    }
    lanzar = min(max(faltan, len(cabeceras_libres)), ORDENES_ACTIVAS_MAX - n_activas)
    acciones = []
    for _ in range(lanzar):
        if not plantillas:
            break
        # Primero se da trabajo a una cabecera parada; si no hay, la plantilla que menos
        # puestos ya ocupados pisa (así se reparte el trabajo por la planta)
        candidatas = {
            oid: ws for oid, ws in plantillas.items() if ws & cabeceras_libres
        } or plantillas
        # Los pasos posteriores (soldar, pintar) hacen cola y no cuentan: si contaran,
        # una pieza que acaba en pintura no saldría nunca (el puntal de 80, T-192)
        de_paso = sin_bobina - set(PUESTOS_ENTRADA_SIN_BOBINA)
        pisados = {oid: len((ws & ocupados) - de_paso) for oid, ws in candidatas.items()}
        minimo = min(pisados.values())
        # Primero se sortea qué fabricar y luego la plantilla: si no, la pieza con más
        # órdenes terminadas copiadas acaba dejando sin turno a las demás
        por_receta: dict = {}
        for oid, n in pisados.items():
            if n == minimo:
                por_receta.setdefault(_receta_plantilla.get(oid), []).append(oid)
        elegida = rng.choice(rng.choice(list(por_receta.values())))
        plantilla = db.scalar(
            select(Order).where(Order.id == elegida).options(selectinload(Order.lines))
        )
        if plantilla is None or not plantilla.lines:
            _plantillas_cache.pop(tenant_id, None)  # la plantilla ya no existe: releer
            break
        para_cabecera = bool(plantillas[elegida] & cabeceras_libres)
        ocupados |= {ln.workstation_id for ln in plantilla.lines}
        cabeceras_libres -= plantillas[elegida]
        lineas_plantilla = sorted(plantilla.lines, key=lambda x: x.linea_numero)
        # Un repaso no da trabajo a la cabecera: solo cuando se repone por mínimo
        repaso = (
            not para_cabecera and PUESTO_REPASO in activos and rng.random() < PROB_REPASO
        )
        if repaso:
            # El repaso sale de una plantilla que pase por el puesto de repaso
            con_repaso = [oid for oid, ws in plantillas.items() if PUESTO_REPASO in ws]
            origen = plantilla
            if PUESTO_REPASO not in plantillas[elegida] and con_repaso:
                origen = db.scalar(
                    select(Order)
                    .where(Order.id == con_repaso[0])
                    .options(selectinload(Order.lines))
                )
            base = next(
                (ln for ln in origen.lines if ln.workstation_id == PUESTO_REPASO), None
            )
            repaso = base is not None
            if repaso:
                plantilla = origen
        if repaso:
            lineas_plantilla = [base]
            piezas = Decimal(rng.randint(*PIEZAS_REPASO))
            notas = (
                "Orden generada por el simulador (demo): repaso de piezas con "
                "defecto de soldadura devueltas por calidad."
            )
        else:
            minimo_pzs, maximo_pzs = PIEZAS_POR_PUESTO.get(
                lineas_plantilla[0].workstation_id, PIEZAS_ORDEN
            )
            piezas = Decimal(rng.randrange(minimo_pzs, maximo_pzs + 1, 10))
            notas = "Orden generada por el simulador (demo)."
        orden = Order(
            tenant_id=tenant_id,
            numero=next_sequence(db, tenant_id, "order"),
            estado="active",
            cliente=plantilla.cliente,
            fecha_entrega=ahora + timedelta(days=7),
            notas=notas,
            creada_por_user_id=_supervisor_demo(db, tenant_id),
        )
        # La bobina se vincula 1 min antes de la primera pieza: la orden ya tiene que existir
        orden.created_at = ahora.astimezone(UTC) - ANTELACION_LANZAMIENTO
        db.add(orden)
        db.flush()
        for numero, ln in enumerate(lineas_plantilla, start=1):
            # Solo el paso que transforma la bobina lleva objetivo de material
            # (escalado a las piezas nuevas); los demás trabajan sus piezas
            objetivo = None
            if (
                not repaso
                and ln.workstation_id not in sin_bobina
                and ln.target_material_qty
                and ln.total_quantity
            ):
                objetivo = (ln.target_material_qty / ln.total_quantity * piezas).quantize(
                    Decimal("0.0001")
                )
            db.add(
                OrderLine(
                    order_id=orden.id,
                    linea_numero=numero,
                    product_id=ln.product_id,
                    modelo_id=ln.modelo_id,
                    material_id=ln.material_id,
                    workstation_id=ln.workstation_id,
                    estado="pending",
                    total_quantity=piezas,
                    meters_per_piece=ln.meters_per_piece,
                    target_material_qty=objetivo,
                    target_material_unit=ln.target_material_unit if objetivo else None,
                )
            )
        if not repaso and not _hay_apurada(db, tenant_id):
            db.flush()
            horas = horas_previstas(db, tenant_id).get(orden.id)
            if horas:
                orden.fecha_entrega = sumar_horas_laborables(
                    ahora, horas * MARGEN_APURADO
                )
                orden.notas = NOTA_APURADA
        db.commit()
        tipo = "repaso" if repaso else "copia"
        acciones.append(f"lanza {orden.numero} ({tipo} de {plantilla.numero}, {piezas} uds)")
    return acciones


def _supervisor_demo(db: Session, tenant_id):
    """Quien lanza las órdenes de la demo: el supervisor de la planta."""
    return db.scalar(
        select(User.id).where(User.tenant_id == tenant_id, User.email == "supervisor@demo.local")
    )


def _codigos_bobina(db: Session, tenant_id, material_code: str, momento: datetime):
    """Código y lote de una bobina recibida, como los etiquetaría el almacén.

    Código: material, día de entrada y número de ese día (``CH-EST-08-221226-01``).
    Lote: correlativo del día para toda la planta (``LT-221226-001``).
    """
    dia = _utc(momento).astimezone(TZ_PLANTA).strftime("%d%m%y")

    def siguiente(columna, prefijo: str, cifras: int) -> str:
        usados = db.scalars(
            select(columna).where(
                StockItem.tenant_id == tenant_id, columna.startswith(prefijo, autoescape=True)
            )
        )
        numeros = [int(c[len(prefijo):]) for c in usados if c[len(prefijo):].isdigit()]
        return f"{prefijo}{max(numeros, default=0) + 1:0{cifras}d}"

    return (
        siguiente(StockItem.coil_id, f"{material_code}-{dia}-", 2),
        siguiente(StockItem.lote, f"LT-{dia}-", 3),
    )


def _reponer_bobina(
    db: Session, tenant_id, material_id, user_id, momento: datetime | None = None
) -> StockItem | None:
    """Recibe una bobina de proveedor del material (flujo real de recepción).

    Copia la bobina MÁS PESADA del material, no la última: una bobina de prueba
    pequeña (el 21-11 entró una de 40 kg) no debe convertirse en el tamaño de
    todas las reposiciones. Con bobinas de 60 kg la perfiladora hacía 5 piezas
    por bobina y la demo entera parecía frenada. Los flejes de la planta se piden
    siempre con el peso de su catálogo (T-212).
    """
    from app.services.receiving import receive_coil

    referencia = db.scalar(
        select(StockItem)
        .where(StockItem.tenant_id == tenant_id, StockItem.material_id == material_id)
        .order_by(StockItem.cantidad_inicial.desc(), StockItem.fecha_entrada.desc())
        .limit(1)
    )
    if referencia is None:
        return None
    codigo, lote = _codigos_bobina(
        db, tenant_id, referencia.material.code, momento or datetime.now(UTC)
    )
    return receive_coil(
        db, tenant_id, user_id,
        material_id=material_id,
        lote=lote,
        coil_id=codigo,
        peso=PESO_BOBINA.get(referencia.material.code, referencia.cantidad_inicial),
        width_mm=referencia.width_mm,
        thickness_mm=referencia.thickness_mm,
        coste_real=referencia.coste_por_unidad,
        ubicacion="ALMACEN",
        grado_acero=referencia.grado_acero,
        momento=momento,
    )


def _sin_material(exc: Exception) -> bool:
    """El sistema rechazó la producción porque la bobina no da para más."""
    return "Stock insuficiente" in str(exc) or "Sin stock disponible" in str(exc)


def _bloqueo_kilos(exc: Exception) -> bool:
    """Guardia de kilos: la línea pide más material vinculado (la bobina no está vacía)."""
    return "BLOQUEO DE SEGURIDAD" in str(exc)


def _desperdicio(db: Session, bobina: StockItem) -> Decimal:
    """Kilos que el operario ha desperdiciado y el sistema aún no sabe.

    En planta no todo lo que sale de la bobina acaba en piezas buenas
    registradas (arranques, rechazos, piezas sin apuntar). El simulador lo
    modela con un 2-6 % fijo por bobina (estable entre ticks) sobre los kilos
    consumidos en piezas, menos la chatarra que ya se midió.
    """
    from sqlalchemy import func

    from app.models import MaterialConsumo

    medida = Decimal(
        str(
            db.scalar(
                select(func.coalesce(func.sum(MaterialConsumo.consumed_quantity), 0)).where(
                    MaterialConsumo.stock_item_id == bobina.id,
                    MaterialConsumo.tipo == "merma_puntas",
                )
            )
        )
    )
    en_piezas = bobina.cantidad_inicial - bobina.cantidad_disponible - medida
    tasa = Decimal(str(round(random.Random(str(bobina.id)).uniform(0.02, 0.06), 3)))
    return max(en_piezas * tasa - medida, Decimal("0"))


def _radio_para(bobina: StockItem, kg: Decimal) -> int | None:
    """Radio (mm enteros, como lo mide el operario) para los kilos que quedan.

    Inversa de peso_desde_radio_mm; al redondear hacia abajo el milímetro
    queda una merma pequeña, como en planta. None si la bobina no tiene ancho.
    """
    from app.services.coil_math import DIAMETRO_INTERIOR_MM_DEFAULT

    if not bobina.width_mm:
        return None
    if kg <= 0:
        return 0
    material = bobina.material
    densidad = float(
        material.density_calibrada if material and material.density_calibrada else 7.7807
    )
    r_int = DIAMETRO_INTERIOR_MM_DEFAULT / 2000
    area = float(kg) / (densidad * 1000 * float(bobina.width_mm) / 1000)
    r_ext = math.sqrt(area / math.pi + r_int**2)
    return max(int((r_ext - r_int) * 1000), 0)


def _real_restante(db: Session, bobina: StockItem) -> Decimal:
    """Lo que queda de verdad en la bobina (lo que mediría el operario)."""
    return bobina.cantidad_disponible - _desperdicio(db, bobina)


def _inicio_turno(ahora: datetime) -> datetime:
    """Inicio (UTC) del turno en curso en horario de planta: A 06:00, B 14:00, C 22:00."""
    local = ahora.astimezone(TZ_PLANTA)
    if 6 <= local.hour < 14:
        hora = 6
    elif 14 <= local.hour < 22:
        hora = 14
    else:
        hora = 22
        if local.hour < 6:
            local -= timedelta(days=1)
    return local.replace(hour=hora, minute=0, second=0, microsecond=0).astimezone(UTC)


def _operario_demo(db: Session, tenant_id) -> User | None:
    return db.scalar(
        select(User)
        .where(User.tenant_id == tenant_id, User.role == "operator", User.is_active.is_(True))
        .order_by(User.created_at)
    )


def _bobina_fifo(db: Session, tenant_id, material_id) -> StockItem | None:
    """Bobina FIFO del material, libre y con material de verdad.

    Libre: link_coil rechaza una bobina activa en otra línea. Con material:
    más del 5 % de su peso inicial, para no volver a montar una bobina que
    se acaba de agotar (bucle con la guardia de kilos).
    """
    en_uso = select(OrderLine.active_coil_id).where(OrderLine.active_coil_id.is_not(None))
    return db.scalar(
        select(StockItem)
        .where(
            StockItem.tenant_id == tenant_id,
            StockItem.material_id == material_id,
            StockItem.estado == "activo",
            StockItem.cantidad_disponible > StockItem.cantidad_inicial * Decimal("0.05"),
            StockItem.id.not_in(en_uso),
        )
        .order_by(StockItem.fecha_entrada.asc())
    )


def _aware(ts: datetime) -> datetime:
    return ts if ts.tzinfo is not None else ts.replace(tzinfo=UTC)


CAUSAS_INCIDENCIA = {
    "maquina": [
        "Fallo en el motor de arrastre: salta la protección térmica",
        "Fuga de aceite en el circuito hidráulico",
        "El sensor de final de carrera no responde",
        "Vibración anormal en el cabezal",
    ],
    "material": [
        "Falta de material: la bobina no llega del almacén",
        "Fleje con borde dañado, se aparta para revisión",
    ],
    "otro": [
        "Cambio de utillaje más largo de lo previsto",
        "Ajuste de medidas tras control de calidad",
    ],
}
MINUTOS_INCIDENCIA = (15, 90)


def _duracion_incidencia(incidencia_id) -> int:
    """Minutos que dura una incidencia simulada: estable por id, entre 15 y 90."""
    ini, fin = MINUTOS_INCIDENCIA
    return ini + incidencia_id.int % (fin - ini + 1)


def _gestionar_incidencias(
    db: Session, tenant, operario, lineas, rng: random.Random, minutos_tick: int,
    ahora: datetime, quien=None,
) -> tuple[list[str], set[str]]:
    """Resuelve las incidencias abiertas que ya duraron lo suyo y abre alguna nueva.

    Como mucho una abierta a la vez, siempre sobre un puesto con línea en curso. Devuelve
    lo hecho y los puestos que no producen en este tick (parados o recién arreglados).
    """
    from app.models import Incidencia
    from app.services.incidencias import actualizar_incidencia, crear_incidencia
    from app.services.puestos import ESTADOS_INCIDENCIA_ABIERTA

    quien = quien or (lambda _puesto, _momento: operario)
    acciones: list[str] = []
    recien_resueltas: set[str] = set()
    abiertas = db.scalars(
        select(Incidencia).where(
            Incidencia.tenant_id == tenant.id, Incidencia.estado.in_(ESTADOS_INCIDENCIA_ABIERTA)
        )
    ).all()
    for inc in list(abiertas):
        minutos = (_aware(ahora) - _aware(inc.created_at)).total_seconds() / 60
        if minutos >= _duracion_incidencia(inc.id):
            actualizar_incidencia(
                db, incidencia_id=inc.id, tenant_id=tenant.id, usuario_id=operario.id,
                estado="resuelta", comentario="Resuelta por mantenimiento",
                resolucion_tipo="reparacion",
                resolucion_descripcion=RESOLUCION_INCIDENCIA,
                tiempo_parada=Decimal(str(round(minutos))),
            )
            acciones.append(f"resuelve incidencia de {inc.puesto} tras {round(minutos)} min")
            recien_resueltas.add(inc.puesto)
            abiertas.remove(inc)

    if not abiertas:
        en_curso = [ln for ln, _ in lineas if ln.estado == "in_progress" and ln.workstation_id]
        if en_curso and rng.random() < min(0.5, minutos_tick / 120):
            linea = rng.choice(en_curso)
            tipo = rng.choices(list(CAUSAS_INCIDENCIA), weights=(6, 3, 1))[0]
            inc = crear_incidencia(
                db, tenant_id=tenant.id, operario_id=quien(linea.workstation_id, ahora).id,
                linea_id=linea.workstation_id,
                descripcion=rng.choice(CAUSAS_INCIDENCIA[tipo]), tipo=tipo,
            )
            inc.created_at = _aware(ahora).astimezone(UTC)
            db.commit()
            abiertas = [inc]
            acciones.append(f"abre incidencia de {tipo} en {linea.workstation_id}")
    # El puesto recién arreglado retoma la producción en el tick siguiente
    return acciones, {inc.puesto for inc in abiertas} | recien_resueltas


# Pintura trabaja por lotes de color de unas 2 h; al cambiar de color la línea para
# 20 a 30 min (Jorge, 15-12). Se registra como parada de cambio de modelo.
PUESTO_PINTURA = "PIN-1"
MINUTOS_LOTE_COLOR = 120
CAMBIO_COLOR_MIN = (20, 30)
COLORES = ("azul RAL 5003", "naranja RAL 2004")
NOTA_CAMBIO_COLOR = "Cambio de color"


def cambios_de_color(inicio_turno: datetime) -> list[tuple[datetime, datetime, str]]:
    """(inicio, fin, nota) de los cambios de color de un turno: estables para cada turno."""
    rng = random.Random(f"color-{inicio_turno.astimezone(UTC):%Y%m%d%H}")
    cambios = []
    for n in (1, 2, 3):
        inicio = inicio_turno + timedelta(minutes=n * MINUTOS_LOTE_COLOR + rng.randint(-10, 10))
        fin = inicio + timedelta(minutes=rng.randint(*CAMBIO_COLOR_MIN))
        nota = f"{NOTA_CAMBIO_COLOR}: {COLORES[(n - 1) % 2]} a {COLORES[n % 2]}"
        cambios.append((inicio, fin, nota))
    return cambios


def _pintura_por_lotes(
    db: Session, tenant_id, quien, ahora: datetime, minutos_tick: int, trabajando: bool
) -> int:
    """Registra los cambios de color que caen en el tramo y devuelve sus minutos parados."""
    desde = ahora - timedelta(minutes=minutos_tick)
    # Cerrar las paradas cuyo cambio ya terminó (quedaron abiertas en un tick anterior)
    for parada in db.scalars(
        select(Parada).where(
            Parada.tenant_id == tenant_id,
            Parada.puesto == PUESTO_PINTURA,
            Parada.fin.is_(None),
            Parada.nota.startswith(NOTA_CAMBIO_COLOR),
        )
    ):
        inicio = _aware(parada.inicio)
        fin = next(
            (f for i, f, _ in cambios_de_color(_inicio_turno(inicio)) if i == inicio),
            inicio + timedelta(minutes=CAMBIO_COLOR_MIN[1]),
        )
        if fin <= ahora:
            parada.fin = fin
    db.flush()
    if not trabajando:
        return 0

    registradas = {
        _aware(i)
        for i in db.scalars(
            select(Parada.inicio).where(
                Parada.tenant_id == tenant_id,
                Parada.puesto == PUESTO_PINTURA,
                Parada.inicio >= desde - timedelta(hours=1),
            )
        )
    }
    parados = 0.0
    turnos = {_inicio_turno(desde), _inicio_turno(ahora)}
    for turno in turnos:
        for inicio, fin, nota in cambios_de_color(turno):
            solape = (min(fin, ahora) - max(inicio, desde)).total_seconds() / 60
            if solape <= 0:
                continue
            parados += solape
            if inicio in registradas:
                continue
            db.add(
                Parada(
                    tenant_id=tenant_id,
                    puesto=PUESTO_PINTURA,
                    operario_id=quien(PUESTO_PINTURA, inicio).id,
                    motivo="cambio_modelo",
                    nota=nota,
                    inicio=inicio,
                    fin=fin if fin <= ahora else None,
                )
            )
    db.commit()
    return min(round(parados), minutos_tick)


# Cambio de bobina en un desbobinador de un solo mandril: la línea para mientras se
# retira el casquillo, se carga la nueva y se enhebra. De 10 a 20 min, con 15 de media
# (fuentes en docs/ritmos-planta-estanterias.md, T-212).
CAMBIO_BOBINA_MIN = (10, 20)
NOTA_CAMBIO_BOBINA = "Cambio de bobina"


def _duracion_cambio_bobina(parada_id: uuid.UUID) -> timedelta:
    """Lo que dura un cambio de bobina: estable por parada, entre 10 y 20 min."""
    ini, fin = CAMBIO_BOBINA_MIN
    return timedelta(minutes=ini + parada_id.int % (fin - ini + 1))


def _cambios_de_bobina_en_curso(
    db: Session, tenant_id, desde: datetime, ahora: datetime
) -> dict[str, datetime]:
    """{puesto: fin} de los cambios de bobina que pisan el tramo; cierra los terminados."""
    fines: dict[str, datetime] = {}
    for p in db.scalars(
        select(Parada).where(
            Parada.tenant_id == tenant_id,
            Parada.nota.startswith(NOTA_CAMBIO_BOBINA),
            or_(Parada.fin.is_(None), Parada.fin > desde),
        )
    ):
        fin = _aware(p.fin) if p.fin else _aware(p.inicio) + _duracion_cambio_bobina(p.id)
        if p.fin is None and fin <= ahora:
            p.fin = fin
        fines[p.puesto] = max(fin, fines.get(p.puesto, fin))
    db.commit()
    return fines


def _bobina_que_sale(db: Session, tenant_id, puesto: str, nueva: StockItem) -> StockItem | None:
    """La última bobina montada en el puesto si hay que cambiarla por `nueva`.

    None si es la misma (otra orden sigue con la bobina montada), si el puesto estrena
    bobina o si el cambio ya se hizo y solo falta vincular.
    """
    ultima = db.execute(
        select(MaterialTransaction.stock_item_id, MaterialTransaction.created_at)
        .join(OrderLine, OrderLine.id == MaterialTransaction.linea_orden_id)
        .where(
            MaterialTransaction.tenant_id == tenant_id,
            MaterialTransaction.tipo == "salida_produccion",
            MaterialTransaction.motivo.contains("Bobina vinculada"),
            OrderLine.workstation_id == puesto,
        )
        .order_by(MaterialTransaction.created_at.desc())
        .limit(1)
    ).first()
    if ultima is None or ultima.stock_item_id == nueva.id:
        return None
    hecho = db.scalar(
        select(Parada.id)
        .where(
            Parada.tenant_id == tenant_id,
            Parada.puesto == puesto,
            Parada.nota.startswith(NOTA_CAMBIO_BOBINA),
            Parada.inicio >= _aware(ultima.created_at),
        )
        .limit(1)
    )
    return None if hecho else db.get(StockItem, ultima.stock_item_id)


def _parar_por_cambio_de_bobina(
    db: Session, tenant_id, linea: OrderLine, sale: StockItem, entra: StockItem,
    inicio: datetime, ahora: datetime, operario: User, rng: random.Random,
) -> datetime:
    """Registra el cambio de bobina como parada del operario y devuelve cuándo acaba."""
    parada = Parada(
        id=uuid.UUID(int=rng.getrandbits(128), version=4),
        tenant_id=tenant_id,
        puesto=linea.workstation_id,
        operario_id=operario.id,
        order_id=linea.order_id,
        line_id=linea.id,
        motivo="ajustes",
        nota=f"{NOTA_CAMBIO_BOBINA}: sale {sale.coil_id} y entra {entra.coil_id}",
        inicio=inicio,
    )
    fin = inicio + _duracion_cambio_bobina(parada.id)
    # Una parada abierta ocupa la pantalla entera del operario: a la cuenta con la que
    # entran las visitas se le apunta ya con su hora de fin
    if fin <= ahora or operario.email in EMAIL_FIJO.values():
        parada.fin = fin
    db.add(parada)
    db.commit()
    return fin


def _kg_por_pieza(linea: OrderLine, bobina: StockItem) -> Decimal:
    """Kilos de fleje por pieza, con la misma fórmula que record_production."""
    material = bobina.material
    densidad = (
        material.density_calibrada * 1000
        if material.density_calibrada
        else (material.density or Decimal("7850"))
    )
    return _calcular_kg_por_pieza(
        ancho_mm=bobina.width_mm, espesor_mm=bobina.thickness_mm,
        largo_m=linea.meters_per_piece, densidad_kgm3=densidad,
    )


def _momento_en_tramo(
    ahora: datetime | None, minutos_tick: int, rng: random.Random
) -> datetime | None:
    """Hora del registro: None (ahora mismo) o un instante dentro del tramo simulado."""
    if ahora is None:
        return None
    return _aware(ahora).astimezone(UTC) - timedelta(
        seconds=rng.randint(0, max(minutos_tick * 60 - 1, 0))
    )


def simular_tick(
    db: Session,
    rng: random.Random | None = None,
    minutos_tick: int = 5,
    ahora: datetime | None = None,
) -> dict:
    """Un paso de simulación sobre el tenant demo. Devuelve qué hizo."""
    from app.services.inventory import create_retal, link_coil, unlink_coil
    from app.services.medicion import _ultima_medicion, medir_bobina
    from app.services.production import record_production
    from app.services.seed_demo import buscar_tenant_demo

    rng = rng or random.Random()
    tenant = buscar_tenant_demo(db)
    if tenant is None:
        return {"tenant": None, "acciones": [], "saltos": ["sin tenant demo"]}
    operario = _operario_demo(db, tenant.id)
    if operario is None:
        return {"tenant": str(tenant.id), "acciones": [], "saltos": ["sin operario demo"]}

    # En UTC: SQLite compara las horas como texto y con otra zona no casarían
    ahora_tick = _aware(ahora or datetime.now(UTC)).astimezone(UTC)
    usuarios_planta: dict = {}

    def quien(puesto: str, momento: datetime) -> User:
        """Operario del puesto en el turno de `momento` (el demo si no tiene plantilla)."""
        return operario_de(usuarios_planta, db, tenant.id, puesto, momento) or operario

    acciones: list[str] = _reponer_ordenes(
        db, tenant.id, rng, ahora_tick - timedelta(minutes=minutos_tick)
    )
    puestos_tenant = list(
        db.scalars(select(Workstation).where(Workstation.tenant_id == tenant.id))
    )
    ritmos = {w.code: w.piezas_hora_nominal for w in puestos_tenant if w.piezas_hora_nominal}
    # Puestos que trabajan piezas del paso anterior: no vinculan bobina (T-187)
    sin_bobina = {w.code for w in puestos_tenant if not w.consume_bobina}
    saltos: list[str] = []
    producidas: list[tuple[OrderLine, Order]] = []

    def soltar_bobina(linea: OrderLine, orden: Order, motivo: str) -> None:
        """Desvincula como haría el operario (reembolso de lo no consumido)."""
        codigo = linea.active_coil_code
        try:
            unlink_coil(
                db, tenant.id, quien(linea.workstation_id, ahora_tick).id,
                stock_item_id=linea.active_coil_id, order_id=orden.id, line_id=linea.id,
            )
            acciones.append(
                f"desvincula {codigo} de {orden.numero} L{linea.linea_numero} ({motivo})"
            )
        except ValueError as exc:
            db.rollback()
            saltos.append(f"{orden.numero} L{linea.linea_numero}: {exc}")

    def cerrar_corto(linea: OrderLine, orden: Order) -> None:
        """Cierra la línea con faltante y, si era la última, la orden."""
        from app.services.costes import actualizar_costes_orden

        if linea.active_coil_id is not None:
            soltar_bobina(linea, orden, "cierre con faltante")
        linea.estado = "completed"
        db.flush()
        if all(ln.estado == "completed" for ln in orden.lines):
            orden.estado = "completed"
        actualizar_costes_orden(db, orden)
        db.commit()
        acciones.append(
            f"cierra {orden.numero} L{linea.linea_numero} con faltante "
            f"({linea.produced_quantity}/{linea.total_quantity})"
        )

    def trabajar(linea: OrderLine, orden: Order, etiqueta: str, minutos: int) -> int:
        """Trabaja los últimos `minutos` del tramo en una línea.

        Devuelve los que quedan por trabajar: solo quedan si la bobina se ha acabado
        antes de tiempo y hay que montar otra.
        """
        desde = ahora_tick - timedelta(minutes=minutos)
        de_planta = linea.workstation_id in OPERARIOS
        # En vivo y con el tramo entero, los registros llevan la hora actual
        en_vivo = ahora is None and minutos == minutos_tick
        momento_reg = None if en_vivo else _momento_en_tramo(ahora_tick, minutos, rng)
        op = quien(linea.workstation_id, momento_reg or ahora_tick)

        # La bobina se acabó de verdad antes de lo que cree el sistema (el
        # desperdicio no se ve hasta medir): fin de bobina con radio 0
        if linea.active_coil_id is not None:
            montada = db.get(StockItem, linea.active_coil_id)
            if montada.width_mm and _real_restante(db, montada) <= 0:
                codigo = montada.coil_id
                try:
                    create_retal(
                        db, tenant.id, op.id,
                        stock_item_id=montada.id, radio_mm=0,
                        order_id=orden.id, line_id=linea.id,
                        momento=None if en_vivo else desde,
                    )
                    acciones.append(f"fin de bobina {codigo} en {etiqueta}")
                except ValueError as exc:
                    db.rollback()
                    saltos.append(f"{etiqueta}: {exc}")
                db.refresh(linea)

        # 2. Vincular bobina FIFO del material de la línea
        if (
            linea.active_coil_id is None
            and linea.material_id is not None
            and linea.workstation_id not in sin_bobina
        ):
            # En el relleno, recepción y vinculación quedan justo antes de la pieza
            # (no a la hora real): la trazabilidad no puede enseñar producción con
            # una bobina que aún no había llegado
            momento_vinculo = (
                momento_reg - timedelta(minutes=1) if momento_reg is not None else None
            )
            bobina = _bobina_fifo(db, tenant.id, linea.material_id)
            if bobina is None:
                bobina = _reponer_bobina(
                    db, tenant.id, linea.material_id, op.id, momento=momento_vinculo
                )
                if bobina is None:
                    saltos.append(f"{etiqueta}: sin bobinas de su material")
                    return 0
                acciones.append(f"recibe {bobina.coil_id}")
            sale = (
                _bobina_que_sale(db, tenant.id, linea.workstation_id, bobina)
                if de_planta
                else None
            )
            if sale is not None:
                fin = _parar_por_cambio_de_bobina(
                    db, tenant.id, linea, sale, bobina, desde, ahora_tick,
                    quien(linea.workstation_id, desde), rng,
                )
                acciones.append(f"cambio de bobina en {etiqueta}: entra {bobina.coil_id}")
                minutos = int((ahora_tick - fin).total_seconds() // 60)
                if minutos <= 0:
                    return 0
                desde, en_vivo, momento_vinculo = fin, False, fin
                momento_reg = _momento_en_tramo(ahora_tick, minutos, rng)
                op = quien(linea.workstation_id, momento_reg)
            try:
                link_coil(
                    db, tenant.id, op.id,
                    stock_item_id=bobina.id, order_id=orden.id, line_id=linea.id,
                    momento=momento_vinculo,
                )
                acciones.append(f"vincula {bobina.coil_id} a {etiqueta}")
            except ValueError as exc:
                db.rollback()
                saltos.append(f"{etiqueta}: {exc}")
                return 0

        # 3. Producir unas piezas
        restantes = (linea.total_quantity or 0) - (linea.produced_quantity or 0)
        if restantes <= 0:
            return 0
        tope = restantes
        previa = next(
            (ln for ln, o in lineas
             if o.id == orden.id and ln.linea_numero == linea.linea_numero - 1),
            None,
        )
        if previa is not None:
            tope = min(tope, (previa.produced_quantity or 0) - (linea.produced_quantity or 0))
        if tope <= 0:
            if previa is not None and previa.estado == "completed":
                cerrar_corto(linea, orden)
            else:
                saltos.append(f"{etiqueta}: esperando piezas del paso anterior")
            return 0
        ritmo = ritmos.get(linea.workstation_id)
        acaba_bobina = False
        trabajados = minutos
        if ritmo:
            # Con ritmo nominal: entre el 80 % y el 100 % de lo que el puesto
            # haría en el intervalo del tick (una planta real no va al 100 %)
            esperado = ritmo * Decimal(minutos) / 60
            factor = Decimal(str(round(rng.uniform(0.8, 1.0), 2)))
            objetivo = max((esperado * factor).quantize(Decimal("1")), Decimal("1"))
            piezas = min(objetivo, tope)
            # La bobina montada da para menos: se acaba, se cambia y se sigue
            if de_planta and linea.active_coil_id is not None:
                montada = db.get(StockItem, linea.active_coil_id)
                kg_pieza = _kg_por_pieza(linea, montada)
                if kg_pieza > 0:
                    caben = (_real_restante(db, montada) / kg_pieza).quantize(
                        Decimal("1"), rounding=ROUND_DOWN
                    )
                    if caben < piezas:
                        piezas, acaba_bobina = max(caben, Decimal("0")), True
            if acaba_bobina:
                trabajados = min(math.ceil(minutos * piezas / objetivo), minutos)
                en_vivo = False
                momento_reg = desde + timedelta(minutes=trabajados)
                op = quien(linea.workstation_id, momento_reg)
            # Si la línea acaba o espera piezas del paso anterior, solo cuenta el tiempo trabajado
            horas = max(
                (Decimal(minutos) / 60 * piezas / objetivo).quantize(Decimal("0.01")),
                Decimal("0.01"),
            )
        else:
            piezas = min(Decimal(rng.randint(1, 4)), tope)
            horas = (piezas * MINUTOS_POR_PIEZA / 60).quantize(Decimal("0.01"))
        # Si la bobina no da para todas las piezas, el operario produce las
        # que salen del resto: se reintenta con la mitad hasta una pieza. Así
        # el fin de bobina solo deja puntas (menos de una pieza), no un resto
        # de cientos de kilos contado como chatarra.
        error = None
        while piezas >= 1:
            try:
                record_production(
                    db, tenant.id, op.id,
                    order_id=orden.id, line_id=linea.id,
                    incremental_quantity=piezas, hours_worked=horas,
                    observaciones=OBSERVACION_SIMULADOR,
                    ocurrido_en=momento_reg,
                )
                acciones.append(f"produce {piezas} uds en {etiqueta}")
                producidas.append((linea, orden))
                error = None
                break
            except ValueError as exc:
                db.rollback()
                error = exc
                if not (_sin_material(exc) or _bloqueo_kilos(exc)):
                    break
                mitad = (piezas / 2).quantize(Decimal("1"), rounding=ROUND_DOWN)
                if mitad >= 1:
                    horas = max((horas * mitad / piezas).quantize(Decimal("0.01")), Decimal("0.01"))
                piezas = mitad
        if error is not None:
            saltos.append(f"{etiqueta}: {error}")
            # Bobina agotada: el operario hace "fin de bobina" (radio 0 =
            # no queda nada; las puntas que el sistema creía que quedaban son
            # merma). Sin ancho (perfiles en metros) no hay fórmula de radio:
            # se desvincula. En el siguiente tick se vincula la siguiente FIFO.
            if _sin_material(error) and linea.active_coil_id is not None:
                codigo = linea.active_coil_code
                try:
                    create_retal(
                        db, tenant.id, op.id,
                        stock_item_id=linea.active_coil_id, radio_mm=0,
                        order_id=orden.id, line_id=linea.id, momento=momento_reg,
                    )
                    acciones.append(f"fin de bobina {codigo} en {etiqueta}")
                except ValueError:
                    db.rollback()
                    soltar_bobina(linea, orden, "bobina agotada")
            elif _bloqueo_kilos(error) and linea.active_coil_id is not None:
                # La bobina aún tiene material: el operario mide el radio real
                # y el sobrante queda en el puesto como pico, no como chatarra.
                # El siguiente tick vincula otra bobina y la línea sigue.
                codigo = linea.active_coil_code
                bobina = db.get(StockItem, linea.active_coil_id)
                radio = _radio_para(bobina, _real_restante(db, bobina))
                try:
                    if radio is None:
                        raise ValueError("sin ancho")
                    create_retal(
                        db, tenant.id, op.id,
                        stock_item_id=bobina.id, radio_mm=radio,
                        order_id=orden.id, line_id=linea.id, momento=momento_reg,
                    )
                    acciones.append(f"fin de bobina {codigo} en {etiqueta} (queda pico)")
                except ValueError:
                    db.rollback()
                    soltar_bobina(linea, orden, "bloqueo de kilos")
            return 0

        db.refresh(linea)
        if acaba_bobina and linea.active_coil_id is not None:
            # Lo que queda no da para otra pieza: puntas y desperdicio, a chatarra
            codigo = linea.active_coil_code
            try:
                create_retal(
                    db, tenant.id, op.id,
                    stock_item_id=linea.active_coil_id, radio_mm=0,
                    order_id=orden.id, line_id=linea.id, momento=momento_reg,
                )
                acciones.append(f"fin de bobina {codigo} en {etiqueta}")
            except ValueError as exc:
                db.rollback()
                saltos.append(f"{etiqueta}: {exc}")
                return 0
            db.refresh(linea)
            return minutos - trabajados if linea.estado == "in_progress" else 0
        # Línea terminada: la bobina queda libre para otra línea
        if linea.estado == "completed" and linea.active_coil_id is not None:
            soltar_bobina(linea, orden, "línea terminada")
        return 0

    lineas = db.execute(
        select(OrderLine, Order)
        .join(Order, Order.id == OrderLine.order_id)
        .where(Order.tenant_id == tenant.id, Order.estado == "active", _es_orden_de_demo())
        .order_by(Order.created_at.asc(), OrderLine.linea_numero.asc())
    ).all()

    # 1. Arrancar la siguiente línea pendiente en los puestos sin trabajo
    ocupados = {ln.workstation_id for ln, _ in lineas if ln.estado == "in_progress"}
    for linea, orden in lineas:
        previa = next(
            (ln for ln, o in lineas
             if o.id == orden.id and ln.linea_numero == linea.linea_numero - 1),
            None,
        )
        # Un paso arranca cuando le llegan piezas del anterior: un puesto no está "en curso"
        # esperando con el contador a cero
        if previa is not None and not (previa.produced_quantity or 0):
            continue
        if linea.estado == "pending" and linea.workstation_id not in ocupados:
            linea.estado = "in_progress"
            ocupados.add(linea.workstation_id)
            acciones.append(
                f"arranca {orden.numero} L{linea.linea_numero} en {linea.workstation_id}"
            )
    db.commit()

    # 1b. Cierre de turno: la bobina que se usó en el turno anterior se mide
    # (la chatarra queda en ese turno, justo después de su última pieza) y
    # sigue montada para el relevo
    inicio_turno = _inicio_turno(_utc(ahora or datetime.now(UTC)))
    for linea, orden in lineas:
        if linea.active_coil_id is None:
            continue
        ultima = db.scalar(
            select(ProductionLog)
            .where(ProductionLog.line_id == linea.id, ProductionLog.action == "produce")
            .order_by(ProductionLog.timestamp.desc())
            .limit(1)
        )
        coil = str(linea.active_coil_id)
        if ultima is None or (ultima.metadata_ or {}).get("activeCoilId") != coil:
            continue
        momento = _utc(ultima.timestamp)
        medida = _ultima_medicion(db, tenant.id, coil)
        if momento >= inicio_turno or (medida is not None and _utc(medida) >= momento):
            continue
        bobina = db.get(StockItem, linea.active_coil_id)
        radio = _radio_para(bobina, _real_restante(db, bobina))
        if radio is None:
            continue
        try:
            medir_bobina(
                db, tenant.id, quien(linea.workstation_id, momento).id,
                stock_item_id=bobina.id, radio_mm=radio,
                order_id=orden.id, line_id=linea.id,
                momento=momento + timedelta(seconds=1),
            )
            acciones.append(f"cierre de turno: mide {bobina.coil_id} en {linea.workstation_id}")
        except ValueError as exc:
            db.rollback()
            saltos.append(f"{orden.numero} L{linea.linea_numero}: {exc}")

    acc_inc, parados = _gestionar_incidencias(
        db, tenant, operario, lineas, rng, minutos_tick, ahora_tick, quien
    )
    acciones += acc_inc

    pintando = any(
        ln.workstation_id == PUESTO_PINTURA and ln.estado == "in_progress"
        for ln, _ in lineas
    )
    minutos_cambio = _pintura_por_lotes(
        db, tenant.id, quien, ahora_tick, minutos_tick, pintando
    )

    desde_tick = ahora_tick - timedelta(minutes=minutos_tick)
    cambios_bobina = _cambios_de_bobina_en_curso(db, tenant.id, desde_tick, ahora_tick)

    for linea, orden in lineas:
        if linea.estado != "in_progress":
            continue
        etiqueta = f"{orden.numero} L{linea.linea_numero}"
        if linea.workstation_id in parados:
            saltos.append(f"{etiqueta}: puesto parado por incidencia")
            continue
        minutos_utiles = minutos_tick
        if linea.workstation_id == PUESTO_PINTURA:
            minutos_utiles -= minutos_cambio
            if minutos_utiles <= 0:
                saltos.append(f"{etiqueta}: parado por cambio de color")
                continue
        fin_cambio = cambios_bobina.get(linea.workstation_id)
        if fin_cambio is not None:
            minutos_utiles = min(
                minutos_utiles, int((ahora_tick - fin_cambio).total_seconds() // 60)
            )
            if minutos_utiles <= 0:
                saltos.append(f"{etiqueta}: parado por cambio de bobina")
                continue
        # Si la bobina se acaba a mitad de tramo, se cambia y se sigue con la nueva
        while minutos_utiles > 0:
            minutos_utiles = trabajar(linea, orden, etiqueta, minutos_utiles)

    # Autocontroles de calidad (T-191): al entrar al puesto y cada 2 h. Nunca paran la planta
    db.commit()
    try:
        acciones += _autocontroles(db, tenant.id, producidas, ahora, minutos_tick, rng, quien)
    except Exception:
        db.rollback()
        logger.exception("[simulador] autocontroles omitidos en este tramo")

    # Las órdenes que se cierran en este tick se reponen ya: la planta nunca se queda corta
    db.commit()
    acciones += _reponer_ordenes(db, tenant.id, rng, ahora_tick)
    return {"tenant": str(tenant.id), "acciones": acciones, "saltos": saltos}


def _autocontroles(db: Session, tenant_id, producidas, ahora, minutos_tick, rng, quien):
    """Autocontrol de los puestos que han producido en el tramo y a los que les toca:
    en los primeros 15 min del turno y después cada 2 h (T-191)."""
    from app.models.quality import ManufacturingModel
    from app.services import autocontrol_demo as ac
    from app.services.quality import registrar_autocontrol

    if not producidas:
        return []
    fin = _aware(ahora or datetime.now(UTC)).astimezone(UTC)
    ini_tramo = fin - timedelta(minutes=minutos_tick)
    inicio = _inicio_turno(fin)
    ultimos = ac.ultimos_controles(db, tenant_id, inicio - timedelta(hours=3))
    acciones: list[str] = []
    vistos: set[str] = set()
    for linea, orden in producidas:
        puesto = linea.workstation_id
        if puesto in vistos or linea.modelo_id is None:
            continue
        vistos.add(puesto)
        cuando = ac.toca_control(ultimos.get(puesto), inicio, rng)
        if cuando > fin:
            continue
        modelo = db.get(ManufacturingModel, linea.modelo_id)
        pasos = [ln.workstation_id for ln in sorted(orden.lines, key=lambda x: x.linea_numero)]
        checks = ac.checks_del_puesto(modelo, puesto, pasos) if modelo else []
        if not checks:
            continue
        largo = (
            Decimal(str(linea.meters_per_piece)) * 1000 if linea.meters_per_piece else None
        )
        deriva = ac.deriva(puesto, inicio)
        modo = "fuera" if rng.random() < ac.PROB_FUERA_DE_TOLERANCIA else "normal"
        momento = min(max(cuando, ini_tramo), fin)
        meds, fuera = ac.mediciones(checks, rng, deriva, largo, modo)

        base = {
            "tenant_id": tenant_id,
            "order_id": orden.id,
            "workstation_id": puesto,
            "manufacturing_model_id": modelo.id,
            "stock_item_id": linea.active_coil_id,
        }
        registro = registrar_autocontrol(
            db, **base, operator_id=quien(puesto, momento).id, mediciones=meds, momento=momento
        )
        acciones.append(f"autocontrol {puesto} {orden.numero}: {registro.overall_status}")
        if registro.overall_status == "approved":
            ultimos[puesto] = momento
            continue
        # Fuera de tolerancia o NOK: el operario para, ajusta y repite el control
        malas = [
            m.check_name for m in registro.measurements if not m.is_passed
        ] or [fuera or "control"]
        registro.notes = (
            f"No conforme: {', '.join(malas)}. "
            "Se para la máquina, se ajusta y se repite el control."
        )
        db.commit()
        repeticion = momento + timedelta(minutes=rng.randint(*ac.REPETICION_MIN))
        if repeticion > fin:
            repeticion = fin
        meds, _ = ac.mediciones(checks, rng, 0.0, largo, "limpio")
        registrar_autocontrol(
            db,
            **base,
            operator_id=quien(puesto, repeticion).id,
            mediciones=meds,
            notes="Control repetido tras ajustar la máquina.",
            momento=repeticion,
        )
        ultimos[puesto] = repeticion
        acciones.append(f"autocontrol {puesto} {orden.numero}: repetido tras ajuste")
    return acciones


def _tick_en_sesion(minutos: int) -> dict:
    from app.core.database import SessionLocal

    db = SessionLocal()
    try:
        return simular_tick(db, minutos_tick=minutos)
    finally:
        db.close()


PASO_RECIENTE_MIN = 15  # tramos de la última jornada de 8 h
PASO_ANTIGUO_MIN = 60  # tramos de turnos más antiguos (menos detalle, menos coste)
HORAS_RECIENTES = 8
MAX_DIAS_RELLENO = 7
MAX_PASOS_RELLENO = 200

_ultimo_relleno: datetime | None = None


def _planta_sin_historia(db: Session, tenant_id) -> bool:
    """True si la planta nueva (seed_planta) existe pero todavía nadie ha producido en ella."""
    from app.services.seed_planta import OPERARIOS

    puestos = db.scalar(
        select(func.count()).select_from(Workstation).where(
            Workstation.tenant_id == tenant_id,
            Workstation.is_active.is_(True),
            Workstation.code.in_(list(OPERARIOS)),
        )
    )
    if not puestos:
        return False
    con_registros = db.scalar(
        select(func.count())
        .select_from(ProductionLog)
        .join(OrderLine, OrderLine.id == ProductionLog.line_id)
        .where(ProductionLog.tenant_id == tenant_id, OrderLine.workstation_id.in_(list(OPERARIOS)))
    )
    return not con_registros


def rellenar_hueco(
    db: Session, ahora: datetime | None = None, rng: random.Random | None = None
) -> dict:
    """Recupera lo que la planta habría producido mientras la máquina dormía.

    Repite simular_tick por tramos de tiempo simulado (15 min en las últimas 8 h,
    60 min antes) desde la última producción registrada (como mucho 7 días y desde
    el inicio de la semana de producción) hasta ahora, solo en horario de planta.
    Cada tramo pasa por los mismos servicios que un operario, con la hora del
    registro dentro del tramo. Idempotente: solo avanza con tramos completos, así que
    una segunda llamada seguida no añade nada; el resto del hueco (menos de un tramo)
    lo cubre el tick normal.
    """
    global _ultimo_relleno
    from app.services.seed_demo import buscar_tenant_demo
    from app.services.shifts import semana_produccion

    rng = rng or random.Random()
    ahora = _aware(ahora or datetime.now(UTC))
    tenant = buscar_tenant_demo(db)
    if tenant is None:
        return {"tenant": None, "pasos": 0, "acciones": [], "saltos": ["sin tenant demo"]}

    desde = max(ahora - timedelta(days=MAX_DIAS_RELLENO), semana_produccion(ahora)[0])
    ultimo = db.scalar(
        select(func.max(ProductionLog.timestamp)).where(
            ProductionLog.tenant_id == tenant.id, ProductionLog.action == "produce"
        )
    )
    if _planta_sin_historia(db, tenant.id):
        # Puestos nuevos aún sin ningún registro: se les da la semana de producción entera
        pass
    else:
        if ultimo is not None:
            desde = max(desde, _aware(ultimo))
        if _ultimo_relleno is not None:
            desde = max(desde, _ultimo_relleno)

    pasos = 0
    acciones: list[str] = []
    saltos: list[str] = []
    t = desde
    while pasos < MAX_PASOS_RELLENO:
        paso = (
            PASO_RECIENTE_MIN
            if ahora - t <= timedelta(hours=HORAS_RECIENTES)
            else PASO_ANTIGUO_MIN
        )
        fin = t + timedelta(minutes=paso)
        if fin > ahora:
            break
        if en_horario_laboral(fin - timedelta(seconds=1)):
            resultado = simular_tick(db, rng, minutos_tick=paso, ahora=fin)
            acciones += resultado["acciones"]
            saltos += resultado["saltos"]
            pasos += 1
        t = fin
    _ultimo_relleno = t
    return {"tenant": str(tenant.id), "pasos": pasos, "acciones": acciones, "saltos": saltos}


def reparar_demo_en_sesion() -> dict:
    """Reparaciones idempotentes de la demo, fuera del arranque de la API.

    Antes corrían en el entrypoint, antes de uvicorn: el primer visitante
    esperaba 30 s. Ahora corren aquí, en un hilo y con la API ya respondiendo,
    antes del primer relleno. Si fallan, la demo sigue como estaba.
    """
    from app.core.database import SessionLocal
    from app.services.inventory import reparar_codigos_duplicados_demo
    from app.services.seed_estanterias import seed_estanterias

    db = SessionLocal()
    try:
        resultado = seed_estanterias(db, reparar=True)
        try:
            resultado["codigos_sim_renombrados"] = reparar_codigos_duplicados_demo(db)
        except Exception:  # noqa: BLE001
            db.rollback()
            logger.exception("[simulador] reparación de códigos SIM omitida")
        return resultado
    finally:
        db.close()


def _relleno_en_sesion() -> dict:
    from app.core.database import SessionLocal

    db = SessionLocal()
    try:
        return rellenar_hueco(db)
    finally:
        db.close()


# Con dos máquinas de Fly despiertas a la vez, solo una simula (si no, se duplica el trabajo y
# el tráfico con Neon). Se usa un bloqueo consultivo de Postgres sobre una conexión PROPIA
# (autocommit), distinta de la sesión de trabajo: la sesión hace commit y suelta su conexión
# al pool, y con ella se perdería el bloqueo.
LOCK_KEY = int(hashlib.md5(b"steelworks-demo-simulador").hexdigest(), 16) % (2**31)


class BloqueoSimulador:
    def __init__(self, engine=None):
        self._engine = engine
        self._conn = None
        self._adquirido = False

    def tomar(self) -> bool:
        """True si esta máquina puede simular ahora. Si no hay forma de consultarlo, simula."""
        try:
            engine = self._engine
            if engine is None:
                from app.core.database import engine
            if engine.dialect.name != "postgresql":
                return True  # SQLite en tests: no hay bloqueos consultivos
            self._conn = engine.connect().execution_options(isolation_level="AUTOCOMMIT")
            resultado = self._conn.execute(text("SELECT pg_try_advisory_lock(:k)"), {"k": LOCK_KEY})
            self._adquirido = bool(resultado.scalar())
        except Exception:
            logger.warning("[simulador] no se pudo consultar el bloqueo; se simula sin él")
            self._cerrar(invalidar=True)
            return True
        if not self._adquirido:
            self._cerrar()
            return False
        return True

    def soltar(self) -> None:
        if self._conn is None:
            return
        try:
            if self._adquirido:
                self._conn.execute(text("SELECT pg_advisory_unlock(:k)"), {"k": LOCK_KEY})
            self._cerrar()
        except Exception:
            logger.exception("[simulador] no se pudo soltar el bloqueo; se cierra la conexión")
            self._cerrar(invalidar=True)

    def _cerrar(self, invalidar: bool = False) -> None:
        conn, self._conn, self._adquirido = self._conn, None, False
        if conn is None:
            return
        try:
            if invalidar:
                conn.invalidate()  # cierra la conexión real: el servidor libera el bloqueo
            conn.close()
        except Exception:
            logger.debug("[simulador] cierre de la conexión del bloqueo", exc_info=True)


async def _con_bloqueo(trabajo, *args):
    """Ejecuta `trabajo` en un hilo si esta máquina obtiene el bloqueo; si no, devuelve None."""
    bloqueo = BloqueoSimulador()
    if not await asyncio.to_thread(bloqueo.tomar):
        logger.debug("[simulador] otra máquina tiene el bloqueo; se salta el ciclo")
        return None
    try:
        return await asyncio.to_thread(trabajo, *args)
    finally:
        await asyncio.to_thread(bloqueo.soltar)


# Al despertar, el simulador tarda unos segundos en registrar las horas en que la máquina
# estuvo dormida; mientras, los paneles enseñarían la planta a medias. El frontend lo
# consulta (GET /api/v1/demo/estado) para avisar y recargar al terminar (T-189).
_poniendo_al_dia = False


def poniendo_al_dia() -> bool:
    return _poniendo_al_dia


def marcar_poniendo_al_dia(valor: bool) -> None:
    global _poniendo_al_dia
    _poniendo_al_dia = valor


async def bucle_simulador(minutos: int) -> None:
    """Reparaciones de la demo, relleno al despertar y un tick cada `minutos` en
    horario laboral. Nunca tumba la API."""
    try:
        await _con_bloqueo(reparar_demo_en_sesion)
    except Exception:
        logger.exception("[simulador] reparaciones de la demo fallidas; se sigue sin ellas")
    primera = True
    while True:
        try:
            relleno = await _con_bloqueo(_relleno_en_sesion)
            if relleno and relleno["pasos"]:
                logger.info("[simulador] relleno: %d tramos recuperados", relleno["pasos"])
        except Exception:
            logger.exception("[simulador] relleno fallido; se reintenta en el siguiente ciclo")
        finally:
            if primera:
                primera = False
                # Lo cacheado antes del relleno enseña la planta a medias
                cache.clear_cache()
                marcar_poniendo_al_dia(False)
        await asyncio.sleep(minutos * 60)
        if not en_horario_laboral():
            continue
        try:
            resultado = await _con_bloqueo(_tick_en_sesion, minutos)
            if resultado:
                logger.info(
                    "[simulador] %d acciones, %d saltos",
                    len(resultado["acciones"]),
                    len(resultado["saltos"]),
                )
        except Exception:
            logger.exception("[simulador] tick fallido; se reintenta en el siguiente")
