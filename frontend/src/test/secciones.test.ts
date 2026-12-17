import { describe, expect, it } from 'vitest'
import type { QualityRecordOut } from '../lib/api'
import {
  contarIncidencias,
  esConforme,
  filtrarControles,
  filtrarIncidencias,
  turnosRecientes,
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

describe('turnosRecientes', () => {
  it('el primero es el turno de ahora y los otros dos, los dos anteriores', () => {
    // 09:50 del 17 dic = turno A: delante van el C de ayer y el B de ayer
    expect(turnosRecientes(AHORA)).toEqual([
      { fecha: '2026-12-17', turno: 'A', actual: true },
      { fecha: '2026-12-16', turno: 'C', actual: false },
      { fecha: '2026-12-16', turno: 'B', actual: false },
    ])
  })

  it('por la tarde (turno B) los anteriores son el A de hoy y el C de ayer', () => {
    const tarde = new Date('2026-12-17T15:00:00Z') // 16:00 en Madrid
    expect(turnosRecientes(tarde).map((t) => `${t.fecha} ${t.turno}`)).toEqual([
      '2026-12-17 B',
      '2026-12-17 A',
      '2026-12-16 C',
    ])
  })

  it('de madrugada el turno C en curso es el de la víspera y los anteriores no pasan por turnos futuros', () => {
    const madrugada = new Date('2026-12-17T03:00:00Z') // 04:00 en Madrid
    expect(turnosRecientes(madrugada).map((t) => `${t.fecha} ${t.turno}`)).toEqual([
      '2026-12-16 C',
      '2026-12-16 B',
      '2026-12-16 A',
    ])
  })

  it('cruza el cambio de mes', () => {
    const ene = new Date('2027-01-01T08:00:00Z') // 09:00 del 1 de enero, turno A
    expect(turnosRecientes(ene).map((t) => t.fecha)).toEqual(['2027-01-01', '2026-12-31', '2026-12-31'])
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
