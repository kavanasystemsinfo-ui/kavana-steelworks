import { useEffect, useState } from 'react'
import { api } from '../lib/api'
import type { InformeTurno } from '../lib/api'
import { fmtDuracion, fmtNum } from '../panel/formato'
import { momentoTurno, TURNOS, type TurnoId } from '../panel/secciones'
import { Pastilla, Seccion } from '../panel/ui'

type Carga = { informe: InformeTurno } | { error: string } | null

/** Los tres turnos de un día en paralelo: cuánto se hizo en cada uno y cómo fue.
 *  Pulsar un turno lo abre en el informe de abajo.
 */
export function TurnosDelDia({
  fecha,
  turno,
  onFecha,
  onTurno,
}: {
  fecha: string
  turno: TurnoId
  onFecha: (fecha: string) => void
  onTurno: (turno: TurnoId) => void
}) {
  const [cargas, setCargas] = useState<Record<TurnoId, Carga>>({ A: null, B: null, C: null })

  useEffect(() => {
    let vigente = true
    setCargas({ A: null, B: null, C: null })
    TURNOS.forEach(({ id }) => {
      api
        .getInformeTurno(fecha, id)
        .then((informe) => vigente && setCargas((c) => ({ ...c, [id]: { informe } })))
        .catch(
          (e) =>
            vigente &&
            setCargas((c) => ({
              ...c,
              [id]: { error: e instanceof Error ? e.message : 'No se pudo cargar' },
            })),
        )
    })
    return () => {
      vigente = false
    }
  }, [fecha])

  return (
    <Seccion
      titulo="Turnos del día"
      subtitulo="Lo que hizo cada turno. Pulsa uno para ver su informe completo."
      accion={
        <label className="flex items-center gap-2 text-sm text-p-texto2">
          Día
          <input
            type="date"
            value={fecha}
            onChange={(e) => e.target.value && onFecha(e.target.value)}
            className="bg-p-tarjeta border border-p-borde rounded-[8px] px-2 py-1 text-p-texto"
          />
        </label>
      }
    >
      <div className="grid grid-cols-1 md:grid-cols-3 gap-3">
        {TURNOS.map((t) => (
          <TarjetaTurno
            key={t.id}
            id={t.id}
            nombre={t.nombre}
            horas={t.horas}
            momento={momentoTurno(fecha, t.id)}
            carga={cargas[t.id]}
            elegido={turno === t.id}
            onElegir={() => onTurno(t.id)}
          />
        ))}
      </div>
    </Seccion>
  )
}

function TarjetaTurno({
  id,
  nombre,
  horas,
  momento,
  carga,
  elegido,
  onElegir,
}: {
  id: TurnoId
  nombre: string
  horas: string
  momento: 'futuro' | 'en_curso' | 'pasado'
  carga: Carga
  elegido: boolean
  onElegir: () => void
}) {
  const informe = carga && 'informe' in carga ? carga.informe : null
  const t = informe?.totales
  const sinActividad = informe !== null && informe.puestos.length === 0

  return (
    <button
      type="button"
      aria-pressed={elegido}
      aria-label={`${nombre}, ${horas}`}
      data-turno={id}
      onClick={onElegir}
      className={`text-left rounded-[12px] border p-4 flex flex-col gap-3 cursor-pointer bg-p-tarjeta ${
        elegido ? 'border-p-texto ring-1 ring-p-texto' : 'border-p-borde hover:border-p-etiqueta'
      }`}
    >
      <span className="flex items-center justify-between gap-2">
        <span className="font-bold text-p-texto">
          {nombre} <span className="font-normal text-p-etiqueta text-sm">· {horas}</span>
        </span>
        {momento === 'en_curso' && <Pastilla tono="ok">En curso</Pastilla>}
        {momento === 'futuro' && <Pastilla tono="gris">Sin empezar</Pastilla>}
      </span>

      {carga === null && <span className="text-sm text-p-texto2">Cargando…</span>}
      {carga && 'error' in carga && (
        <span className="text-sm text-p-mal">No se pudo cargar: {carga.error}</span>
      )}
      {sinActividad && (
        <span className="text-sm text-p-texto2">
          {momento === 'futuro' ? 'Aún no ha empezado.' : 'Sin actividad registrada.'}
        </span>
      )}
      {informe && t && !sinActividad && (
        <>
          <span className="flex items-baseline gap-2">
            <span className="text-[32px] leading-none font-extrabold tracking-tight text-p-texto">
              {fmtNum(t.piezas)}
            </span>
            <span className="text-sm text-p-etiqueta">piezas</span>
          </span>
          <dl className="m-0 grid grid-cols-[1fr_auto] gap-x-3 gap-y-1 text-sm">
            <dt className="text-p-texto2">Material consumido</dt>
            <dd className="m-0 text-right font-semibold">{fmtNum(t.consumo_kg)} kg</dd>
            <dt className="text-p-texto2">Chatarra</dt>
            <dd className="m-0 text-right font-semibold">{fmtNum(t.merma_kg, 1)} kg</dd>
            <dt className="text-p-texto2">Paradas</dt>
            <dd className="m-0 text-right font-semibold">
              {t.parada_min > 0 ? fmtDuracion(t.parada_min) : 'ninguna'}
            </dd>
            <dt className="text-p-texto2">Autocontroles</dt>
            <dd className="m-0 text-right font-semibold">{t.autocontroles}</dd>
            {t.autocontroles_nok > 0 && (
              <>
                <dt className="text-p-mal">No conformes</dt>
                <dd className="m-0 text-right font-semibold text-p-mal">{t.autocontroles_nok}</dd>
              </>
            )}
          </dl>
        </>
      )}
    </button>
  )
}
