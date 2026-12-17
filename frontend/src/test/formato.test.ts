import { describe, expect, it } from 'vitest'
import { etiquetaDia, fmtDuracion, fmtEntrega, fmtTramo, horaPlanta } from '../panel/formato'

describe('fmtDuracion', () => {
  it('minutos y horas como siempre', () => {
    expect(fmtDuracion(46)).toBe('46 min')
    expect(fmtDuracion(72)).toBe('1 h 12 min')
    expect(fmtDuracion(180)).toBe('3 h')
  })
  it('las duraciones de un día o más se dicen en días, nunca en cientos de horas', () => {
    expect(fmtDuracion(1956 * 60 + 37)).toBe('81 d 12 h')
    expect(fmtDuracion(24 * 60)).toBe('1 d')
    expect(fmtDuracion(3 * 24 * 60 + 4 * 60 + 20)).toBe('3 d 4 h')
  })
  it('sin dato', () => {
    expect(fmtDuracion(null)).toBe('--')
  })
})

describe('hora de planta (Madrid)', () => {
  it('invierno UTC+1 y verano UTC+2', () => {
    expect(horaPlanta('2026-11-05T04:21:00Z')).toBe('05:21')
    expect(horaPlanta('2026-07-15T04:21:00Z')).toBe('06:21')
  })
  it('la entrega usa el día y la hora de Madrid', () => {
    const ahora = new Date('2026-11-05T09:00:00Z')
    expect(fmtEntrega('2026-11-05T21:00:00Z', ahora)).toBe('Hoy 22:00')
    expect(fmtEntrega('2026-11-06T09:00:00Z', ahora)).toBe('Mañana 10:00')
    expect(fmtEntrega('2026-11-10T09:00:00Z', ahora)).toBe('mar 10 nov')
  })
})

describe('tramo de una parada: día, hora de inicio y de fin', () => {
  const ahora = new Date('2026-12-17T10:00:00Z') // 11:00 en Madrid

  it('el día se dice como se habla: hoy, ayer o la fecha', () => {
    expect(etiquetaDia('2026-12-17', ahora)).toBe('Hoy')
    expect(etiquetaDia('2026-12-16', ahora)).toBe('Ayer')
    expect(etiquetaDia('2026-12-14', ahora)).toBe('lun 14 dic')
  })

  it('una parada cerrada da hora de inicio y de fin en horario de planta', () => {
    expect(fmtTramo('2026-12-17T08:12:00Z', '2026-12-17T09:05:00Z', ahora)).toEqual({
      dia: 'Hoy',
      rango: '09:12 – 10:05',
    })
  })

  it('una parada abierta no inventa la hora de fin', () => {
    expect(fmtTramo('2026-12-17T09:30:00Z', null, ahora).rango).toBe('10:30 – en curso')
  })

  it('si acaba al día siguiente lo avisa, con el día del inicio', () => {
    const t = fmtTramo('2026-12-16T22:30:00Z', '2026-12-16T23:45:00Z', ahora) // 23:30 → 00:45
    expect(t).toEqual({ dia: 'Ayer', rango: '23:30 – 00:45 (día siguiente)' })
  })
})
