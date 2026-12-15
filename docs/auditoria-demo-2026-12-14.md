# Auditoría de la demo pública (T-186) · 2026-12-14

Recorrido como visitante (reclutador o CEO) por https://steelworks.kavanasystems.com
con el rol Supervisor, contrastado con la base de producción (Neon, proyecto
`steelworks`) y el código. Cada hallazgo: gravedad, evidencia y estado.

## Corregidos en T-186

| # | Hallazgo | Gravedad | Evidencia | Causa | Arreglo |
|---|----------|----------|-----------|-------|---------|
| 1 | El simulador repone bobinas de 60 kg | Crítica | 1.073 bobinas de fleje < 100 kg desde el 21-11; 404 en 7 días | `_reponer_bobina` copiaba la última bobina; el 21-11 entró la de prueba `PRUEBA-T162-A` de 40 kg | Copia la bobina más pesada del material |
| 1a | Efectos de 1 en los paneles | Crítica | P-313 (150 piezas/h) al 7 % y «cuello de botella»; chatarra 12,8 % turno / 15,9 % RB-1; «muy por debajo del plan»; ~30 bobinas por orden | 5 piezas por bobina; la merma fija por bobina pesa mucho en bobinas pequeñas | Se corrige solo con 1 en cuanto se gasten las 3 bobinas pequeñas que quedan |
| 2 | «La semana anterior: 13 piezas» con 2.370 fabricadas | Alta | `production_logs` 7 al 11-12 | El periodo anterior eran las horas justo antes del lunes (fin de semana) | Misma franja de la semana pasada; «hoy» contra el último día laborable |
| 3 | 238 órdenes «completadas este mes», muchas con 0 kg | Alta | Todas con `updated_at` = 2026-12-14 17:59:45 (arranque) | El panel usaba `updated_at` como fecha de cierre | Fecha de cierre = última producción; sin producción, `created_at` (que no cambia) |
| 4 | El mes empieza «el 30/11/2026» y acaba «el 31/12» | Media | Vista Material | El frontend cortaba la fecha UTC | Fecha en hora de Madrid y último día incluido |
| 5 | Producción a las 13:48 con bobinas recibidas a las 16:04 | Alta | Ficha de OP-1226-017 | En el relleno, recepción y vinculación iban a la hora real | Se fechan un minuto antes de la pieza simulada |
| 6 | Primer acceso tras dormir: 31 s (más de 60 s en el navegador) | Alta | `curl /health` 31,3 s en frío; 0,5 s en caliente | Tres reparaciones del histórico recorrían 326 órdenes contra Neon antes de arrancar uvicorn | Corren en segundo plano, con la API ya respondiendo |
| 7 | «Eficiencia 49 %, empeorando, pero 26 puntos por debajo» | Baja | Vista Planta | Conector fijo | «pero» solo si tendencia y objetivo van en sentidos opuestos |

## Pendientes de decisión de Jorge

| # | Hallazgo | Gravedad | Evidencia | Propuesta |
|---|----------|----------|-----------|-----------|
| A | Todos los puestos gastan bobina, también soldadura (RB-1), armado (AR-1) y esmeriladora (ES-2) | Alta (lo ve cualquiera del metal) | Líneas de los últimos 14 días: RB-1 con ACERO-S355, FLEJE y PERFIL; ES-2 con FLEJE | Solo corte, punzonado y perfilado gastan bobina; el resto trabaja piezas del paso anterior. Choca con D-018 (no producir sin bobina): habría que limitarla a los puestos de primera transformación |
| B | Órdenes «PRUEBA VERIFICACION» visibles en Gestión | Media | OP-1126-216 a 224 (9), y bobinas `PRUEBA-*` | Borrarlas de producción (irreversible) o marcarlas para que no salgan en la demo |
| C | Ningún autocontrol de calidad en el turno | Media | Informe de turno: Autocontroles 0 en todos los puestos; 5 `quality_records` en total | Que el simulador haga autocontroles según el plan de calidad |

## A vigilar tras el despliegue

- 4 puestos «sin orden» (L-3015, PU-80, P-313, P-K300) a las 19:00: con 1
  corregido las órdenes avanzan más rápido; comprobar si siguen ociosos.
- El relleno al despertar tardaba más de 2 minutos y, mientras tanto, el
  panel enseña avisos «sin registrar desde hace 94 min». Con bobinas grandes
  hay muchas menos recepciones y vinculaciones por tramo: medir de nuevo.
- La consola del panel integrado de Claude muestra un fallo al registrar el
  service worker; `sw.js` responde 200, probablemente es del panel. Mirar en
  Chrome normal.
- `test_el_backend_arranca_y_para_el_bucle_del_simulador` tarda 260 s en
  local (también en `main`): el bloqueo del simulador espera a conectar con
  un Postgres que en local no existe. No afecta a producción; alarga la suite.

## T-187: decisiones de Jorge (14-12) aplicadas

1. **Solo los puestos que transforman bobina la vinculan.** Nueva marca `workstations.consume_bobina` (por defecto TRUE: la regla D-018 sigue igual para cualquier puesto no marcado). En la demo, PU-80, PL-220, RB-1, AR-1 y ES-2 quedan en FALSE: trabajan las piezas del paso anterior, limitadas por lo que entrega (WIP), sin consumo ni chatarra de bobina. L-3015, P-313 y P-K300 siguen consumiendo. La reparación de la demo marca los puestos una sola vez (si el supervisor lo cambia en Admin, no se pisa) y suelta las bobinas montadas en esos puestos con `unlink_coil` (devuelve lo no consumido). El panel del operario no pide bobina en esos puestos; Admin permite cambiar la marca.
2. **Órdenes de cientos de piezas.** El simulador lanza órdenes de 200 a 600 piezas, las mismas en toda la cadena; solo el paso que transforma bobina lleva objetivo de material. Un 12 % son repasos: una línea en RB-1 de 20 a 60 piezas («repaso de piezas con defecto de soldadura devueltas por calidad»), que no sirven de plantilla. El histórico anterior no se reescribe.
3. **Pruebas fuera del sistema, sin borrar.** Copia previa: rama de Neon `backup-t187-antes-archivar-pruebas` (sin cómputo). Se trasladaron al tenant `archivo-pruebas` (inactivo, sin usuarios) las 11 órdenes de clientes PRUEBA VERIFICACION / PRUEBA / VERIF T-095, las 4 bobinas PRUEBA-T162-*, 91 movimientos de kardex y 45 consumos. Los 46 `production_logs` de esas órdenes se quedan en la demo porque la tabla es inmutable (trigger ISO 9001): solo cuentan como piezas del 21-11 en el histórico. Para deshacerlo: `UPDATE <tabla> SET tenant_id = <tenant demo> WHERE tenant_id = (SELECT id FROM tenants WHERE slug = 'archivo-pruebas')` en orders, stock_items, material_transactions y material_consumos.

## T-188: arranque en frío y cabeceras paradas (15-12)

- **Arranque en frío.** Cada vez que Fly despertaba la máquina, el contenedor arrancaba Python tres veces: migraciones, siembra y uvicorn. Ahora migraciones y siembra van en `release.sh`, que Fly ejecuta como `release_command` una vez por despliegue (si falla, el despliegue se cancela y sigue la versión anterior). En Fly, `STEELWORKS_MIGRAR_AL_ARRANCAR=0`; en local el entrypoint sigue migrando al arrancar. Las reparaciones de la demo y el relleno siguen en el simulador al despertar.
- **Corte y perfiladoras sin orden.** El simulador solo lanzaba órdenes cuando bajaban de 5 activas, y como todas ya habían pasado por L-3015, P-313 y P-K300, esos puestos esperaban días a que saliera una orden entera. Ahora, si un puesto que consume bobina no tiene nada pendiente, se le lanza una orden nueva copiada de una plantilla que empieza por él (nunca un repaso), con un tope de 9 órdenes activas para no acumular trabajo sin fin delante del cuello de botella (PL-220).

## T-189: el primer visitante veía la planta vacía (15-12)

Al despertar la máquina, la API responde en unos 4 s, pero el simulador tarda unos 40 s en registrar las horas en que estuvo dormida (relleno). El primer visitante cargaba el panel antes y veía el turno a 0. Ahora el proceso marca `poniendo_al_dia` antes de servir la primera petición y lo quita al acabar el primer relleno, limpiando la caché de paneles. `GET /api/v1/demo/estado` lo expone (sin auth ni BD); el Layout de la demo avisa con una franja y, al terminar, vuelve a montar la pantalla para que cargue los datos completos.

## T-190: la previsión de cierre decía 100 % con la planta muy por debajo (15-12)

La previsión proyectaba al cierre el ritmo de toda la planta en la última hora y luego la recortaba al plan. Las perfiladoras rápidas (P-313 a 150 pz/h, P-K300 a 120 pz/h) inflaban ese ritmo aunque les quedaran pocas piezas de su orden: 402 piezas + 6,3 h a unas 250 pz/h daban 1.970, recortado a 1.407 = 100 %, mientras el panel decía «muy por debajo» (402 de 776 a esa hora). Ahora cada puesto proyecta su propio ritmo de la última hora sin pasar de lo que le falta a su orden, y se suma.

## T-191: autocontroles de calidad en el simulador (15-12)

Decisión de Jorge, con su hoja real de controles de operario como referencia: el operario mide en los primeros 15 min de entrar al puesto y después cada 2 h, más o menos; cada control mide varias cotas de la pieza (Le, A, B, C, D), espesor y ancho de chapa y controles de bien/mal (montaje en bastidor, fisuras/rebaba).

- `services/autocontrol_demo.py`: cotas de los 4 modelos que usa la planta (puntal, larguero, viga sigma, columna) y quién mide cada una: el primer paso de la orden mide lo que forma la pieza; punzonadora, paso de taladros y ranuras; plegadora, ángulo y alas; soldadura, la soldadura; el último paso, montaje y acabado. La reparación de la demo solo AÑADE cotas a los planes (si el plan ya tiene alguna, no se toca).
- Valores: nominal ± una o dos décimas con la resolución de cada herramienta (cinta 1 mm, calibre 0,1, micrómetro 0,01, goniómetro 0,5°), deriva pequeña por puesto y turno. Un 3 % de controles saca una cota fuera de tolerancia y un 1 % de los bien/mal sale NOK: el control queda rechazado con nota, el operario ajusta y repite a los 8-20 min, y sale bien.
- `registrar_autocontrol` acepta `momento` (relleno de horas pasadas).
- Corregido de paso: el informe de turno contaba como NOK todo autocontrol con estado `approved` (solo daba por bueno ok/conforme/passed).
- Pendiente si se quiere: apartar a chatarra las piezas fabricadas desde el último control bueno cuando uno sale fuera.
