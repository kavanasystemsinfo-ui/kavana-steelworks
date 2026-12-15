import { useEffect, useState } from 'react'
import { api } from '../../lib/api'

const INTERVALO_MS = 3000
const MAX_CONSULTAS = 60 // 3 min: si no termina, se deja de preguntar

/** Mientras el servidor de la demo registra las horas en que estuvo dormido, los paneles
 *  salen a medias. Pregunta cada 3 s; cuando termina, sube `version` para que el Layout
 *  vuelva a montar la pantalla y cargue los datos completos (T-189). */
export function usePuestaAlDia(activo: boolean) {
  const [poniendoAlDia, setPoniendoAlDia] = useState(false)
  const [version, setVersion] = useState(0)

  useEffect(() => {
    if (!activo) return
    let vivo = true
    let estaba = false
    let consultas = 0
    let temporizador: ReturnType<typeof setTimeout> | undefined
    const consultar = async () => {
      consultas += 1
      let ahora = false
      try {
        ahora = (await api.getEstadoDemo()).poniendo_al_dia
      } catch {
        ahora = false
      }
      if (!vivo) return
      setPoniendoAlDia(ahora)
      if (estaba && !ahora) setVersion((v) => v + 1)
      estaba = ahora
      if (ahora && consultas < MAX_CONSULTAS) temporizador = setTimeout(consultar, INTERVALO_MS)
      else if (ahora) setPoniendoAlDia(false)
    }
    consultar()
    return () => {
      vivo = false
      if (temporizador) clearTimeout(temporizador)
    }
  }, [activo])

  return { poniendoAlDia, version }
}
