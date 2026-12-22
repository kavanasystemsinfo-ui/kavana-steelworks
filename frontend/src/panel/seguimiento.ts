import type { EventoTraza, PasoOrden, SesionPuesto } from '../lib/api'
import { fechaYHoraPlanta } from '../lib/tiempo'
import type { Tono } from './tokens'

/** Estado de la orden en palabras de planta. */
export const ESTADO_DE_ORDEN: Record<string, { texto: string; tono: Tono }> = {
  draft: { texto: 'Borrador', tono: 'gris' },
  active: { texto: 'En curso', tono: 'gris' },
  completed: { texto: 'Completada', tono: 'ok' },
  cancelled: { texto: 'Cancelada', tono: 'mal' },
}

/* Lógica pura del seguimiento de una orden: qué filtros hay y qué deja pasar cada uno. */

export interface FiltrosOrden {
  operario: string
  turno: string
  puesto: string
  /** Día de planta YYYY-MM-DD. */
  dia: string
}

export const SIN_FILTROS: FiltrosOrden = { operario: '', turno: '', puesto: '', dia: '' }

export const diaDe = (iso: string) => fechaYHoraPlanta(new Date(iso)).fecha

export const hayFiltros = (f: FiltrosOrden) => Object.values(f).some(Boolean)

export function filtrarEventos(eventos: EventoTraza[], f: FiltrosOrden): EventoTraza[] {
  return eventos.filter(
    (e) =>
      (!f.operario || e.quien === f.operario) &&
      (!f.turno || e.turno === f.turno) &&
      (!f.puesto || e.puesto === f.puesto) &&
      (!f.dia || diaDe(e.timestamp) === f.dia),
  )
}

const pasaSesion = (s: SesionPuesto, f: FiltrosOrden) =>
  (!f.operario || s.operario === f.operario) &&
  (!f.turno || s.turno === f.turno) &&
  // Una sesión de noche toca dos días: sale en los dos
  (!f.dia || diaDe(s.inicio) === f.dia || diaDe(s.fin) === f.dia)

/** Los puestos del recorrido con solo las sesiones que encajan. Sin filtros salen todos,
 *  también los que aún no han empezado; con filtros, solo donde hay algo que enseñar. */
export function filtrarRecorrido(pasos: PasoOrden[], f: FiltrosOrden): PasoOrden[] {
  if (!hayFiltros(f)) return pasos
  const soloPuesto = !f.operario && !f.turno && !f.dia
  return pasos
    .filter((p) => !f.puesto || p.puesto === f.puesto)
    .map((p) => ({ ...p, sesiones: p.sesiones.filter((s) => pasaSesion(s, f)) }))
    .filter((p) => soloPuesto || p.sesiones.length > 0)
}

/** Lo que se puede elegir en cada filtro: solo lo que existe en esta orden. */
export function opcionesFiltro(eventos: EventoTraza[], pasos: PasoOrden[]) {
  const unicos = (v: (string | null)[]) => [...new Set(v.filter((x): x is string => Boolean(x)))]
  return {
    operarios: unicos(eventos.map((e) => e.quien)).sort((a, b) => a.localeCompare(b, 'es')),
    turnos: unicos(eventos.map((e) => e.turno)).sort(),
    puestos: unicos(pasos.map((p) => p.puesto)),
    dias: unicos(eventos.map((e) => diaDe(e.timestamp))).sort().reverse(),
  }
}
