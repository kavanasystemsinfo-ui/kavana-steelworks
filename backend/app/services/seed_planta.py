"""Planta realista de la demo: 8 puestos y 3 operarios por puesto (mañana, tarde, noche).

Idempotente y sin borrar nada: los puestos antiguos se desactivan (su historia se
conserva) y los nuevos se crean o se renombran. El simulador registra cada trabajo a
nombre del operario del puesto y del turno (`operario_de`).
"""

from datetime import UTC, datetime
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import CalculadoraPuesto, User, Workstation, WorkstationGroup

# (código, nombre, grupo, color, coste/hora, método de registro, piezas/hora nominal)
# El ritmo nominal es el de la máquina en marcha, sin paradas. De dónde sale cada uno:
# docs/ritmos-planta-estanterias.md (T-212).
PUESTOS_PLANTA = [
    ("PERF-PUN", "Perfiladora de puntales", "Perfilado", "#2980b9", "52", "quantity", "200"),
    ("PERF-LAR", "Perfiladora de largueros", "Perfilado", "#3498db", "54", "quantity", "180"),
    ("PERF-TRA", "Perfiladora de travesaños", "Perfilado", "#5dade2", "48", "quantity", "360"),
    ("PRE-1", "Prensa de estampación", "Estampación", "#8e44ad", "46", "quantity", "600"),
    ("PLE-1", "Plegadora de estantes", "Doblado", "#2c3e50", "47", "quantity", "60"),
    ("ROB-1", "Robot de soldadura de largueros", "Soldadura", "#e74c3c", "42", "timer", "180"),
    ("MON-1", "Montaje de bastidores", "Montaje", "#1abc9c", "36", "quantity", "12"),
    ("PIN-1", "Pintura epoxi en polvo", "Pintura", "#27ae60", "44", "quantity", "400"),
]

# Ritmos de siembras anteriores (T-212). Un puesto que aún tiene el suyo pasa al nuevo;
# cualquier otro valor lo ha puesto alguien y no se toca.
RITMOS_ANTERIORES = {
    "PERF-PUN": "50", "PERF-LAR": "70", "PERF-TRA": "200", "ROB-1": "70", "PIN-1": "150",
}
# La demo pública pasó a los ritmos nuevos a esta hora sin apuntar los que tenía (T-216)
CAMBIO_RITMOS = datetime(2026, 12, 22, 22, 30, tzinfo=UTC)

# Puestos que trabajan las piezas del paso anterior: no vinculan bobina (T-187).
# Solo las perfiladoras, la prensa y la plegadora transforman la bobina.
PUESTOS_SIN_BOBINA = ("ROB-1", "MON-1", "PIN-1")

# Puestos sin bobina que tienen órdenes propias (monta bastidores con piezas de almacén)
PUESTOS_ENTRADA_SIN_BOBINA = ("MON-1",)

# Piezas por orden según el primer puesto, cuando no son las de siempre
PIEZAS_POR_PUESTO = {
    "PERF-PUN": (600, 1200), "PERF-LAR": (500, 1000), "PERF-TRA": (1200, 2400),
    "PRE-1": (500, 900), "MON-1": (40, 120),
}

# Puestos de siembras anteriores: se desactivan, no se borran
PUESTOS_ANTIGUOS = (
    "CORTE-1", "PUNZ-1", "DOBL-1", "SOL-1", "GALV-1", "MONT-1", "MONT-2",
    "PERF-1", "PERF-2", "LASER-1", "PLEG-1", "SOLD-1", "ESME-1",
    "PERF-313", "PERF-K300", "LASER-3015", "PUNZ-80", "PLEG-220", "ROBOT-1", "ARMA-1", "ESME-2",
    "LINEA-1", "LINEA-2", "LINEA-3",
    "P-313", "P-K300", "L-3015", "PU-80", "PL-220", "RB-1", "AR-1", "ES-2",
)

# Mañana (A, 06-14), tarde (B, 14-22) y noche (C, 22-06) de cada puesto
OPERARIOS = {
    "PERF-PUN": ("Juan Hernández Aguilar", "Antonio Ruiz Ferrer", "Manuel Soler Iglesias"),
    "PERF-LAR": ("Francisco Navarro Gil", "José Luis Moreno Prats", "Pedro Cano Valero"),
    "PERF-TRA": ("Javier Ortega Molina", "Miguel Ángel Serrano Pons", "Rafael Domínguez Lara"),
    "PRE-1": ("David Castillo Ramos", "Carlos Jiménez Sanz", "Sergio Marín Blasco"),
    "PLE-1": ("Alberto Vidal Climent", "Fernando Gómez Olmos", "Raúl Peña Escrivá"),
    "ROB-1": ("Pablo Herrero Cuesta", "Jorge Alonso Beltrán", "Andrés Medina Soria"),
    "MON-1": ("Luis Romero Giner", "Enrique Torres Millán", "Ismael Vega Cortés"),
    "PIN-1": ("Vicente Campos Roca", "Alejandro Gallego Ibáñez", "Óscar Santos Mora"),
}

# La cuenta del botón "Operario" de la demo es ya un operario real de la plantilla
EMAIL_FIJO = {"Juan Hernández Aguilar": "operario@demo.local"}

# El resto de cuentas demo también con nombre de persona (el correo no cambia)
NOMBRES_CUENTAS = {
    "supervisor@demo.local": "Ramón Gil Tormo",
    "materias@demo.local": "Tomás Beltrán Roig",
    "admin@demo.local": "Víctor Almagro Pons",
}

TURNOS = ("A", "B", "C")


def _slug(nombre: str) -> str:
    if nombre in EMAIL_FIJO:
        return EMAIL_FIJO[nombre]
    tabla = str.maketrans("áéíóúñ", "aeioun")
    return ".".join(nombre.lower().translate(tabla).split()[:2]) + "@demo.local"


def email_operario(puesto: str, turno: str) -> str | None:
    """Correo del operario del puesto en ese turno (A, B o C), o None si no tiene plantilla."""
    nombres = OPERARIOS.get(puesto)
    return _slug(nombres[TURNOS.index(turno)]) if nombres else None


def _utc(momento: datetime) -> datetime:
    return momento.replace(tzinfo=UTC) if momento.tzinfo is None else momento


def turno_de(momento: datetime) -> str:
    from app.services.shifts import TZ_PLANTA

    hora = momento.astimezone(TZ_PLANTA).hour
    return "A" if 6 <= hora < 14 else "B" if 14 <= hora < 22 else "C"


def operario_de(
    cache: dict[str, User], db: Session, tenant_id, puesto: str, momento: datetime
) -> User | None:
    """Operario del puesto en el turno de `momento`; None si el puesto no tiene plantilla."""
    email = email_operario(puesto, turno_de(momento))
    if email is None:
        return None
    if email not in cache:
        usuario = db.scalar(
            select(User).where(
                User.tenant_id == tenant_id, User.email == email, User.is_active.is_(True)
            )
        )
        if usuario is None:
            return None
        cache[email] = usuario
    return cache[email]


# Calculadoras de palet de ejemplo de cada puesto:
# (puesto, nombre, piezas por paquete, paquetes por fila, filas por palet)
CALCULADORAS_PLANTA = [
    ("PERF-PUN", "Puntal 80 × 3.000", 10, 4, 5),
    ("PERF-PUN", "Puntal 50 × 2.000", 12, 5, 5),
    ("PERF-LAR", "Larguero 2.700", 6, 4, 5),
    ("PERF-TRA", "Travesaño horizontal 1.000", 25, 4, 6),
    ("PERF-TRA", "Travesaño diagonal 1.250", 20, 4, 6),
    ("PRE-1", "Pie de bastidor en caja", 50, 4, 4),
    ("PLE-1", "Estante 1.000 × 500", 5, 2, 10),
    ("ROB-1", "Larguero soldado", 4, 4, 5),
    ("MON-1", "Bastidor 1.100 × 3.000", 1, 2, 5),
    ("PIN-1", "Puntal pintado", 10, 4, 4),
    ("PIN-1", "Larguero pintado", 4, 4, 5),
]


def asegurar_calculadoras_planta(db: Session, tenant_id) -> int:
    """Crea las calculadoras de ejemplo que falten. No toca las que ya existen,
    así que las creadas o cambiadas por quien prueba la demo se respetan."""
    existentes = {
        (c.puesto, c.nombre)
        for c in db.scalars(
            select(CalculadoraPuesto).where(CalculadoraPuesto.tenant_id == tenant_id)
        )
    }
    nuevas = [
        CalculadoraPuesto(
            tenant_id=tenant_id, puesto=puesto, nombre=nombre,
            piezas_paquete=pp, paquetes_fila=pf, filas_palet=fp,
        )
        for puesto, nombre, pp, pf, fp in CALCULADORAS_PLANTA
        if (puesto, nombre) not in existentes
    ]
    db.add_all(nuevas)
    return len(nuevas)


def asegurar_planta_realista(db: Session, tenant_id) -> dict:
    """Crea los 8 puestos, los 24 operarios y el catálogo, y desactiva los puestos
    antiguos."""
    from app.services.auth import hash_password
    from app.services.ritmos import apuntar_ritmo_anterior, cambiar_ritmo

    cambios = {"puestos": 0, "operarios": 0, "desactivados": 0}
    grupos: dict[str, WorkstationGroup] = {}
    for code, nombre, grupo, color, coste, metodo, ritmo in PUESTOS_PLANTA:
        if grupo not in grupos:
            g = db.scalar(
                select(WorkstationGroup).where(
                    WorkstationGroup.tenant_id == tenant_id, WorkstationGroup.name == grupo
                )
            )
            if g is None:
                g = WorkstationGroup(tenant_id=tenant_id, name=grupo, color=color)
                db.add(g)
                db.flush()
            grupos[grupo] = g
        puesto = db.scalar(
            select(Workstation).where(
                Workstation.tenant_id == tenant_id, Workstation.code == code
            )
        )
        if puesto is None:
            db.add(
                Workstation(
                    tenant_id=tenant_id, group_id=grupos[grupo].id, code=code, name=nombre,
                    color=color, hourly_cost=Decimal(coste), registration_method=metodo,
                    piezas_hora_nominal=Decimal(ritmo), is_active=True,
                    consume_bobina=code not in PUESTOS_SIN_BOBINA,
                )
            )
            cambios["puestos"] += 1
        else:
            puesto.name = nombre
            puesto.group_id = grupos[grupo].id
            actual, anterior = puesto.piezas_hora_nominal, RITMOS_ANTERIORES.get(code)
            if actual is None or (anterior and actual == Decimal(anterior)):
                cambiar_ritmo(puesto, Decimal(ritmo))
            elif (
                anterior
                and actual == Decimal(ritmo)
                and not puesto.ritmos_anteriores
                and _utc(puesto.created_at) < CAMBIO_RITMOS
            ):
                apuntar_ritmo_anterior(puesto, Decimal(anterior), CAMBIO_RITMOS)
            if not puesto.is_active:
                puesto.is_active = True

    for code in PUESTOS_ANTIGUOS:
        antiguo = db.scalar(
            select(Workstation).where(
                Workstation.tenant_id == tenant_id, Workstation.code == code
            )
        )
        if antiguo is not None and antiguo.is_active:
            antiguo.is_active = False
            cambios["desactivados"] += 1

    for nombres in OPERARIOS.values():
        for nombre in nombres:
            email = _slug(nombre)
            usuario = db.scalar(select(User).where(User.email == email))
            if usuario is None:
                db.add(
                    User(
                        tenant_id=tenant_id, email=email, name=nombre,
                        password_hash=hash_password("kavana"), role="operator",
                    )
                )
                cambios["operarios"] += 1
            else:
                usuario.name = nombre
    for email, nombre in NOMBRES_CUENTAS.items():
        cuenta = db.scalar(select(User).where(User.email == email))
        if cuenta is not None:
            cuenta.name = nombre
    db.flush()
    cambios["ordenes_cerradas"] = _cerrar_ordenes_de_puestos_antiguos(db, tenant_id)
    cambios["bobinas_reubicadas"] = _reubicar_bobinas_de_puestos_antiguos(db, tenant_id)
    # El catálogo va después de soltar las bobinas de las órdenes antiguas
    from app.services.seed_catalogo_planta import asegurar_catalogo_planta

    asegurar_catalogo_planta(db, tenant_id)
    cambios["calculadoras"] = asegurar_calculadoras_planta(db, tenant_id)
    return cambios


def _reubicar_bobinas_de_puestos_antiguos(db: Session, tenant_id) -> int:
    """Las bobinas libres que quedaron en un puesto desactivado vuelven al almacén
    (así no salen con una ubicación que ya no existe). Las montadas en una línea no se tocan."""
    from app.models import OrderLine, StockItem

    montadas = select(OrderLine.active_coil_id).where(OrderLine.active_coil_id.is_not(None))
    bobinas = db.scalars(
        select(StockItem).where(
            StockItem.tenant_id == tenant_id,
            StockItem.ubicacion.in_(PUESTOS_ANTIGUOS),
            StockItem.id.not_in(montadas),
        )
    ).all()
    for b in bobinas:
        b.ubicacion = "ALMACEN"
    db.flush()
    return len(bobinas)


def asegurar_asignaciones_modelo_puesto(db: Session, tenant_id, recetas) -> int:
    """Asigna a cada puesto los modelos que fabrica, con el material del modelo
    (lo que en el panel de admin hace el supervisor). Idempotente: no pisa lo ya definido."""
    from app.models import Material
    from app.models.quality import ManufacturingModel, ModelWorkstationMaterial

    creadas = 0
    for _num, _cli, _prod, pieza, mat_code, _m, _t, puestos in recetas:
        modelo = db.scalar(
            select(ManufacturingModel).where(
                ManufacturingModel.tenant_id == tenant_id, ManufacturingModel.code == pieza
            )
        )
        material = db.scalar(
            select(Material).where(Material.tenant_id == tenant_id, Material.code == mat_code)
        )
        if modelo is None or material is None:
            continue
        for puesto in puestos:
            existe = db.scalar(
                select(ModelWorkstationMaterial.id).where(
                    ModelWorkstationMaterial.manufacturing_model_id == modelo.id,
                    ModelWorkstationMaterial.workstation_code == puesto,
                )
            )
            if existe is None:
                db.add(
                    ModelWorkstationMaterial(
                        tenant_id=tenant_id,
                        manufacturing_model_id=modelo.id,
                        workstation_code=puesto,
                        material_id=material.id,
                    )
                )
                creadas += 1
    db.flush()
    return creadas


def asegurar_puestos_sin_bobina(db: Session, tenant_id) -> int:
    """Marca los puestos que no transforman bobina y les suelta la bobina montada.

    Solo la primera vez (los cinco aún marcados como consumidores): si el
    supervisor lo cambia después desde Admin, no se pisa. La bobina se suelta
    con unlink_coil, que devuelve al stock lo no consumido. Devuelve las
    bobinas soltadas.
    """
    from app.models import Order, OrderLine
    from app.services.inventory import unlink_coil

    puestos = list(
        db.scalars(
            select(Workstation).where(
                Workstation.tenant_id == tenant_id, Workstation.code.in_(PUESTOS_SIN_BOBINA)
            )
        )
    )
    if not puestos or not all(p.consume_bobina for p in puestos):
        return 0
    for p in puestos:
        p.consume_bobina = False
    db.flush()
    quien = db.scalar(
        select(User).where(User.tenant_id == tenant_id, User.email == "operario@demo.local")
    )
    soltadas = 0
    if quien is None:
        return 0
    lineas = db.execute(
        select(OrderLine, Order)
        .join(Order, Order.id == OrderLine.order_id)
        .where(
            Order.tenant_id == tenant_id,
            OrderLine.workstation_id.in_(PUESTOS_SIN_BOBINA),
            OrderLine.active_coil_id.is_not(None),
        )
    ).all()
    for linea, orden in lineas:
        try:
            unlink_coil(
                db, tenant_id, quien.id,
                stock_item_id=linea.active_coil_id, order_id=orden.id, line_id=linea.id,
                commit=False,
            )
            soltadas += 1
        except ValueError:
            # Una bobina que no se puede soltar se queda montada: el puesto ya no
            # la usa y el simulador no le vincula otra
            continue
    db.flush()
    return soltadas


# Plantillas de orden de la planta (como RECETAS_FLUJO). Cada pieza sigue su recorrido:
# puntal (perfiladora y pintura; el de carga ligera va galvanizado), larguero
# (perfiladora, robot y pintura), travesaños, pies, estantes y montaje de bastidores.
RECETAS_PLANTA = [
    ("OP-EST-2901", "Metálicas del Sur S.A.", "MOD-PALET", "PUN-80",
     "FL-PUN-20", "3.0", "400", ["PERF-PUN", "PIN-1"]),
    ("OP-EST-2902", "Almacenes Rodrigo e Hijos S.A.", "LAR-120", "LAR-120",
     "FL-LAR-15", "2.7", "420", ["PERF-LAR", "ROB-1", "PIN-1"]),
    ("OP-EST-2903", "Distribuciones Valencianas S.L.", "BAS-1100", "TRA-H",
     "FL-TRA-15", "1.0", "800", ["PERF-TRA"]),
    ("OP-EST-2904", "Suministros Industriales del Levante S.A.", "BAS-1100", "TRA-D",
     "FL-TRA-15", "1.25", "700", ["PERF-TRA"]),
    ("OP-EST-2905", "Logística y Montajes del Mediterráneo S.L.", "BAS-1100", "PIE-B",
     "FL-PIE-30", "0.2", "600", ["PRE-1"]),
    ("OP-EST-2906", "Ferretería del Este S.L.", "MOD-LIGERO", "EST-1000",
     "CH-EST-08", "1.08", "300", ["PLE-1"]),
    ("OP-EST-2907", "Metálicas del Sur S.A.", "MOD-LIGERO", "PUN-50",
     "FL-PUN-15", "2.0", "320", ["PERF-PUN"]),
    ("OP-EST-2908", "Almacenes Rodrigo e Hijos S.A.", "MOD-PALET", "BAS-1100",
     "KIT-TORN", None, "80", ["MON-1"]),
]


def _cerrar_ordenes_de_puestos_antiguos(db: Session, tenant_id) -> int:
    """Cancela (estado reversible, sin borrar) las órdenes activas que solo usan puestos
    desactivados y suelta sus bobinas, para que el simulador no siga fichando en ellos."""
    from app.models import Order
    from app.services.inventory import unlink_coil

    inactivos = {
        w.code
        for w in db.scalars(
            select(Workstation).where(
                Workstation.tenant_id == tenant_id, Workstation.is_active.is_(False)
            )
        )
    }
    quien = db.scalar(
        select(User).where(User.tenant_id == tenant_id, User.email == "operario@demo.local")
    )
    cerradas = 0
    for orden in db.scalars(
        select(Order).where(Order.tenant_id == tenant_id, Order.estado == "active")
    ):
        lineas = list(orden.lines)
        if not lineas or not all(ln.workstation_id in inactivos for ln in lineas):
            continue
        for ln in lineas:
            if ln.active_coil_id is not None and quien is not None:
                try:
                    unlink_coil(
                        db, tenant_id, quien.id,
                        stock_item_id=ln.active_coil_id, order_id=orden.id, line_id=ln.id,
                    )
                except ValueError:
                    db.rollback()
                    return cerradas
            if ln.estado != "completed":
                ln.estado = "pending"
        orden.estado = "cancelled"
        cerradas += 1
    db.flush()
    return cerradas

