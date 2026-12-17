/** Formatos de cifras del panel de mando (es-ES, como se lee en planta). */

import { diaAnterior, fechaYHoraPlanta, TZ_PLANTA } from '../lib/tiempo'

/** Punto de miles también con 4 cifras (1.180): es-ES no lo pone por defecto. */
const AGRUPAR = { useGrouping: 'always' } as unknown as Intl.NumberFormatOptions

export const fmtNum = (n: number | null | undefined, dec = 0) =>
  n === null || n === undefined
    ? '--'
    : n.toLocaleString('es-ES', { ...AGRUPAR, maximumFractionDigits: dec })

/** Minutos como duración legible: "46 min", "1 h 12 min", "3 h", "3 d 4 h". */
export function fmtDuracion(min: number | null | undefined): string {
  if (min === null || min === undefined) return '--'
  const total = Math.round(min)
  if (total < 60) return `${total} min`
  if (total >= 24 * 60) {
    const d = Math.floor(total / (24 * 60))
    const h = Math.floor((total % (24 * 60)) / 60)
    return h === 0 ? `${d} d` : `${d} d ${h} h`
  }
  const h = Math.floor(total / 60)
  const m = total % 60
  return m === 0 ? `${h} h` : `${h} h ${m} min`
}

/** Horas de trabajo: a partir de un día se dejan en horas ("117 h"), porque "4 d 21 h"
 *  parece tiempo de calendario. */
export function fmtHorasTrabajo(horas: number): string {
  return horas < 24 ? fmtDuracion(horas * 60) : `${fmtNum(Math.round(horas))} h`
}

/** "1 puesto", "2 puestos". */
export const plural = (n: number, uno: string, varios: string) =>
  `${fmtNum(n)} ${n === 1 ? uno : varios}`

const FORMATO_HORA = new Intl.DateTimeFormat('es-ES', {
  timeZone: TZ_PLANTA,
  hour: '2-digit',
  minute: '2-digit',
  hourCycle: 'h23',
})

/** Hora de planta (Madrid) HH:MM de un ISO o de una fecha. */
export function horaPlanta(instante: string | Date): string {
  return FORMATO_HORA.format(typeof instante === 'string' ? new Date(instante) : instante)
}

const DIAS = ['dom', 'lun', 'mar', 'mié', 'jue', 'vie', 'sáb']
const MESES = ['ene', 'feb', 'mar', 'abr', 'may', 'jun', 'jul', 'ago', 'sep', 'oct', 'nov', 'dic']

/** Entrega en planta: "Hoy 22:00", "Mañana 10:00" o "mié 28 oct". */
export function fmtEntrega(iso: string, ahora = new Date()): string {
  const fecha = new Date(iso)
  const manana = new Date(ahora.getTime() + 24 * 3600 * 1000)
  const diaEntrega = fechaYHoraPlanta(fecha).fecha
  if (diaEntrega === fechaYHoraPlanta(ahora).fecha) return `Hoy ${horaPlanta(iso)}`
  if (diaEntrega === fechaYHoraPlanta(manana).fecha) return `Mañana ${horaPlanta(iso)}`
  const p = new Date(`${diaEntrega}T12:00:00Z`)
  return `${DIAS[p.getUTCDay()]} ${p.getUTCDate()} ${MESES[p.getUTCMonth()]}`
}

/** Un día de planta (YYYY-MM-DD) como se dice en voz alta: "Hoy", "Ayer" o "mié 16 dic". */
export function etiquetaDia(fecha: string, ahora = new Date()): string {
  const hoy = fechaYHoraPlanta(ahora).fecha
  if (fecha === hoy) return 'Hoy'
  if (fecha === diaAnterior(hoy)) return 'Ayer'
  const p = new Date(`${fecha}T12:00:00Z`)
  return `${DIAS[p.getUTCDay()]} ${p.getUTCDate()} ${MESES[p.getUTCMonth()]}`
}

/** Un tramo de tiempo para leerlo de un vistazo: el día y "09:12 – 10:05".
 *  Sin hora de fin (sigue en marcha) pone "en curso"; si acaba otro día lo avisa. */
export function fmtTramo(
  inicioIso: string,
  finIso: string | null,
  ahora = new Date(),
): { dia: string; rango: string } {
  const diaInicio = fechaYHoraPlanta(new Date(inicioIso)).fecha
  const dia = etiquetaDia(diaInicio, ahora)
  if (!finIso) return { dia, rango: `${horaPlanta(inicioIso)} – en curso` }
  const otroDia = fechaYHoraPlanta(new Date(finIso)).fecha !== diaInicio
  return {
    dia,
    rango: `${horaPlanta(inicioIso)} – ${horaPlanta(finIso)}${otroDia ? ' (día siguiente)' : ''}`,
  }
}
