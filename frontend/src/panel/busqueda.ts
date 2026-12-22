import { useEffect, useState } from 'react'
import { api, type OrderItem } from '../lib/api'

/** Busca en todas las órdenes, también en las antiguas. `null` mientras no hay búsqueda. */
export function useBusquedaOrdenes(texto: string) {
  const [resultado, setResultado] = useState<{ q: string; ordenes: OrderItem[] } | null>(null)
  const [error, setError] = useState('')
  const q = texto.trim()

  useEffect(() => {
    setError('')
    if (q.length < 2) {
      setResultado(null)
      return
    }
    let vivo = true
    // Espera a que se deje de escribir: una petición por búsqueda, no por letra
    const espera = setTimeout(() => {
      api
        .listOrders(q)
        .then((ordenes) => vivo && setResultado({ q, ordenes }))
        .catch(() => vivo && setError('No se pudo buscar. Prueba otra vez.'))
    }, 300)
    return () => {
      vivo = false
      clearTimeout(espera)
    }
  }, [q])

  return {
    ordenes: resultado && resultado.q === q ? resultado.ordenes : null,
    buscando: q.length >= 2 && resultado?.q !== q && !error,
    error,
  }
}
