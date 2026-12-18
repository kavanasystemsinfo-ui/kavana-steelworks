import { render, screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { MotivosParada, PantallaParada } from '../components/ParadaMaquina'

const parada = {
  id: 'p1', puesto: 'LINEA-1', motivo: 'averia', motivo_texto: 'avería', nota: null,
  inicio: new Date(Date.now() - 75_000).toISOString(), fin: null,
}

describe('Paradas con un toque', () => {
  afterEach(() => vi.unstubAllGlobals())

  it('un toque en el motivo abre la parada del puesto', async () => {
    const fetchMock = vi.fn().mockResolvedValue({ ok: true, json: async () => parada })
    vi.stubGlobal('fetch', fetchMock)
    const onParada = vi.fn()
    render(<MotivosParada puesto="LINEA-1" orderId="O1" lineId="L1" onParada={onParada} onError={vi.fn()} />)

    for (const m of ['Avería', 'Ajustes', 'Cambio de modelo', 'Limpieza', 'Mantenimiento', 'Otros']) {
      expect(screen.getByRole('button', { name: m })).toBeInTheDocument()
    }
    await userEvent.setup().click(screen.getByRole('button', { name: 'Avería' }))
    expect(JSON.parse(String(fetchMock.mock.calls[0][1].body))).toEqual({
      puesto: 'LINEA-1', motivo: 'averia', order_id: 'O1', line_id: 'L1',
    })
    expect(onParada).toHaveBeenCalledWith(parada)
  })

  it('los motivos se agrupan por tipo (el color no es la única pista)', () => {
    render(<MotivosParada puesto="LINEA-1" onParada={vi.fn()} onError={vi.fn()} />)
    const grupos: Record<string, string[]> = {
      Imprevisto: ['Avería'],
      'Producción': ['Ajustes', 'Cambio de modelo'],
      Planificada: ['Limpieza', 'Mantenimiento'],
      'Sin clasificar': ['Otros'],
    }
    for (const [grupo, botones] of Object.entries(grupos)) {
      const g = screen.getByRole('group', { name: grupo })
      expect(within(g).getAllByRole('button').map((b) => b.textContent)).toEqual(botones)
    }
  })

  it('la pantalla de parada cuenta el tiempo y vuelve a producir con la nota', async () => {
    const fetchMock = vi.fn().mockResolvedValue({ ok: true, json: async () => ({ ...parada, fin: 'x' }) })
    vi.stubGlobal('fetch', fetchMock)
    const onFin = vi.fn()
    render(<PantallaParada parada={parada} orden="OP-1" onCambio={vi.fn()} onFin={onFin} onError={vi.fn()} />)
    const user = userEvent.setup()

    expect(screen.getByRole('heading', { name: 'Avería' })).toBeInTheDocument()
    expect(screen.getByText(/^01:1\d$/)).toBeInTheDocument()
    await user.type(screen.getByPlaceholderText(/cuchilla/i), 'motor caliente')
    await user.click(screen.getByRole('button', { name: /volver a producir/i }))
    const [url, init] = fetchMock.mock.calls[0]
    expect(String(url)).toContain('/production/paradas/p1/fin')
    expect(JSON.parse(String(init.body))).toEqual({ nota: 'motor caliente' })
    expect(onFin).toHaveBeenCalled()
  })

  it('el campo de la nota tiene fondo blanco fijo, así que su texto no sigue el tema', () => {
    render(<PantallaParada parada={parada} orden="OP-1" onCambio={vi.fn()} onFin={vi.fn()} onError={vi.fn()} />)
    const campo = screen.getByPlaceholderText(/cuchilla/i)
    // En tema oscuro text-p-texto es casi blanco: blanco sobre blanco.
    expect(campo.className).toContain('bg-white')
    expect(campo.className).not.toContain('text-p-texto')
    expect(campo.className).toMatch(/text-\[#/)
  })
})
