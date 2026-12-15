// T-189: al despertar la demo, el Layout avisa mientras se registran las horas dormidas y,
// al terminar, vuelve a montar la pantalla para que cargue los datos completos.
import { afterEach, describe, expect, it, vi } from 'vitest'
import { act, cleanup, render, screen } from '@testing-library/react'
import { useEffect } from 'react'
import { MemoryRouter, Route, Routes } from 'react-router-dom'
import { Layout } from '../components/layout/Layout'
import * as api from '../lib/api'

vi.mock('../lib/api', () => ({
  api: { logout: vi.fn(), getEstadoDemo: vi.fn() },
  getJwtPayload: vi.fn(),
}))

let montajes = 0
function Panel() {
  useEffect(() => {
    montajes += 1
  }, [])
  return <p>Panel supervisor</p>
}

function montar() {
  return render(
    <MemoryRouter initialEntries={['/supervisor']}>
      <Routes>
        <Route element={<Layout />}>
          <Route path="/supervisor" element={<Panel />} />
        </Route>
      </Routes>
    </MemoryRouter>,
  )
}

describe('Layout: demo poniéndose al día', () => {
  afterEach(() => {
    cleanup()
    vi.useRealTimers()
    vi.clearAllMocks()
    montajes = 0
  })

  it('avisa mientras se pone al día y recarga la pantalla al terminar', async () => {
    vi.useFakeTimers()
    vi.mocked(api.getJwtPayload).mockReturnValue({ role: 'supervisor', demo: true } as never)
    localStorage.setItem('steelworks-tour-visto-supervisor', 'true')
    vi.mocked(api.api.getEstadoDemo)
      .mockResolvedValueOnce({ poniendo_al_dia: true })
      .mockResolvedValue({ poniendo_al_dia: false })

    montar()
    await act(async () => {})
    expect(screen.getByRole('status').textContent).toMatch(/Poniendo la planta al día/)
    expect(montajes).toBe(1)

    await act(async () => {
      await vi.advanceTimersByTimeAsync(3000)
    })
    expect(screen.queryByRole('status')).toBeNull()
    expect(montajes).toBe(2) // la pantalla se volvió a montar y recarga sus datos
  })

  it('sin puesta al día no avisa ni recarga', async () => {
    vi.mocked(api.getJwtPayload).mockReturnValue({ role: 'supervisor', demo: true } as never)
    localStorage.setItem('steelworks-tour-visto-supervisor', 'true')
    vi.mocked(api.api.getEstadoDemo).mockResolvedValue({ poniendo_al_dia: false })

    montar()
    await act(async () => {})
    expect(screen.queryByRole('status')).toBeNull()
    expect(montajes).toBe(1)
  })
})
