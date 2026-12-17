import { useEffect, useState } from 'react'
import { api } from '../lib/api'
import type { InformeTurno } from '../lib/api'
import { etiquetaDia, fmtDuracion, fmtNum } from '../panel/formato'
import { COLOR_TURNO, TURNOS, turnosRecientes, type TurnoId, type TurnoReciente } from '../panel/secciones'
import { Pastilla, Seccion } from '../panel/ui'

type Carga = { informe: InformeTurno } | { error: string } | null

const clave = (t: { fecha: string; turno: string }) => `${t.fecha}-${t.turno}`

/** El turno en curso y los dos anteriores, uno al lado del otro: cuánto se hizo en
 *  cada uno y cómo fue. Pulsar uno lo abre en el informe de abajo; para otro día
 *  se usa la fecha del propio informe.
 */
export function TurnosDelDia({
  fecha,
  turno,
  onElegir,
}: {
  fecha: string
  turno: TurnoId
  onElegir: (fecha: string, turno: TurnoId) => void
}) {
  // Los turnos cambian a las 06, 14 y 22: se recalculan cada minuto sin recargar la página
  const [ahora, setAhora] = useState(() => new Date())
  useEffect(() => {
    const id = setInterval(() => setAhora(new Date()), 60_000)
    return () => clearInterval(id)
  }, [])

  const recientes = turnosRecientes(ahora)
  const claves = recientes.map(clave).join('|')
  const [cargas, setCargas] = useState<Record<string, Carga>>({})

  useEffect(() => {
    let vigente = true
    for (const t of claves.split('|')) {
      const [anio, mes, dia, id] = t.split('-')
      api
        .getInformeTurno(`${anio}-${mes}-${dia}`, id)
        .then((informe) => vigente && setCargas((c) => ({ ...c, [t]: { informe } })))
        .catch(
          (e) =>
            vigente &&
            setCargas((c) => ({
              ...c,
              [t]: { error: e instanceof Error ? e.message : 'No se pudo cargar' },
            })),
        )
    }
    return () => {
      vigente = false
    }
  }, [claves])

  return (
    <Seccion
      titulo="Turnos recientes"
      subtitulo="El turno en curso y los dos anteriores. Pulsa uno para ver su informe completo; para otro día, cambia la fecha del informe."
    >
      <div className="grid grid-cols-1 md:grid-cols-3 gap-3">
        {recientes.map((t) => (
          <TarjetaTurno
            key={clave(t)}
            t={t}
            ahora={ahora}
            carga={cargas[clave(t)] ?? null}
            elegido={fecha === t.fecha && turno === t.turno}
            onElegir={() => onElegir(t.fecha, t.turno)}
          />
        ))}
      </div>
    </Seccion>
  )
}

function TarjetaTurno({
  t,
  ahora,
  carga,
  elegido,
  onElegir,
}: {
  t: TurnoReciente
  ahora: Date
  carga: Carga
  elegido: boolean
  onElegir: () => void
}) {
  const def = TURNOS.find((x) => x.id === t.turno)!
  const color = COLOR_TURNO[t.turno]
  const informe = carga && 'informe' in carga ? carga.informe : null
  const tot = informe?.totales
  const sinActividad = informe !== null && informe.puestos.length === 0

  return (
    <button
      type="button"
      aria-pressed={elegido}
      aria-label={`${def.nombre}, ${def.horas}`}
      data-turno={t.turno}
      onClick={onElegir}
      style={{
        borderTop: `5px solid ${color}`,
        borderColor: elegido ? color : undefined,
        backgroundColor: t.actual ? `${color}12` : undefined,
        boxShadow: elegido ? `0 0 0 1px ${color}` : undefined,
      }}
      className="text-left rounded-[12px] border border-p-borde p-4 flex flex-col gap-3 cursor-pointer bg-p-tarjeta hover:border-p-etiqueta"
    >
      <span className="flex items-center gap-3">
        <span
          aria-hidden="true"
          style={{ backgroundColor: color }}
          className="flex-none flex items-center justify-center w-9 h-9 rounded-full text-white text-lg font-extrabold"
        >
          {t.turno}
        </span>
        <span className="flex-1 min-w-0 flex flex-col leading-tight">
          <span className="font-bold text-p-texto">{def.nombre}</span>
          <span className="text-sm text-p-etiqueta">
            {etiquetaDia(t.fecha, ahora)} · {def.horas}
          </span>
        </span>
        {t.actual && <Pastilla tono="ok">En curso</Pastilla>}
      </span>

      {carga === null && <span className="text-sm text-p-texto2">Cargando…</span>}
      {carga && 'error' in carga && (
        <span className="text-sm text-p-mal">No se pudo cargar: {carga.error}</span>
      )}
      {sinActividad && <span className="text-sm text-p-texto2">Sin actividad registrada.</span>}
      {informe && tot && !sinActividad && (
        <>
          <span className="flex items-baseline gap-2">
            <span
              style={{ color }}
              className="text-[34px] leading-none font-extrabold tracking-tight"
            >
              {fmtNum(tot.piezas)}
            </span>
            <span className="text-sm text-p-etiqueta">piezas</span>
          </span>
          <dl className="m-0 grid grid-cols-[1fr_auto] gap-x-3 gap-y-1 text-sm">
            <dt className="text-p-texto2">Material consumido</dt>
            <dd className="m-0 text-right font-semibold">{fmtNum(tot.consumo_kg)} kg</dd>
            <dt className="text-p-texto2">Chatarra</dt>
            <dd className="m-0 text-right font-semibold">{fmtNum(tot.merma_kg, 1)} kg</dd>
            <dt className="text-p-texto2">Paradas</dt>
            <dd
              className={`m-0 text-right font-semibold ${tot.parada_min > 0 ? 'text-p-aviso' : ''}`}
            >
              {tot.parada_min > 0 ? fmtDuracion(tot.parada_min) : 'ninguna'}
            </dd>
            <dt className="text-p-texto2">Autocontroles</dt>
            <dd className="m-0 text-right font-semibold">{tot.autocontroles}</dd>
            {tot.autocontroles_nok > 0 && (
              <>
                <dt className="text-p-mal">No conformes</dt>
                <dd className="m-0 text-right font-semibold text-p-mal">{tot.autocontroles_nok}</dd>
              </>
            )}
          </dl>
        </>
      )}
    </button>
  )
}
