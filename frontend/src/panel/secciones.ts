import type { QualityRecordOut } from '../lib/api'
import { fechaYHoraPlanta, turnoActual } from '../lib/tiempo'

/* Lógica pura de las secciones Producción, Calidad y Paradas del panel. */

// ── Producción: los tres turnos del día ──────────────────────────────────────

export type TurnoId = 'A' | 'B' | 'C'

export const TURNOS: { id: TurnoId; nombre: string; horas: string }[] = [
  { id: 'A', nombre: 'Turno A', horas: '06:00–14:00' },
  { id: 'B', nombre: 'Turno B', horas: '14:00–22:00' },
  { id: 'C', nombre: 'Turno C', horas: '22:00–06:00' },
]

/** Dónde está un turno respecto a ahora: sin empezar, en curso o ya cerrado. */
export function momentoTurno(
  fecha: string,
  turno: TurnoId,
  ahora = new Date(),
): 'futuro' | 'en_curso' | 'pasado' {
  const actual = turnoActual(ahora)
  if (fecha > actual.fecha) return 'futuro'
  if (fecha < actual.fecha) return 'pasado'
  const orden = (t: TurnoId) => TURNOS.findIndex((x) => x.id === t)
  if (orden(turno) > orden(actual.turno)) return 'futuro'
  return turno === actual.turno ? 'en_curso' : 'pasado'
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
