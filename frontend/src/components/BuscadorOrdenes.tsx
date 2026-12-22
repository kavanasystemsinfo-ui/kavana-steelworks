import { useState } from 'react'
import type { OrderItem } from '../lib/api'
import { useBusquedaOrdenes } from '../panel/busqueda'
import { fmtEntrega } from '../panel/formato'
import { ESTADO_DE_ORDEN } from '../panel/seguimiento'
import { Pastilla } from '../panel/ui'

/** Entrada a la trazabilidad: encontrar una orden y abrir su seguimiento. */
export function BuscadorOrdenes({
  ultimas,
  error,
  onVerOrden,
}: {
  ultimas: OrderItem[]
  error: string
  onVerOrden: (id: string) => void
}) {
  const [texto, setTexto] = useState('')
  const busqueda = useBusquedaOrdenes(texto)
  const lista = busqueda.ordenes ?? ultimas.slice(0, 15)

  return (
    <div className="flex flex-col gap-3">
      <input
        type="search"
        aria-label="Buscar una orden"
        placeholder="N.º de orden, cliente, puesto, bobina, lote u operario"
        value={texto}
        onChange={(e) => setTexto(e.target.value)}
        className="min-h-[44px] w-full px-3 rounded-[10px] border border-p-borde bg-p-tarjeta text-sm text-p-texto"
      />
      {(error || busqueda.error) && (
        <p className="m-0 text-sm text-p-mal">{busqueda.error || error}</p>
      )}
      <p className="m-0 text-[13px] text-p-texto2" role="status">
        {busqueda.buscando
          ? 'Buscando…'
          : busqueda.ordenes === null
            ? ultimas.length
              ? 'Últimas órdenes. Busca para llegar a cualquier otra.'
              : 'Sin órdenes disponibles.'
            : busqueda.ordenes.length === 0
              ? 'Ninguna orden encaja con lo que buscas.'
              : busqueda.ordenes.length >= 50
                ? 'Las 50 más recientes que encajan. Escribe algo más para afinar.'
                : `${busqueda.ordenes.length} ${busqueda.ordenes.length === 1 ? 'orden encontrada' : 'órdenes encontradas'}.`}
      </p>
      <ul aria-label="Órdenes" className="m-0 p-0 list-none flex flex-col gap-2">
        {lista.map((o) => {
          const estado = ESTADO_DE_ORDEN[o.estado]
          return (
            <li key={o.id}>
              <button
                type="button"
                onClick={() => onVerOrden(o.id)}
                className="w-full min-h-[48px] text-left px-4 py-2.5 rounded-[10px] border border-p-borde bg-p-tarjeta cursor-pointer flex flex-wrap items-center gap-x-4 gap-y-1 hover:bg-p-linea"
              >
                <span className="mono-data font-bold text-p-texto">{o.numero}</span>
                {estado && <Pastilla tono={estado.tono}>{estado.texto}</Pastilla>}
                <span className="flex-1 min-w-[140px] text-sm text-p-texto2">
                  {o.cliente ?? 'Sin cliente'}
                </span>
                {o.fecha_entrega && (
                  <span className="text-[13px] text-p-texto2">Entrega {fmtEntrega(o.fecha_entrega)}</span>
                )}
              </button>
            </li>
          )
        })}
      </ul>
    </div>
  )
}
