import { useEffect, useState } from 'react'
import { api } from '../lib/api'
import type { ParadaDetalle, PeriodoPlanta } from '../lib/api'
import { fmtDuracion, fmtTramo, plural } from '../panel/formato'
import { Pastilla, Seccion } from '../panel/ui'

/** Cada parada del periodo con lo que importa de un vistazo: cuánto duró (en grande),
 *  de qué hora a qué hora y en qué puesto. La más reciente primero.
 */
export function ListaParadas({ periodo }: { periodo: PeriodoPlanta }) {
  const [datos, setDatos] = useState<{ periodo: PeriodoPlanta; paradas: ParadaDetalle[] } | null>(null)
  const [error, setError] = useState('')
  const [visibles, setVisibles] = useState(15)

  useEffect(() => {
    setDatos(null)
    setError('')
    setVisibles(15)
    api
      .getParadas(periodo)
      .then(setDatos)
      .catch((e) => setError(e instanceof Error ? e.message : 'No se pudieron cargar las paradas'))
  }, [periodo])

  const lista = datos && datos.periodo === periodo ? datos.paradas : null

  return (
    <Seccion
      titulo="Paradas una a una"
      subtitulo={
        lista
          ? lista.length === 0
            ? 'Sin paradas en este periodo.'
            : `${plural(lista.length, 'parada', 'paradas')}, la más reciente primero. Cada una con su hora de inicio, su hora de fin y lo que duró.`
          : undefined
      }
    >
      {error && <p className="m-0 text-sm text-p-mal">No se pudieron cargar las paradas: {error}</p>}
      {!error && lista === null && <p className="m-0 text-sm text-p-texto2">Cargando…</p>}

      {lista && lista.length > 0 && (
        <ul className="m-0 p-0 list-none flex flex-col gap-2.5">
          {lista.slice(0, visibles).map((p, i) => {
            const t = fmtTramo(p.inicio, p.fin)
            return (
              <li
                key={`${p.inicio}-${p.puesto}-${i}`}
                className={`grid grid-cols-[130px_1fr] sm:grid-cols-[130px_1fr_auto] items-center gap-x-5 gap-y-1 rounded-[10px] border p-3 ${
                  p.abierta ? 'bg-p-mal-bg border-p-mal-borde' : 'bg-p-tarjeta border-p-borde'
                }`}
              >
                <span className="flex flex-col leading-tight">
                  <span
                    className={`text-[24px] font-extrabold tracking-tight ${p.abierta ? 'text-p-mal' : 'text-p-texto'}`}
                  >
                    {fmtDuracion(p.minutos)}
                  </span>
                  <span className="text-xs text-p-etiqueta">
                    {p.abierta ? 'lleva parado' : 'de parada'}
                  </span>
                </span>
                <span className="min-w-0 flex flex-col">
                  <span className="font-bold text-p-texto">
                    {p.puesto} <span className="font-normal text-p-texto2">· {p.motivo}</span>
                  </span>
                  {(p.operario || p.descripcion) && (
                    <span className="text-xs text-p-etiqueta">
                      {[p.operario, p.descripcion].filter(Boolean).join(' · ')}
                    </span>
                  )}
                </span>
                <span className="col-span-2 sm:col-span-1 flex sm:flex-col sm:items-end items-center gap-x-3 leading-tight">
                  <span className="text-sm font-bold text-p-texto whitespace-nowrap">{t.rango}</span>
                  <span className="text-xs text-p-etiqueta">{t.dia}</span>
                  {p.abierta && <Pastilla tono="mal">En curso</Pastilla>}
                </span>
              </li>
            )
          })}
        </ul>
      )}
      {lista && lista.length > visibles && (
        <button
          type="button"
          onClick={() => setVisibles((n) => n + 20)}
          className="min-h-[40px] w-full border border-p-borde rounded-[8px] bg-transparent text-sm font-semibold text-p-texto2 hover:text-p-texto cursor-pointer"
        >
          Ver más ({lista.length - visibles} restantes)
        </button>
      )}
    </Seccion>
  )
}
