import { useEffect, useState } from 'react'
import { api } from '../lib/api'
import type { EstadoOrdenTurno, EstadoPuestoTurno, PanelTurno } from '../lib/api'
import { fmtDuracion, fmtNum, plural } from './formato'
import type { Tono } from './tokens'

/** Datos de la vista Turno, refrescados cada 60 s (los comparten la vista y el modo TV).
 *  El sondeo se pausa cuando la pestaña está oculta (visibilitychange) y al volver
 *  carga una vez de inmediato.
 */
export function useTurno() {
  const [datos, setDatos] = useState<PanelTurno | null>(null)
  const [error, setError] = useState('')

  useEffect(() => {
    let vivo = true
    let timer: ReturnType<typeof setInterval> | null = null
    const INTERVALO_MS = 60000 // 60 s

    const cargar = () =>
      api
        .getTurno()
        .then((d) => {
          if (!vivo) return
          setDatos(d)
          setError('')
        })
        .catch((e) => vivo && setError(e instanceof Error ? e.message : 'Error de conexión'))

    const iniciar = () => {
      cargar()
      timer = setInterval(cargar, INTERVALO_MS)
    }

    const parar = () => {
      if (timer) {
        clearInterval(timer)
        timer = null
      }
    }

    // Pausar/reanudar con visibilitychange
    const manejarVisibilidad = () => {
      if (document.hidden) {
        parar()
      } else {
        iniciar()
      }
    }

    document.addEventListener('visibilitychange', manejarVisibilidad)
    iniciar()

    return () => {
      vivo = false
      document.removeEventListener('visibilitychange', manejarVisibilidad)
      parar()
    }
  }, [])

  return { datos, error }
}

/** Cómo va el turno contra el plan a esta hora. */
export function ritmoTurno(d: PanelTurno): { texto: string; tono: Tono } | null {
  if (d.planta_parada || !d.plan_ahora) return null
  const r = d.piezas / d.plan_ahora
  if (r >= 0.95) return { texto: 'En ritmo', tono: 'ok' }
  if (r >= 0.8) return { texto: 'Por debajo', tono: 'aviso' }
  return { texto: 'Muy por debajo', tono: 'mal' }
}

/** La frase de arriba: cómo va el turno y lo que más pesa ahora. */
export function estadoTurno(d: PanelTurno): { tono: Tono; titular: string; detalle: string } {
  const parados = d.puestos.filter((p) => p.estado === 'parado').length
  const mayor = d.paradas.mayor
  const pesa =
    mayor && mayor.abierta
      ? ` Lo que más pesa ahora: ${mayor.puesto} lleva ${fmtDuracion(mayor.minutos)} parado por ${mayor.motivo}.`
      : mayor
        ? ` La parada más larga del turno: ${mayor.puesto}, ${fmtDuracion(mayor.minutos)} por ${mayor.motivo}.`
        : ''

  if (d.planta_parada) {
    const cierre =
      d.plan_turno !== null
        ? `${fmtNum(d.piezas)} de ${fmtNum(d.plan_turno)} piezas`
        : plural(d.piezas, 'pieza', 'piezas')
    return {
      tono: 'gris',
      titular: 'Planta parada hasta el domingo a las 22:00',
      detalle: `Último turno trabajado: el ${d.turno.codigo}, que cerró con ${cierre}.${pesa}`,
    }
  }
  if (d.puestos.length > 0 && d.puestos.every((p) => p.estado === 'sin_orden')) {
    return {
      tono: 'gris',
      titular: 'Sin producción asignada',
      detalle: 'Ningún puesto tiene una orden en curso en este momento.',
    }
  }
  if (d.plan_turno === null) {
    return {
      tono: 'gris',
      titular: 'Sin plan del turno',
      detalle:
        `Llevamos ${plural(d.piezas, 'pieza', 'piezas')}. Para tener plan, configura el ritmo ` +
        `nominal (piezas/hora) de los puestos en Administración.${pesa}`,
    }
  }
  if (d.turno.transcurrido_min < 15) {
    return {
      tono: 'gris',
      titular: 'El turno acaba de empezar',
      detalle: `Plan del turno: ${fmtNum(d.plan_turno)} piezas.${pesa}`,
    }
  }
  const ritmo = ritmoTurno(d)!
  const prevision =
    d.prevision_cierre !== null
      ? `Al ritmo actual cerrarás el turno en ${fmtNum(d.prevision_cierre)} de ${fmtNum(d.plan_turno)} piezas (${fmtNum((d.prevision_cierre / d.plan_turno) * 100)} %).`
      : `Plan del turno: ${fmtNum(d.plan_turno)} piezas.`

  let titular: string
  let tono = ritmo.tono
  if (ritmo.tono === 'ok') {
    titular = parados ? `En ritmo, pero con ${plural(parados, 'puesto parado', 'puestos parados')}` : 'En ritmo'
    if (parados) tono = 'aviso'
  } else if (d.prevision_cierre !== null && d.prevision_cierre >= d.plan_turno * 0.95) {
    // Por detrás a esta hora, pero al ritmo actual se llega: no es una alarma roja
    titular = 'Por detrás a esta hora, pero llegas al plan'
    tono = 'aviso'
  } else if (ritmo.tono === 'aviso') {
    titular = 'Por debajo del plan'
  } else {
    titular = 'Muy por debajo del plan'
  }
  if (parados && ritmo.tono !== 'ok') titular += ` · ${plural(parados, 'puesto parado', 'puestos parados')}`
  return { tono, titular, detalle: prevision + pesa }
}

export const ESTADO_PUESTO: Record<EstadoPuestoTurno, { texto: string; tono: Tono }> = {
  en_marcha: { texto: 'En marcha', tono: 'ok' },
  sin_registrar: { texto: 'Sin registrar', tono: 'aviso' },
  parado: { texto: 'Parado', tono: 'mal' },
  preparado: { texto: 'Preparado', tono: 'gris' },
  sin_orden: { texto: 'Sin orden', tono: 'gris' },
}

export const ESTADO_ORDEN: Record<EstadoOrdenTurno, { texto: string; tono: Tono }> = {
  retraso: { texto: 'Retraso', tono: 'mal' },
  en_riesgo: { texto: 'En riesgo', tono: 'aviso' },
  a_tiempo: { texto: 'A tiempo', tono: 'ok' },
  sin_ritmo: { texto: 'Sin ritmo', tono: 'gris' },
  sin_plazo: { texto: 'Sin fecha', tono: 'gris' },
}

/** Explica en qué orden sale la lista: el servidor pone delante las que van tarde y,
 *  dentro de cada estado, la de menos margen. */
export function explicaOrdenes(ordenes: { estado: EstadoOrdenTurno }[]): string {
  const tarde = ordenes.some((o) => o.estado === 'retraso' || o.estado === 'en_riesgo')
  const primero = tarde ? 'Primero las que van tarde' : 'Ninguna va tarde. Primero la que menos margen tiene'
  return `${primero}: lo que tardará cada una, contando la cola de su puesto, frente a las horas de trabajo que quedan hasta la entrega.`
}

export const FACTOR_OEE = {
  disponibilidad: 'las paradas',
  rendimiento: 'la velocidad',
  calidad: 'la chatarra',
} as const

/** Texto corto del tiempo de un puesto: parado "23 min", en marcha "hace 3 min". */
export function tiempoPuesto(estado: EstadoPuestoTurno, minutos: number | null): string | null {
  if (minutos === null) return null
  if (estado === 'parado') return fmtDuracion(minutos)
  return `últ. registro hace ${fmtDuracion(minutos)}`
}