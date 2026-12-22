// T-198: la gráfica del turno dibuja el mismo plan que enseña la tarjeta.
import { afterEach, expect, it } from 'vitest'
import { cleanup, render, screen } from '@testing-library/react'
import { GraficoTurno } from '../panel/GraficoTurno'

afterEach(cleanup)

const base = {
  serie: [{ minuto: 0, piezas: 0 }, { minuto: 240, piezas: 120 }],
  duracionMin: 480,
  horaInicio: 6,
  transcurridoMin: 240,
  planTurno: 180,
  prevision: null,
}
const puntos = () =>
  screen.getByTestId('linea-plan').getAttribute('points')!.split(' ').map((p) => p.split(',').map(Number))

it('sigue el plan por tramos: a mitad de turno la producción queda por debajo', () => {
  const { container } = render(
    <GraficoTurno
      {...base}
      planSerie={[{ minuto: 0, piezas: 0 }, { minuto: 240, piezas: 140 }, { minuto: 480, piezas: 180 }]}
    />,
  )
  const [, mitad] = puntos()
  const real = container.querySelectorAll('polyline')[1].getAttribute('points')!.split(' ')[1].split(',').map(Number)
  expect(mitad[0]).toBe(real[0])
  expect(real[1]).toBeGreaterThan(mitad[1]) // en SVG, más abajo es más y
})

it('sin tramos dibuja la recta hasta el total', () => {
  render(<GraficoTurno {...base} />)
  expect(puntos()).toHaveLength(2)
})
