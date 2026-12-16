import { useEffect, useState } from 'react'
import { api } from '../lib/api'
import type { PanelPlanta, PeriodoPlanta } from '../lib/api'

export const PERIODOS: { valor: PeriodoPlanta; texto: string }[] = [
  { valor: 'hoy', texto: 'Hoy' },
  { valor: 'semana', texto: 'Esta semana' },
  { valor: '8semanas', texto: 'Últimas 8 semanas' },
]

export const NOMBRE: Record<PeriodoPlanta, { este: string; anterior: string; corto: string }> = {
  hoy: { este: 'hoy', anterior: 'el día laborable anterior a esta hora', corto: 'día anterior' },
  semana: { este: 'esta semana', anterior: 'la semana pasada a esta hora', corto: 'sem. pasada' },
  '8semanas': { este: 'en 8 semanas', anterior: 'las 8 semanas anteriores', corto: 'periodo anterior' },
}

/** Cifras de la planta en un periodo. `datos` solo llega cuando es el del periodo pedido. */
export function usePlanta(periodo: PeriodoPlanta) {
  const [datos, setDatos] = useState<PanelPlanta | null>(null)
  const [error, setError] = useState('')

  useEffect(() => {
    let vivo = true
    setError('')
    api
      .getPlanta(periodo)
      .then((d) => vivo && setDatos(d))
      .catch((e) => vivo && setError(e instanceof Error ? e.message : 'Error de conexión'))
    return () => {
      vivo = false
    }
  }, [periodo])

  return { datos: datos && datos.periodo === periodo ? datos : null, error }
}
