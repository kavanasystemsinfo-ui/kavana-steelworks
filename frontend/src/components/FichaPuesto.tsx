import { useEffect, useState } from 'react'
import { api } from '../lib/api'
import type {
  ControlSesion,
  EventoSesion,
  FichaPuesto as Ficha,
  MedidaControl,
  PeriodoPlanta,
  SesionPuesto,
} from '../lib/api'
import { fechaYHoraPlanta } from '../lib/tiempo'
import { fmtDuracion, fmtNum, horaPlanta } from '../panel/formato'
import type { Tono } from '../panel/tokens'
import { BarraProgreso, EstadoBanner, KpiCard, Pastilla, Seccion, Selector } from '../panel/ui'

const PERIODOS: { valor: PeriodoPlanta; texto: string }[] = [
  { valor: 'hoy', texto: 'Hoy' },
  { valor: 'semana', texto: 'Esta semana' },
  { valor: '8semanas', texto: 'Últimas 8 semanas' },
]

const NOMBRE_PERIODO: Record<PeriodoPlanta, string> = {
  hoy: 'hoy',
  semana: 'esta semana',
  '8semanas': 'en 8 semanas',
}

type EstadoAhora = NonNullable<Ficha['ahora']>['estado']

const ESTADO: Record<EstadoAhora, { texto: string; tono: Tono }> = {
  en_curso: { texto: 'En marcha', tono: 'ok' },
  parado: { texto: 'Parado', tono: 'mal' },
  incidencia: { texto: 'Con incidencia', tono: 'mal' },
  pendiente: { texto: 'Preparado', tono: 'gris' },
  libre: { texto: 'Sin orden', tono: 'gris' },
}

const DIAS = ['dom', 'lun', 'mar', 'mié', 'jue', 'vie', 'sáb']

/** "mié 28 · 10:32": día de planta y hora, para sesiones de varios días. */
function diaYHora(iso: string): string {
  const { fecha } = fechaYHoraPlanta(new Date(iso))
  const d = new Date(`${fecha}T12:00:00Z`)
  return `${DIAS[d.getUTCDay()]} ${d.getUTCDate()} · ${horaPlanta(iso)}`
}

/** Medida tal como la apuntó el operario: número, o bien/mal en los controles visuales. */
function fmtMedida(valor: MedidaControl['valor']): string {
  if (typeof valor === 'number') return valor.toLocaleString('es-ES', { maximumFractionDigits: 3 })
  if (valor === 'OK' || valor === true) return 'Bien'
  if (valor === 'NOK' || valor === false) return 'Mal'
  return String(valor)
}

function fmtTolerancia(mas: number | null, menos: number | null): string {
  if (mas === null && menos === null) return ''
  if (mas === menos) return `±${fmtMedida(mas ?? 0)}`
  return `+${fmtMedida(mas ?? 0)} / −${fmtMedida(menos ?? 0)}`
}

function TablaCotas({ control }: { control: ControlSesion }) {
  return (
    <div className="bg-p-tarjeta border border-p-borde rounded-[10px] px-3 py-2">
      {control.notas && <p className="m-0 mb-1 text-xs text-p-texto2">{control.notas}</p>}
      <table className="w-full text-sm border-collapse" aria-label="Cotas del control">
        <thead>
          <tr className="text-left text-xs uppercase tracking-wide text-p-etiqueta">
            <th className="py-1 pr-3 font-semibold">Cota</th>
            <th className="py-1 pr-3 font-semibold text-right">Medido</th>
            <th className="py-1 pr-3 font-semibold text-right">Nominal</th>
            <th className="py-1 pr-3 font-semibold text-right">Tolerancia</th>
            <th className="py-1 font-semibold">Resultado</th>
          </tr>
        </thead>
        <tbody>
          {control.medidas.map((m) => (
            <tr key={m.cota} className="border-t border-p-linea">
              <td className="py-1 pr-3">{m.cota}</td>
              <td className="py-1 pr-3 text-right font-semibold">{fmtMedida(m.valor)}</td>
              <td className="py-1 pr-3 text-right">
                {m.nominal === null ? '' : fmtMedida(m.nominal)}
              </td>
              <td className="py-1 pr-3 text-right">{fmtTolerancia(m.tol_mas, m.tol_menos)}</td>
              <td className={`py-1 font-bold ${m.conforme ? 'text-p-ok' : 'text-p-mal'}`}>
                {m.conforme ? 'Bien' : 'Mal'}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}

/** Un registro de la sesión. El control de calidad enseña su resultado y, al pulsarlo,
 *  las cotas que rellenó el operario. */
function FilaEvento({ e }: { e: EventoSesion }) {
  const [verCotas, setVerCotas] = useState(false)
  const cantidad =
    e.accion === 'scrap'
      ? `${fmtNum(e.cantidad, 1)} kg`
      : e.accion === 'produce'
        ? `${fmtNum(e.cantidad)} piezas`
        : null
  // Un control o una parada no llevan piezas ni bobina
  const soloTexto = cantidad === null && !e.bobina
  return (
    <>
      <tr className="border-t border-p-linea">
        <td className="py-1.5 pr-3 whitespace-nowrap">{horaPlanta(e.hora)}</td>
        <td className="py-1.5 pr-3" colSpan={soloTexto && !e.control ? 3 : 1}>
          {e.texto}
          {e.nota && <span className="text-p-etiqueta"> · {e.nota}</span>}
        </td>
        {e.control ? (
          <td className="py-1.5 pl-6" colSpan={2}>
            <button
              type="button"
              className="inline-flex items-center gap-2 cursor-pointer"
              aria-expanded={verCotas}
              onClick={() => setVerCotas(!verCotas)}
            >
              <Pastilla tono={e.control.conforme ? 'ok' : 'mal'}>
                {e.control.conforme ? 'Conforme' : 'No conforme'}
              </Pastilla>
              <span className="text-xs text-p-texto2 underline">
                {verCotas ? 'Ocultar cotas' : 'Ver cotas'}
              </span>
            </button>
          </td>
        ) : (
          !soloTexto && (
            <>
              <td className="py-1.5 pr-3 text-right">{cantidad ?? '—'}</td>
              <td className="py-1.5">{e.bobina ?? '—'}</td>
            </>
          )
        )}
      </tr>
      {e.control && verCotas && (
        <tr>
          <td />
          <td colSpan={3} className="pb-2">
            <TablaCotas control={e.control} />
          </td>
        </tr>
      )}
    </>
  )
}

/** Registros de una sesión, uno por fila. También la usa el seguimiento de la orden. */
export function TablaRegistros({ operario, eventos }: { operario: string; eventos: EventoSesion[] }) {
  return (
    <div className="overflow-x-auto border-t border-p-linea bg-p-fondo px-4 py-2">
      <table
        className="w-full text-sm border-collapse"
        aria-label={`Registros de la sesión de ${operario}`}
      >
        <thead>
          <tr className="text-left text-xs uppercase tracking-wide text-p-etiqueta">
            <th className="py-1.5 pr-3 font-semibold">Hora</th>
            <th className="py-1.5 pr-3 font-semibold">Qué</th>
            <th className="py-1.5 pr-3 font-semibold text-right">Cantidad</th>
            <th className="py-1.5 font-semibold">Bobina</th>
          </tr>
        </thead>
        <tbody>
          {eventos.map((e, i) => (
            <FilaEvento key={`${e.hora}-${i}`} e={e} />
          ))}
        </tbody>
      </table>
    </div>
  )
}

function Sesion({
  s,
  abierta,
  onAlternar,
  onVerOrden,
}: {
  s: SesionPuesto
  abierta: boolean
  onAlternar: () => void
  onVerOrden?: (id: string) => void
}) {
  return (
    <li className="border border-p-borde rounded-[10px] overflow-hidden">
      <div className="flex flex-wrap items-stretch bg-p-tarjeta">
        <button
          type="button"
          aria-expanded={abierta}
          onClick={onAlternar}
          className="flex-[1_1_280px] min-w-0 text-left bg-p-tarjeta px-4 py-3 cursor-pointer grid grid-cols-1 sm:grid-cols-[1.4fr_1fr_1fr_1fr] gap-x-4 gap-y-1 items-center hover:bg-p-linea"
        >
          <span className="min-w-0">
            <span className="block font-bold text-p-texto truncate">{s.operario}</span>
            <span className="block text-[13px] text-p-texto2">
              Turno {s.turno} · {diaYHora(s.inicio)} – {horaPlanta(s.fin)} · {fmtDuracion(s.minutos)}
            </span>
          </span>
          <span className="text-sm">
            <span className="block text-p-etiqueta text-xs">Orden</span>
            {s.orden} · línea {s.linea}
          </span>
          <span className="text-sm">
            <span className="block text-p-etiqueta text-xs">Hizo</span>
            <strong>{fmtNum(s.piezas)}</strong> piezas
            {s.chatarra_kg > 0 && (
              <span className="text-p-aviso"> · {fmtNum(s.chatarra_kg, 1)} kg de chatarra</span>
            )}
          </span>
          <span className="text-sm min-w-0 [overflow-wrap:anywhere]">
            <span className="block text-p-etiqueta text-xs">Bobinas</span>
            {s.bobinas.length ? s.bobinas.join(', ') : 'Sin bobina registrada'}
          </span>
        </button>
        {onVerOrden && (
          <button
            type="button"
            aria-label={`Seguir la orden ${s.orden}`}
            onClick={() => onVerOrden(s.orden_id)}
            className="min-h-[44px] px-4 text-[13px] text-p-texto2 underline cursor-pointer hover:text-p-texto hover:bg-p-linea"
          >
            Seguir la orden
          </button>
        )}
      </div>
      {abierta && <TablaRegistros operario={s.operario} eventos={s.eventos} />}
    </li>
  )
}

/** Ficha de un puesto: cómo va, por qué y, sobre todo, qué ha hecho cada
 *  operario en él (sesiones con hora, cantidad y bobina). Sin euros.
 */
export function FichaPuesto({
  codigo,
  onVolver,
  onVerOrden,
}: {
  codigo: string
  onVolver: () => void
  onVerOrden?: (id: string) => void
}) {
  const [periodo, setPeriodo] = useState<PeriodoPlanta>('hoy')
  const [ficha, setFicha] = useState<Ficha | null>(null)
  const [error, setError] = useState('')
  const [abiertas, setAbiertas] = useState<Set<number>>(new Set())

  useEffect(() => {
    let vivo = true
    setError('')
    setAbiertas(new Set())
    api
      .getFichaPuesto(codigo, periodo)
      .then((f) => vivo && setFicha(f))
      .catch((e) => vivo && setError(e instanceof Error ? e.message : 'Error de conexión'))
    return () => {
      vivo = false
    }
  }, [codigo, periodo])

  const cabecera = (
    <>
      <button
        type="button"
        onClick={onVolver}
        className="self-start min-h-[40px] px-3 rounded-[8px] border border-p-borde bg-p-tarjeta text-sm font-semibold cursor-pointer hover:bg-p-linea"
      >
        ← Volver
      </button>
      <div className="flex flex-wrap items-center justify-between gap-4">
        <h1 className="m-0 text-[26px] font-bold tracking-tight">
          Puesto {codigo}
          {ficha && ficha.puesto.name !== codigo && (
            <span className="ml-2 text-lg font-medium text-p-texto2">{ficha.puesto.name}</span>
          )}
        </h1>
        <Selector opciones={PERIODOS} valor={periodo} onCambio={setPeriodo} etiqueta="Periodo" />
      </div>
    </>
  )

  if (!ficha || ficha.periodo !== periodo || ficha.puesto.code !== codigo) {
    return (
      <>
        {cabecera}
        <p className="m-0 text-sm text-p-texto2">
          {error ? `No se pudo cargar la ficha: ${error}` : 'Cargando…'}
        </p>
      </>
    )
  }

  const f = ficha
  const ahora = f.ahora
  const est = ahora ? ESTADO[ahora.estado] : ESTADO.libre
  const ef = f.eficiencia
  const maxParada = Math.max(1, ...f.paradas.por_causa.map((c) => c.minutos))
  const cuando = NOMBRE_PERIODO[periodo]

  const detalle = [
    ahora?.orden
      ? `Orden ${ahora.orden.numero}: ${fmtNum(ahora.orden.piezas)} de ${fmtNum(ahora.orden.objetivo)} piezas${
          ahora.orden.bobina ? `, bobina ${ahora.orden.bobina}` : ''
        }.`
      : 'No tiene ninguna orden asignada ahora.',
    ahora?.ultima_actividad
      ? `Último registro: ${ahora.ultima_actividad.operario ?? 'sin operario'}, ${diaYHora(ahora.ultima_actividad.timestamp)}.`
      : 'Todavía no hay registros.',
    ahora?.incidencias_abiertas.length
      ? `Incidencia abierta: ${ahora.incidencias_abiertas[0].descripcion}.`
      : '',
  ]
    .filter(Boolean)
    .join(' ')

  const pctPlan = f.plan ? f.piezas / f.plan : null

  return (
    <>
      {cabecera}
      {error && (
        <p className="m-0 text-sm text-p-mal">Sin conexión: se muestran los últimos datos. {error}</p>
      )}
      <EstadoBanner tono={est.tono} titular={`${codigo} · ${est.texto}`} detalle={detalle} />

      <div className="grid grid-cols-1 sm:grid-cols-2 xl:grid-cols-4 gap-4">
        <KpiCard
          label="Piezas buenas"
          valor={fmtNum(f.piezas)}
          unidad={f.plan ? `de ${fmtNum(f.plan)}` : undefined}
          estado={
            pctPlan !== null
              ? {
                  texto: `${fmtNum(pctPlan * 100)} % del plan`,
                  tono: pctPlan >= 0.95 ? 'ok' : pctPlan >= 0.85 ? 'aviso' : 'mal',
                }
              : { texto: 'Sin plan', tono: 'gris' }
          }
          contexto={
            f.plan
              ? 'Plan: lo que haría el puesto a su ritmo nominal sin paradas.'
              : 'Sin ritmo nominal o sin horas registradas.'
          }
        />
        <KpiCard
          label="Eficiencia (OEE)"
          valor={ef ? `${fmtNum(ef.oee)} %` : '--'}
          contexto={
            ef
              ? `En marcha ${fmtNum(ef.disponibilidad)} % · velocidad ${fmtNum(ef.rendimiento)} % · piezas buenas ${fmtNum(ef.calidad)} %.`
              : 'Sin producción medida en el periodo.'
          }
        />
        <KpiCard
          label="Tiempo parado"
          valor={fmtDuracion(f.paradas.minutos)}
          contexto={
            f.paradas.numero
              ? `${fmtNum(f.paradas.numero)} ${f.paradas.numero === 1 ? 'parada' : 'paradas'} ${cuando}.`
              : `Sin paradas ${cuando}.`
          }
        />
        <KpiCard
          label="Chatarra"
          valor={fmtNum(f.material.chatarra_kg, 1)}
          unidad="kg"
          contexto={
            f.material.chatarra_pct !== null
              ? `${fmtNum(f.material.chatarra_pct, 1)} % de los ${fmtNum(f.material.kg_consumidos + f.material.chatarra_kg)} kg de material.`
              : 'Sin material registrado.'
          }
        />
      </div>

      <Seccion
        titulo="¿Por qué para este puesto?"
        subtitulo={
          f.paradas.minutos
            ? `${fmtDuracion(f.paradas.minutos)} parados ${cuando}, por causa.`
            : `Sin paradas registradas ${cuando}.`
        }
      >
        {f.paradas.por_causa.length > 0 && (
          <div className="flex flex-col gap-3">
            {f.paradas.por_causa.map((c, i) => (
              <div key={c.causa} className="grid grid-cols-[140px_1fr_auto] items-center gap-3 text-sm">
                <span className="first-letter:uppercase">{c.causa}</span>
                <BarraProgreso
                  pct={(c.minutos / maxParada) * 100}
                  tono={i === 0 ? 'mal' : 'aviso'}
                  alto="h-3"
                  etiqueta={`${c.causa}: ${fmtDuracion(c.minutos)}`}
                />
                <span className="font-bold whitespace-nowrap">
                  {fmtDuracion(c.minutos)}{' '}
                  <span className="font-normal text-p-etiqueta">{fmtNum(c.pct)} %</span>
                </span>
              </div>
            ))}
          </div>
        )}
      </Seccion>

      <Seccion
        titulo="¿Quién ha trabajado en el puesto y qué ha hecho?"
        subtitulo="Una sesión es el trabajo seguido de un operario en una línea. Pulsa una para ver cada registro con su hora y su bobina."
        accion={
          <Pastilla tono="gris">
            {f.sesiones.length} {f.sesiones.length === 1 ? 'sesión' : 'sesiones'}
          </Pastilla>
        }
      >
        {f.sesiones.length === 0 ? (
          <p className="m-0 text-sm text-p-texto2">Nadie ha registrado trabajo en este puesto {cuando}.</p>
        ) : (
          <ul className="m-0 p-0 list-none flex flex-col gap-2.5">
            {f.sesiones.map((s, i) => (
              <Sesion
                key={`${s.inicio}-${i}`}
                s={s}
                abierta={abiertas.has(i)}
                onVerOrden={onVerOrden}
                onAlternar={() =>
                  setAbiertas((prev) => {
                    const sig = new Set(prev)
                    if (sig.has(i)) sig.delete(i)
                    else sig.add(i)
                    return sig
                  })
                }
              />
            ))}
          </ul>
        )}
      </Seccion>
    </>
  )
}
