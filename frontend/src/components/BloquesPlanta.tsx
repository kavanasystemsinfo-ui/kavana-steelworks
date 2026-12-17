import { useState } from 'react'
import type { PanelPlanta, PanelTurno, PeriodoPlanta } from '../lib/api'
import { fmtDuracion, fmtEntrega, fmtHorasTrabajo, fmtNum, horaPlanta, plural } from '../panel/formato'
import { ListaParadas } from './ListaParadas'
import { NOMBRE, PERIODOS, usePlanta } from '../panel/planta'
import { CLASES_TONO } from '../panel/tokens'
import { ESTADO_ORDEN, explicaOrdenes } from '../panel/turno'
import { Pastilla, Seccion, Selector } from '../panel/ui'

function ParadasPorCausa({ d, este }: { d: PanelPlanta; este: string }) {
  const maxParada = Math.max(1, ...d.paradas.por_causa.map((c) => c.minutos))
  return (
    <Seccion
      titulo="¿Por qué paramos?"
      subtitulo={
        d.paradas.minutos
          ? `${fmtDuracion(d.paradas.minutos)} parados ${este}, por causa.`
          : `Sin paradas registradas ${este}.`
      }
    >
      {d.paradas.por_causa.length > 0 && (
        <div className="flex flex-col gap-3">
          {d.paradas.por_causa.map((c, i) => (
            <div key={c.causa} className="grid grid-cols-[140px_1fr_auto] items-center gap-3 text-sm">
              <span className="first-letter:uppercase">{c.causa}</span>
              <div className="h-3 rounded bg-p-linea">
                <div
                  className={`h-full rounded ${i === 0 ? 'bg-p-mal' : 'bg-p-aviso'}`}
                  style={{ width: `${(c.minutos / maxParada) * 100}%` }}
                />
              </div>
              <span className="font-bold whitespace-nowrap">
                {fmtDuracion(c.minutos)}{' '}
                <span className="font-normal text-p-etiqueta">{fmtNum(c.pct)} %</span>
              </span>
            </div>
          ))}
        </div>
      )}
    </Seccion>
  )
}

function EntregasEnPeligro({ d }: { d: PanelPlanta }) {
  const enPeligro = d.ordenes.filter((o) => o.estado !== 'a_tiempo').length
  return (
    <Seccion
      titulo="¿Qué entregas están en peligro?"
      subtitulo={explicaOrdenes(d.ordenes)}
      accion={
        <span className="text-[13px] text-p-etiqueta">
          {enPeligro
            ? `${plural(enPeligro, 'orden en peligro', 'órdenes en peligro')} de ${fmtNum(d.ordenes.length)}`
            : 'Todas a tiempo'}
        </span>
      }
    >
      {d.ordenes.length === 0 ? (
        <p className="m-0 text-sm text-p-texto2">No hay órdenes activas con fecha de entrega y ritmo.</p>
      ) : (
        <div className="overflow-x-auto">
          <table className="w-full text-sm border-collapse">
            <thead>
              <tr className="text-left text-xs uppercase tracking-wide text-p-etiqueta">
                <th className="py-2 pr-3 font-semibold">Orden</th>
                <th className="py-2 pr-3 font-semibold">Producto</th>
                <th className="py-2 pr-3 font-semibold">Entrega</th>
                <th className="py-2 pr-3 font-semibold min-w-[220px]">Tardará / quedan</th>
                <th className="py-2 font-semibold">Estado</th>
              </tr>
            </thead>
            <tbody>
              {d.ordenes.map((o) => {
                const e = ESTADO_ORDEN[o.estado]
                const faltan = o.horas_faltan ?? 0
                const quedan = Math.max(o.horas_quedan ?? 0, 0)
                return (
                  <tr key={o.numero} className="border-t border-p-linea">
                    <td className="py-2.5 pr-3 font-bold">{o.numero}</td>
                    <td className="py-2.5 pr-3 text-p-texto2">{o.producto ?? '—'}</td>
                    <td className="py-2.5 pr-3 text-p-texto2 whitespace-nowrap">
                      {o.entrega ? fmtEntrega(o.entrega) : 'Sin fecha'}
                    </td>
                    <td className="py-2.5 pr-3">
                      <div className="flex items-center gap-3">
                        <div className="flex-1 h-2 rounded-full bg-p-linea">
                          <div
                            className={`h-full rounded-full ${CLASES_TONO[e.tono].solido}`}
                            style={{ width: `${quedan > 0 ? Math.min((faltan / quedan) * 100, 100) : 100}%` }}
                          />
                        </div>
                        <span className="text-xs text-p-etiqueta whitespace-nowrap">
                          {fmtHorasTrabajo(faltan)} / {fmtHorasTrabajo(quedan)}
                        </span>
                      </div>
                    </td>
                    <td className="py-2.5">
                      <Pastilla tono={e.tono}>{e.texto}</Pastilla>
                    </td>
                  </tr>
                )
              })}
            </tbody>
          </table>
        </div>
      )}
    </Seccion>
  )
}

/** Sección Órdenes: qué órdenes no llegan a su entrega (son las activas, sin periodo). */
export function EntregasDeLaPlanta() {
  const { datos, error } = usePlanta('semana')
  if (!datos) {
    return (
      <p className="m-0 text-sm text-p-texto2">
        {error ? `No se pudieron cargar las entregas: ${error}` : 'Cargando las entregas…'}
      </p>
    )
  }
  return <EntregasEnPeligro d={datos} />
}

/** Sección Paradas: lo que está parado ahora y el reparto por causa. */
export function VistaParadas({
  turno,
  onFicha,
}: {
  turno: PanelTurno | null
  onFicha: (codigo: string) => void
}) {
  const [periodo, setPeriodo] = useState<PeriodoPlanta>('semana')
  const { datos, error } = usePlanta(periodo)
  const abiertas = turno ? turno.puestos.filter((p) => p.estado === 'parado') : null

  return (
    <>
      {abiertas && (
        <Seccion titulo="Paradas abiertas ahora">
          {abiertas.length === 0 ? (
            <p className="m-0 text-sm text-p-texto2">No hay ningún puesto parado ahora.</p>
          ) : (
            <ul className="m-0 p-0 list-none flex flex-col gap-2.5">
              {abiertas.map((p) => (
                <li
                  key={p.code}
                  className={`flex flex-wrap items-center gap-x-4 gap-y-1 rounded-[10px] border p-3 text-sm ${CLASES_TONO.mal.fondo} ${CLASES_TONO.mal.borde}`}
                >
                  <span className="font-bold">{p.code}</span>
                  <span className="flex-1 min-w-0">{p.motivo ?? p.name}</span>
                  {p.minutos !== null && (
                    <span className="flex flex-col items-end leading-tight">
                      <span className="text-[22px] font-extrabold text-p-mal">
                        {fmtDuracion(p.minutos)}
                      </span>
                      <span className="text-xs text-p-etiqueta">
                        desde las {horaPlanta(new Date(Date.now() - p.minutos * 60_000))}
                      </span>
                    </span>
                  )}
                  <button
                    type="button"
                    onClick={() => onFicha(p.code)}
                    aria-label={`Ver la ficha de ${p.code}`}
                    className="min-h-[32px] px-0 bg-transparent border-0 text-[13px] font-semibold text-p-plan underline underline-offset-4 cursor-pointer"
                  >
                    Ver ficha
                  </button>
                </li>
              ))}
            </ul>
          )}
        </Seccion>
      )}
      <div className="flex flex-wrap items-center justify-between gap-4">
        <h2 className="m-0 text-lg font-bold text-p-texto">Historial por causa</h2>
        <Selector opciones={PERIODOS} valor={periodo} onCambio={setPeriodo} etiqueta="Periodo" />
      </div>
      {datos ? (
        <ParadasPorCausa d={datos} este={NOMBRE[periodo].este} />
      ) : (
        <p className="m-0 text-sm text-p-texto2">
          {error ? `No se pudieron cargar las paradas: ${error}` : 'Cargando…'}
        </p>
      )}
      <ListaParadas periodo={periodo} />
    </>
  )
}
