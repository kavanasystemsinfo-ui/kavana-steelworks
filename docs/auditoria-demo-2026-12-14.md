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
