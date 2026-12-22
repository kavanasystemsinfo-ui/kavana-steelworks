import { render, screen } from '@testing-library/react'
import { describe, expect, it, vi } from 'vitest'
import { ListaParadas } from '../components/ListaParadas'
import { api } from '../lib/api'

describe('ListaParadas', () => {
  it('enseña el cambio de bobina con su duración y su operario (T-212)', async () => {
    vi.spyOn(api, 'getParadas').mockResolvedValue({
      periodo: 'semana',
      total: 1,
      paradas: [
        {
          origen: 'parada',
          puesto: 'PERF-PUN',
          motivo: 'ajustes',
          descripcion: 'Cambio de bobina: sale A-01 y entra A-02',
          operario: 'Antonio Ruiz Ferrer',
          inicio: '2026-12-14T14:00:00+00:00',
          fin: '2026-12-14T14:15:00+00:00',
          minutos: 15,
          abierta: false,
        },
      ],
    })
    render(<ListaParadas periodo="semana" />)

    expect(
      await screen.findByText('Antonio Ruiz Ferrer · Cambio de bobina: sale A-01 y entra A-02'),
    ).toBeInTheDocument()
    expect(screen.getByText('15 min')).toBeInTheDocument()
  })
})
