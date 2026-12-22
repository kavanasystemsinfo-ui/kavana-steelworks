"""Catálogo de la planta de estanterías de la demo (T-192, validado por Jorge el 15-12).

Flejes con su ancho real, piezas, productos y lo que se compra fuera. Los puestos y
sus órdenes plantilla están en seed_planta; las cotas de cada pieza, en
autocontrol_demo.COTAS_DEMO. Las medidas sin confirmar son estimaciones del sector y
los nombres son genéricos, sin marcas.

Idempotente y sin borrar nada: la primera vez que se crea este catálogo, el anterior
(con la viga sigma, que en una fábrica de estanterías se compra) se desactiva.
"""

from datetime import UTC, datetime, timedelta
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import Material, Product, StockItem, User
from app.models.quality import ManufacturingModel, QualityPlanCheck
from app.models.transaction import MaterialTransaction

# (code, nombre, unidad, €/unidad, stock mínimo, ancho mm, espesor mm, peso o uds por lote)
# El peso de cada fleje sale de su ancho: con 508 mm de mandril y 1.600 mm de diámetro
# exterior como tope, caben unos 14 kg por mm (docs/ritmos-planta-estanterias.md, T-212).
MATERIALES_PLANTA = [
    ("FL-PUN-20", "Fleje galvanizado 300x2,0 (puntal 80)", "kg", "1.42", "3000",
     "300", "2.0", "4000"),
    ("FL-PUN-15", "Fleje galvanizado 220x1,5 (puntal 50)", "kg", "1.42", "2000",
     "220", "1.5", "3000"),
    ("FL-LAR-15", "Fleje negro 360x1,5 (larguero cajón)", "kg", "1.23", "3000",
     "360", "1.5", "4500"),
    ("FL-TRA-15", "Fleje galvanizado 120x1,5 (travesaños)", "kg", "1.42", "1500",
     "120", "1.5", "1500"),
    ("FL-PIE-30", "Fleje galvanizado 150x3,0 (pie de bastidor)", "kg", "1.42", "1500",
     "150", "3.0", "2000"),
    ("CH-EST-08", "Chapa galvanizada en bobina 620x0,8 (estantes)", "kg", "1.48", "2500",
     "620", "0.8", "5000"),
    # Lo que se compra hecho
    ("CON-4U", "Conector de 4 uñas (comprado)", "uds", "0.65", "2000", None, None, "20000"),
    ("CLAVIJA-SEG", "Clavija de seguridad (comprada)", "uds", "0.08", "2000", None, None, "15000"),
    ("ANCLAJE-SUELO", "Anclaje al suelo (comprado)", "uds", "0.45", "500", None, None, "3000"),
    ("KIT-TORN", "Kit de tornillería (comprado)", "uds", "1.20", "300", None, None, "2000"),
]

# Kilos con los que se compra cada fleje
PESO_BOBINA = {m[0]: Decimal(m[7]) for m in MATERIALES_PLANTA if m[2] == "kg"}

# Lotes iniciales de cada material: (días desde la entrada, ubicación)
LOTES_INICIALES = [(20, "ALMACEN-1"), (15, "ALMACEN-2"), (10, "ALMACEN-1")]

# (code, nombre, material)
PIEZAS_PLANTA = [
    ("PUN-80", "Puntal 80 × 3.000", "FL-PUN-20"),
    ("PUN-50", "Puntal 50 × 2.000 de carga ligera", "FL-PUN-15"),
    ("LAR-120", "Larguero cajón 120 × 2.700", "FL-LAR-15"),
    ("TRA-H", "Travesaño horizontal 1.000", "FL-TRA-15"),
    ("TRA-D", "Travesaño diagonal 1.250", "FL-TRA-15"),
    ("PIE-B", "Pie de bastidor", "FL-PIE-30"),
    ("EST-1000", "Estante de carga ligera 1.000 × 500", "CH-EST-08"),
    ("BAS-1100", "Bastidor 1.100 × 3.000", None),
]

# (code, nombre, descripción, [(tipo, code, cantidad)]) tipo: "pieza" | "material"
PRODUCTOS_PLANTA = [
    ("MOD-PALET", "Módulo de paletización 2.700 × 1.100 × 3.000",
     "Estantería de palets de 3 niveles.",
     [("pieza", "BAS-1100", "2"), ("pieza", "LAR-120", "6"),
      ("material", "CLAVIJA-SEG", "12"), ("material", "ANCLAJE-SUELO", "4")]),
    ("MOD-LIGERO", "Módulo de carga ligera 1.000 × 500 × 2.000",
     "Estantería de 5 niveles para cargas ligeras.",
     [("pieza", "PUN-50", "4"), ("pieza", "EST-1000", "5"), ("material", "KIT-TORN", "1")]),
    ("BAS-1100", "Bastidor 1.100 × 3.000", "Bastidor atornillado.",
     [("pieza", "PUN-80", "2"), ("pieza", "TRA-H", "4"), ("pieza", "TRA-D", "5"),
      ("pieza", "PIE-B", "2"), ("material", "KIT-TORN", "1")]),
    ("LAR-120", "Larguero cajón con conectores", "Larguero soldado, listo para pintar.",
     [("pieza", "LAR-120", "1"), ("material", "CON-4U", "2")]),
]


def asegurar_catalogo_planta(db: Session, tenant_id) -> dict:
    """Materiales, lotes, piezas, cotas y productos de la planta. Idempotente."""
    from app.services.autocontrol_demo import asegurar_planes_cotas

    primera_vez = (
        db.scalar(
            select(Product.id).where(Product.tenant_id == tenant_id, Product.code == "MOD-PALET")
        )
        is None
    )
    materiales = _asegurar_materiales(db, tenant_id)
    _asegurar_lotes(db, tenant_id, materiales)
    piezas = _asegurar_piezas(db, tenant_id)
    _renombrar_cota(db, piezas["EST-1000"], "Longitud", "Frente")
    asegurar_planes_cotas(db, tenant_id)
    _asegurar_productos(db, tenant_id, piezas, materiales)
    cambios = {"retirados": 0}
    if primera_vez:
        cambios["retirados"] = _retirar_catalogo_anterior(db, tenant_id)
    db.flush()
    return cambios


def _asegurar_materiales(db: Session, tenant_id) -> dict[str, Material]:
    materiales: dict[str, Material] = {}
    for code, nombre, unidad, coste, minimo, ancho, espesor, _lote in MATERIALES_PLANTA:
        mat = db.scalar(
            select(Material).where(Material.tenant_id == tenant_id, Material.code == code)
        )
        if mat is None:
            mat = Material(
                tenant_id=tenant_id, code=code, name=nombre, unit=unidad,
                cost_per_unit=Decimal(coste), stock_minimum=Decimal(minimo),
                dimension_ancho_mm=Decimal(ancho) if ancho else None,
                dimension_espesor_mm=Decimal(espesor) if espesor else None,
                stock_current=Decimal("0"),
            )
            db.add(mat)
            db.flush()
        materiales[code] = mat
    return materiales


def _asegurar_lotes(db: Session, tenant_id, materiales: dict[str, Material]) -> None:
    usuario = db.scalar(
        select(User).where(User.tenant_id == tenant_id, User.email == "materias@demo.local")
    )
    for code, _n, unidad, coste, _min, ancho, espesor, cantidad in MATERIALES_PLANTA:
        mat = materiales[code]
        for numero, (dias, ubicacion) in enumerate(LOTES_INICIALES, start=1):
            coil_id = f"COIL-{code}-{numero:03d}"
            if db.scalar(
                select(StockItem.id).where(
                    StockItem.tenant_id == tenant_id, StockItem.coil_id == coil_id
                )
            ):
                continue
            lote = f"{code}-2612-{numero:02d}"
            stock = StockItem(
                tenant_id=tenant_id, material_id=mat.id, lote=lote, coil_id=coil_id,
                cantidad_inicial=Decimal(cantidad), cantidad_disponible=Decimal(cantidad),
                unit=unidad,
                width_mm=Decimal(ancho) if ancho else None,
                thickness_mm=Decimal(espesor) if espesor else None,
                coste_por_unidad=Decimal(coste),
                fecha_entrada=datetime.now(UTC) - timedelta(days=dias),
                ubicacion=ubicacion, estado="activo", es_pico=False,
            )
            db.add(stock)
            db.flush()
            db.add(
                MaterialTransaction(
                    tenant_id=tenant_id, material_id=mat.id, stock_item_id=stock.id,
                    tipo="entrada_compra", cantidad=Decimal(cantidad),
                    cantidad_anterior=Decimal("0"), cantidad_nueva=Decimal(cantidad),
                    motivo="Recepcion de material", documento_referencia=f"ALB-{lote}",
                    realizado_por=usuario.id if usuario else tenant_id,
                )
            )
        db.flush()
        mat.stock_current = db.scalar(
            select(func.coalesce(func.sum(StockItem.cantidad_disponible), 0)).where(
                StockItem.material_id == mat.id
            )
        )


def _asegurar_piezas(db: Session, tenant_id) -> dict[str, ManufacturingModel]:
    piezas: dict[str, ManufacturingModel] = {}
    for code, nombre, material in PIEZAS_PLANTA:
        modelo = db.scalar(
            select(ManufacturingModel).where(
                ManufacturingModel.tenant_id == tenant_id, ManufacturingModel.code == code
            )
        )
        if modelo is None:
            modelo = ManufacturingModel(
                tenant_id=tenant_id, code=code, name=nombre,
                description=f"Pieza de la planta de estanterias: {nombre}.",
                material_code=material, is_active=True,
            )
            db.add(modelo)
            db.flush()
        piezas[code] = modelo
    return piezas


def _renombrar_cota(db: Session, modelo, antes: str, despues: str) -> None:
    for cota in db.scalars(
        select(QualityPlanCheck).where(
            QualityPlanCheck.manufacturing_model_id == modelo.id,
            QualityPlanCheck.name == antes,
        )
    ):
        cota.name = despues
    db.flush()


def _asegurar_productos(db: Session, tenant_id, piezas, materiales) -> None:
    from app.services.seed_estanterias import _componente_producto

    for code, nombre, descripcion, componentes in PRODUCTOS_PLANTA:
        if db.scalar(
            select(Product.id).where(Product.tenant_id == tenant_id, Product.code == code)
        ):
            continue
        producto = Product(
            tenant_id=tenant_id, code=code, name=nombre, description=descripcion,
            is_active=True,
        )
        db.add(producto)
        db.flush()
        for posicion, (tipo, ref, cantidad) in enumerate(componentes, start=1):
            db.add(
                _componente_producto(
                    producto, tipo, ref, cantidad, posicion, piezas, materiales
                )
            )
    db.flush()


def _retirar_catalogo_anterior(db: Session, tenant_id) -> int:
    """Desactiva productos, piezas y materiales de la planta anterior (reversible) y
    bloquea sus bobinas libres. El historial no se toca. Devuelve lo desactivado."""
    from app.models import OrderLine
    from app.services.seed_estanterias import MATERIALES, PIEZAS, PRODUCTOS

    grupos = [
        (Product, [p[0] for p in PRODUCTOS]),
        (ManufacturingModel, [p[0] for p in PIEZAS] + ["PERFIL-DEMO-001"]),
        (Material, [m[0] for m in MATERIALES] + ["ACERO-DC01"]),
    ]
    retirados = 0
    for tabla, codigos in grupos:
        for fila in db.scalars(
            select(tabla).where(tabla.tenant_id == tenant_id, tabla.code.in_(codigos))
        ):
            if fila.is_active:
                fila.is_active = False
                retirados += 1
    db.flush()

    viejos = select(Material.id).where(
        Material.tenant_id == tenant_id, Material.code.in_(grupos[2][1])
    )
    montadas = select(OrderLine.active_coil_id).where(OrderLine.active_coil_id.is_not(None))
    for bobina in db.scalars(
        select(StockItem).where(
            StockItem.tenant_id == tenant_id,
            StockItem.material_id.in_(viejos),
            StockItem.estado == "activo",
            StockItem.id.not_in(montadas),
        )
    ):
        bobina.estado = "bloqueado"
        bobina.notas = "Material de la planta anterior: ya no se usa."
    db.flush()
    return retirados
