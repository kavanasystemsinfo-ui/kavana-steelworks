import type { OrderItem, PanelTurno, QualityRecordOut } from '../lib/api'
import { diaAnterior, fechaYHoraPlanta, turnoActual } from '../lib/tiempo'

/* Lógica pura de las secciones Producción, Calidad y Paradas del panel. */

// ── Producción: los tres turnos del día ──────────────────────────────────────

export type TurnoId = 'A' | 'B' | 'C'

export const TURNOS: { id: TurnoId; nombre: string; horas: string }[] = [
  { id: 'A', nombre: 'Turno A', horas: '06:00–14:00' },
  { id: 'B', nombre: 'Turno B', horas: '14:00–22:00' },
  { id: 'C', nombre: 'Turno C', horas: '22:00–06:00' },
]

/** Color propio de cada turno: se reconoce de un vistazo sin que signifique bien ni mal. */
export const COLOR_TURNO: Record<TurnoId, string> = {
  A: '#2456C9',
  B: '#6D3FC0',
  C: '#0E7C86',
}

export interface TurnoReciente {
  fecha: string
  turno: TurnoId
  actual: boolean
}

/** El turno en curso y los dos anteriores, del más reciente al más antiguo.
 *  Lo que el supervisor mira casi siempre: el turno de ahora y lo que ya produjeron los últimos.
 */
export function turnosRecientes(ahora = new Date()): TurnoReciente[] {
  const { fecha, turno } = turnoActual(ahora)
  const lista: TurnoReciente[] = [{ fecha, turno, actual: true }]
  let dia = fecha
  let i = TURNOS.findIndex((t) => t.id === turno)
  for (let n = 0; n < 2; n++) {
    i -= 1
    if (i < 0) {
      i = TURNOS.length - 1
      dia = diaAnterior(dia)
    }
    lista.push({ fecha: dia, turno: TURNOS[i].id, actual: false })
  }
  return lista
}

// ── Calidad: resumen de los autocontroles de hoy ─────────────────────────────

/** Un control es conforme solo si salió aprobado; rechazado y retrabajo cuentan como fallo. */
export const esConforme = (estado: string) => estado === 'approved'

export type FiltroControles = 'todos' | 'fallos'

export function filtrarControles(records: QualityRecordOut[], filtro: FiltroControles) {
  return filtro === 'fallos' ? records.filter((r) => !esConforme(r.overall_status)) : records
}

export interface ResumenCalidad {
  total: number
  conformes: number
  noConformes: number
  /** % de controles conformes (0-100); null si hoy no hay ninguno. */
  pct: number | null
}

/** Cuenta los controles del día de planta de `ahora` (el día de planta es el de Madrid). */
export function resumenCalidad(records: QualityRecordOut[], ahora = new Date()): ResumenCalidad {
  const hoy = fechaYHoraPlanta(ahora).fecha
  const deHoy = records.filter((r) => fechaYHoraPlanta(new Date(r.created_at)).fecha === hoy)
  const noConformes = deHoy.filter((r) => !esConforme(r.overall_status)).length
  const total = deHoy.length
  return {
    total,
    conformes: total - noConformes,
    noConformes,
    pct: total === 0 ? null : Math.round(((total - noConformes) / total) * 100),
  }
}

// ── Paradas: incidencias de planta pendientes y resueltas ────────────────────

export type FiltroIncidencias = 'pendientes' | 'resueltas' | 'todas'

/** Pendiente = alguien aún tiene que actuar (abierta o en revisión). */
export const esPendiente = (estado: string) => estado === 'abierta' || estado === 'en_revision'

export function filtrarIncidencias<T extends { estado: string }>(
  lista: T[],
  filtro: FiltroIncidencias,
): T[] {
  if (filtro === 'todas') return lista
  return lista.filter((i) => (filtro === 'pendientes') === esPendiente(i.estado))
}

export function contarIncidencias(lista: { estado: string }[]) {
  const pendientes = lista.filter((i) => esPendiente(i.estado)).length
  return { pendientes, resueltas: lista.length - pendientes, total: lista.length }
}

// ── Órdenes: pestañas por estado y buscador ──────────────────────────────────

/** Lo que el panel de turno sabe de una orden en curso: producto, puesto, avance y plazo. */
export type SeguimientoOrden = PanelTurno['ordenes'][number]

export type FiltroOrdenes = 'active' | 'draft' | 'completed' | 'cancelled' | 'todas'

/** Sin tildes ni mayúsculas, para que "logistica" encuentre "Logística". */
export const normalizar = (t: string) =>
  t.normalize('NFD').replace(/\p{Diacritic}/gu, '').toLowerCase().trim()

export function contarOrdenes(orders: { estado: string }[]): Record<FiltroOrdenes, number> {
  const n = (e: string) => orders.filter((o) => o.estado === e).length
  return {
    active: n('active'),
    draft: n('draft'),
    completed: n('completed'),
    cancelled: n('cancelled'),
    todas: orders.length,
  }
}

/** Las órdenes de una pestaña que encajan con lo escrito en el buscador (número, cliente,
 *  producto o puesto). En "En curso" van delante las que van más justas de plazo, en el
 *  mismo orden que ya calcula el panel de turno.
 */
export function filtrarOrdenes(
  orders: OrderItem[],
  seguimiento: SeguimientoOrden[],
  filtro: FiltroOrdenes,
  texto: string,
): OrderItem[] {
  const seg = new Map(seguimiento.map((s, i) => [s.numero, { ...s, rango: i }]))
  const q = normalizar(texto)
  let lista = orders.filter((o) => filtro === 'todas' || o.estado === filtro)
  if (q) {
    lista = lista.filter((o) => {
      const s = seg.get(o.numero)
      const paja = [o.numero, o.cliente, o.workstation_id, s?.producto, s?.puesto]
        .filter(Boolean)
        .join(' ')
      return normalizar(paja).includes(q)
    })
  }
  if (filtro === 'active') {
    const rango = (o: OrderItem) => seg.get(o.numero)?.rango ?? Number.MAX_SAFE_INTEGER
    lista = [...lista].sort((a, b) => rango(a) - rango(b))
  }
  return lista
}
