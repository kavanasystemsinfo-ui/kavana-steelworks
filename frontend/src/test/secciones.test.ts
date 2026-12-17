import { describe, expect, it } from 'vitest'
import type { OrderItem, QualityRecordOut } from '../lib/api'
import {
  contarIncidencias,
  contarOrdenes,
  filtrarOrdenes,
  type SeguimientoOrden,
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

describe('órdenes: pestañas y buscador', () => {
  const orden = (numero: string, estado: string, cliente: string | null, puesto: string | null = null): OrderItem => ({
    id: numero, numero, estado, cliente, fecha_entrega: null, workstation_id: puesto,
  })
  const ordenes = [
    orden('OP-1', 'completed', 'Logística y Montajes'),
    orden('OP-2', 'active', 'Ferretería del Este', 'PERF-LAR'),
    orden('OP-3', 'active', 'Almacenes Rodrigo'),
    orden('OP-4', 'draft', null),
    orden('OP-5', 'cancelled', 'Ferretería del Este'),
    orden('OP-6', 'active', 'Metálicas del Sur'),
  ]
  const seg = (numero: string, extra: Partial<SeguimientoOrden> = {}): SeguimientoOrden => ({
    numero, producto: null, cliente: null, puesto: null, piezas: 0, objetivo: 0,
    entrega: null, horas_faltan: null, horas_quedan: null, estado: 'a_tiempo', ...extra,
  })

  it('cuenta las órdenes de cada pestaña', () => {
    expect(contarOrdenes(ordenes)).toEqual({ active: 3, draft: 1, completed: 1, cancelled: 1, todas: 6 })
  })

  it('cada pestaña deja solo las suyas y "Todas" no quita ninguna', () => {
    expect(filtrarOrdenes(ordenes, [], 'completed', '').map((o) => o.numero)).toEqual(['OP-1'])
    expect(filtrarOrdenes(ordenes, [], 'draft', '').map((o) => o.numero)).toEqual(['OP-4'])
    expect(filtrarOrdenes(ordenes, [], 'todas', '')).toHaveLength(6)
  })

  it('en curso salen primero las que el panel pone delante (las más justas de plazo)', () => {
    const lista = filtrarOrdenes(ordenes, [seg('OP-6'), seg('OP-2')], 'active', '')
    expect(lista.map((o) => o.numero)).toEqual(['OP-6', 'OP-2', 'OP-3']) // OP-3 sin seguimiento, al final
  })

  it('el buscador no distingue tildes ni mayúsculas y mira número, cliente, puesto y producto', () => {
    expect(filtrarOrdenes(ordenes, [], 'todas', 'logistica').map((o) => o.numero)).toEqual(['OP-1'])
    expect(filtrarOrdenes(ordenes, [], 'todas', 'op-5').map((o) => o.numero)).toEqual(['OP-5'])
    expect(filtrarOrdenes(ordenes, [], 'todas', 'perf-lar').map((o) => o.numero)).toEqual(['OP-2'])
    const conProducto = [seg('OP-3', { producto: 'Bastidor 1.100 × 3.000', puesto: 'PRE-1' })]
    expect(filtrarOrdenes(ordenes, conProducto, 'todas', 'bastidor').map((o) => o.numero)).toEqual(['OP-3'])
    expect(filtrarOrdenes(ordenes, conProducto, 'todas', 'pre-1').map((o) => o.numero)).toEqual(['OP-3'])
  })

  it('el buscador se combina con la pestaña', () => {
    expect(filtrarOrdenes(ordenes, [], 'active', 'ferreteria').map((o) => o.numero)).toEqual(['OP-2'])
    expect(filtrarOrdenes(ordenes, [], 'active', 'zzz')).toEqual([])
  })
})
