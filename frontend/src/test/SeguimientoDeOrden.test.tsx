import { render, screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { SeguimientoDeOrden } from '../components/SeguimientoDeOrden'

const produce = (hora: string, cantidad: number) => ({
  hora, accion: 'produce', texto: 'Produce', cantidad, bobina: 'CH-221226-01', kg_material: 10, nota: null,
})

const sesion = (operario: string, turno: string, inicio: string, fin: string, piezas: number) => ({
  operario, turno, inicio, fin, piezas, orden: 'OP-1', orden_id: 'o1', linea: 1, minutos: 60,
  chatarra_kg: 0, kg_material: 10, bobinas: ['CH-221226-01'], eventos: [produce(inicio, piezas)],
})

const evento = (id: string, timestamp: string, categoria: string, titulo: string, quien: string, turno: string, puesto: string, cantidad: number | null = null) => ({
  id, timestamp, categoria, titulo, detalle: '', quien, turno, puesto, cantidad,
  unidad: cantidad === null ? null : 'uds',
})

const ficha = {
  resumen: {
    numero: 'OP-1', estado: 'active', cliente: 'Ferretería', fecha_entrega: null,
    piezas_producidas: 30, piezas_objetivo: 100, merma_kg: 0, kg_consumidos: 20, kg_por_bobina: [],
    personas: [], paradas_minutos: 0, paradas_abiertas: 0, incidencias: 0,
    eficiencia_media_uds_h: null, lineas: [], generada_en: '2026-12-22T20:00:00Z',
  },
  recorrido: [
    {
      linea: 1, puesto: 'PLE-1', nombre: 'Plegadora', estado: 'in_progress', producidas: 30, total: 100,
      sesiones: [
        sesion('Alberto', 'A', '2026-12-21T09:00:00Z', '2026-12-21T10:00:00Z', 10),
        sesion('Fernando', 'B', '2026-12-22T14:02:00Z', '2026-12-22T15:02:00Z', 20),
      ],
    },
    { linea: 2, puesto: 'PIN-1', nombre: 'Pintura', estado: 'pending', producidas: 0, total: 100, sesiones: [] },
  ],
  linea_tiempo: [
    evento('e3', '2026-12-22T15:00:00Z', 'calidad', 'Autocontrol de calidad: conforme', 'Fernando', 'B', 'PLE-1'),
    evento('e2', '2026-12-22T14:02:00Z', 'produccion', 'Producción', 'Fernando', 'B', 'PLE-1', 20),
    evento('e1', '2026-12-21T09:00:00Z', 'bobina', 'Bobina CH-221226-01 vinculada', 'Alberto', 'A', 'PLE-1'),
  ],
  categorias: ['produccion', 'calidad', 'bobina', 'parada', 'incidencia', 'estado'],
}

beforeEach(() => {
  vi.stubGlobal('fetch', vi.fn(() => Promise.resolve({ ok: true, json: async () => ficha })))
})
afterEach(() => vi.unstubAllGlobals())

async function abrir() {
  const onVerPuesto = vi.fn()
  render(<SeguimientoDeOrden id="o1" onVolver={() => {}} onVerPuesto={onVerPuesto} />)
  await screen.findByRole('heading', { name: /Orden OP-1/ })
  return { user: userEvent.setup(), onVerPuesto }
}
const registros = () => screen.getByRole('list', { name: 'Registros de la orden' })

describe('Seguimiento de una orden (T-211)', () => {
  it('cada puesto dice quién trabajó, en qué turno y a qué hora, y qué falta por empezar', async () => {
    const { user, onVerPuesto } = await abrir()
    const plegadora = screen.getByRole('listitem', { name: 'Paso 1: Plegadora' })
    expect(plegadora).toHaveTextContent('Fernando')
    expect(plegadora).toHaveTextContent(/Turno B · .*15:02 – 16:02/)
    expect(screen.getByRole('listitem', { name: 'Paso 2: Pintura' })).toHaveTextContent(
      'Todavía no ha trabajado nadie',
    )
    await user.click(screen.getByRole('button', { name: 'Ver puesto PLE-1' }))
    expect(onVerPuesto).toHaveBeenCalledWith('PLE-1')
  })

  it('el detalle de cada registro está plegado hasta que se pulsa a la persona', async () => {
    const { user } = await abrir()
    expect(screen.queryByRole('table')).not.toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: /Fernando/ }))
    expect(screen.getByRole('table', { name: /sesión de Fernando/ })).toHaveTextContent('20 piezas')
  })

  it('de entrada no salen los apuntes de piezas; en Todo sí', async () => {
    const { user } = await abrir()
    expect(within(registros()).queryByText('Producción')).not.toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: 'Todo (3)' }))
    expect(within(registros()).getByText('Producción')).toBeInTheDocument()
  })

  it('filtrar por operario deja solo lo suyo en el recorrido y en los registros', async () => {
    const { user } = await abrir()
    await user.selectOptions(screen.getByLabelText('Operario'), 'Alberto')
    expect(screen.queryByRole('button', { name: /Fernando/ })).not.toBeInTheDocument()
    expect(screen.queryByRole('listitem', { name: 'Paso 2: Pintura' })).not.toBeInTheDocument()
    expect(within(registros()).getAllByRole('listitem')).toHaveLength(1)

    await user.click(screen.getByRole('button', { name: 'Quitar filtros' }))
    expect(screen.getByRole('button', { name: /Fernando/ })).toBeInTheDocument()
  })

  it('los filtros de turno y fecha se suman, y si no queda nada lo dice', async () => {
    const { user } = await abrir()
    await user.selectOptions(screen.getByLabelText('Turno'), 'B')
    await user.selectOptions(screen.getByLabelText('Fecha'), '2026-12-21')
    expect(screen.getByText('Nadie trabajó en la orden con esos filtros.')).toBeInTheDocument()
    expect(screen.getByText('No hay registros de este tipo con esos filtros.')).toBeInTheDocument()
  })
})
