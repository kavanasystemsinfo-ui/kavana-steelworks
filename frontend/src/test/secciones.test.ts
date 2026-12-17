import { describe, expect, it } from 'vitest'
import type { QualityRecordOut } from '../lib/api'
import {
  contarIncidencias,
  esConforme,
  filtrarControles,
  filtrarIncidencias,
  momentoTurno,
  resumenCalidad,
} from '../panel/secciones'

// 17 dic 2026, 09:50 en Madrid (UTC+1 en invierno) = turno A
const AHORA = new Date('2026-12-17T08:50:00Z')

function control(estado: string, iso: string): QualityRecordOut {
  return {
    id: iso + estado,
    order_id: null,
    workstation_id: 'PERF-LAR',
    overall_status: estado,
    notes: null,
    created_at: iso,
    operator: null,
    measurements: [],
  }
}

describe('momentoTurno', () => {
  it('el turno de ahora está en curso, los anteriores cerrados y los siguientes sin empezar', () => {
    expect(momentoTurno('2026-12-17', 'A', AHORA)).toBe('en_curso')
    expect(momentoTurno('2026-12-17', 'B', AHORA)).toBe('futuro')
    expect(momentoTurno('2026-12-17', 'C', AHORA)).toBe('futuro')
    expect(momentoTurno('2026-12-16', 'C', AHORA)).toBe('pasado')
    expect(momentoTurno('2026-12-18', 'A', AHORA)).toBe('futuro')
  })

  it('de madrugada sigue siendo el turno C del día anterior', () => {
    const madrugada = new Date('2026-12-17T03:00:00Z') // 04:00 en Madrid
    expect(momentoTurno('2026-12-16', 'C', madrugada)).toBe('en_curso')
    expect(momentoTurno('2026-12-16', 'B', madrugada)).toBe('pasado')
    expect(momentoTurno('2026-12-17', 'A', madrugada)).toBe('futuro')
  })
})

describe('resumenCalidad', () => {
  it('cuenta solo los controles de hoy y trata rechazado y retrabajo como fallo', () => {
    const r = resumenCalidad(
      [
        control('approved', '2026-12-17T07:00:00Z'),
        control('approved', '2026-12-17T08:00:00Z'),
        control('rejected', '2026-12-17T08:10:00Z'),
        control('rework', '2026-12-17T08:20:00Z'),
        control('rejected', '2026-12-16T10:00:00Z'), // ayer: no cuenta
      ],
      AHORA,
    )
    expect(r).toEqual({ total: 4, conformes: 2, noConformes: 2, pct: 50 })
  })

  it('sin controles hoy no inventa un porcentaje', () => {
    expect(resumenCalidad([control('approved', '2026-12-16T10:00:00Z')], AHORA).pct).toBeNull()
  })

  it('el día es el de planta, no el UTC: 23:30 en Madrid del 16 ya es 22:30 UTC del 16', () => {
    const r = resumenCalidad(
      [control('approved', '2026-12-17T00:30:00Z')], // 01:30 Madrid del 17
      AHORA,
    )
    expect(r.total).toBe(1)
  })
})

describe('filtrarControles', () => {
  const lista = [control('approved', 'a'), control('rejected', 'b'), control('rework', 'c')]
  it('"fallos" deja los no conformes y "todos" no toca nada', () => {
    expect(filtrarControles(lista, 'fallos').map((r) => r.created_at)).toEqual(['b', 'c'])
    expect(filtrarControles(lista, 'todos')).toHaveLength(3)
    expect(esConforme('approved')).toBe(true)
  })
})

describe('incidencias', () => {
  const lista = [
    { id: 1, estado: 'abierta' },
    { id: 2, estado: 'en_revision' },
    { id: 3, estado: 'resuelta' },
    { id: 4, estado: 'cerrada' },
  ]
  it('pendientes son las abiertas y en revisión; resueltas, las resueltas y cerradas', () => {
    expect(filtrarIncidencias(lista, 'pendientes').map((i) => i.id)).toEqual([1, 2])
    expect(filtrarIncidencias(lista, 'resueltas').map((i) => i.id)).toEqual([3, 4])
    expect(filtrarIncidencias(lista, 'todas')).toHaveLength(4)
    expect(contarIncidencias(lista)).toEqual({ pendientes: 2, resueltas: 2, total: 4 })
  })
})
