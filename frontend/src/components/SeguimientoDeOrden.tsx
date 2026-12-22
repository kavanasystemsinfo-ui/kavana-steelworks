import { useEffect, useMemo, useState } from 'react'
import { api } from '../lib/api'
import type { CategoriaTraza, EventoTraza, FichaTrazabilidad, PasoOrden, SesionPuesto } from '../lib/api'
import { etiquetaDia, fmtDuracion, fmtEntrega, fmtNum, fmtTramo, horaPlanta } from '../panel/formato'
import { TURNOS } from '../panel/secciones'
import {
  diaDe,
  ESTADO_DE_ORDEN,
  filtrarEventos,
  filtrarRecorrido,
  hayFiltros,
  opcionesFiltro,
  SIN_FILTROS,
  type FiltrosOrden,
} from '../panel/seguimiento'
import type { Tono } from '../panel/tokens'
import { BarraProgreso, Pastilla, Seccion } from '../panel/ui'
import { TablaRegistros } from './FichaPuesto'

const ETIQUETAS: Record<CategoriaTraza, string> = {
  produccion: 'Producción',
  calidad: 'Calidad',
  bobina: 'Bobinas',
  parada: 'Paradas',
  incidencia: 'Incidencias',
  estado: 'Estados',
}

const ESTADO_PASO: Record<string, { texto: string; tono: Tono }> = {
  pending: { texto: 'Sin empezar', tono: 'gris' },
  in_progress: { texto: 'En curso', tono: 'ok' },
  stopped: { texto: 'Parado', tono: 'mal' },
  completed: { texto: 'Terminado', tono: 'gris' },
}

const nombreTurno = (t: string) => {
  const turno = TURNOS.find((x) => x.id === t)
  return turno ? `${turno.nombre} · ${turno.horas}` : t
}

/** Los apuntes de piezas cada pocos minutos: están en el recorrido y taparían lo demás. */
const esApunteDePiezas = (e: EventoTraza) => e.categoria === 'produccion' && e.unidad === 'uds'

function Dato({ etiqueta, valor, nota }: { etiqueta: string; valor: string; nota?: string }) {
  return (
    <article
      aria-label={etiqueta}
      className="bg-p-fondo border border-p-borde rounded-[10px] px-3 py-2"
    >
      <p className="m-0 text-[13px] text-p-texto2">{etiqueta}</p>
      <p className="m-0 text-lg font-bold text-p-texto">{valor}</p>
      {nota && <p className="m-0 text-xs text-p-texto2">{nota}</p>}
    </article>
  )
}

function Desplegable({
  etiqueta,
  todos,
  valor,
  opciones,
  onCambio,
}: {
  etiqueta: string
  todos: string
  valor: string
  opciones: { valor: string; texto: string }[]
  onCambio: (v: string) => void
}) {
  return (
    <label className="flex flex-col gap-1 text-[13px] font-semibold text-p-texto2 min-w-0">
      {etiqueta}
      <select
        value={valor}
        onChange={(e) => onCambio(e.target.value)}
        className="min-h-[44px] w-full px-2.5 rounded-[10px] border border-p-borde bg-p-tarjeta text-sm font-normal text-p-texto"
      >
        <option value="">{todos}</option>
        {opciones.map((o) => (
          <option key={o.valor} value={o.valor}>
            {o.texto}
          </option>
        ))}
      </select>
    </label>
  )
}

function SesionOrden({ s }: { s: SesionPuesto }) {
  const [abierta, setAbierta] = useState(false)
  const controles = s.eventos.filter((e) => e.control)
  const malos = controles.filter((e) => !e.control?.conforme).length
  const tramo = fmtTramo(s.inicio, s.fin)
  return (
    <li className="border border-p-borde rounded-[10px] overflow-hidden">
      <button
        type="button"
        aria-expanded={abierta}
        onClick={() => setAbierta(!abierta)}
        className="w-full text-left bg-p-tarjeta px-4 py-3 cursor-pointer grid grid-cols-1 sm:grid-cols-[1.6fr_1fr_1.2fr_1.4fr] gap-x-4 gap-y-1.5 items-center hover:bg-p-linea"
      >
        <span className="min-w-0">
          <span className="block font-bold text-p-texto">{s.operario}</span>
          <span className="block text-[13px] text-p-texto2">
            Turno {s.turno} · {tramo.dia} · {tramo.rango}
            {s.minutos > 0 && ` · ${fmtDuracion(s.minutos)}`}
          </span>
        </span>
        <span className="text-sm">
          <strong>{fmtNum(s.piezas)}</strong> piezas
          {s.chatarra_kg > 0 && (
            <span className="block text-p-aviso">{fmtNum(s.chatarra_kg, 1)} kg de chatarra</span>
          )}
        </span>
        <span className="text-sm min-w-0 [overflow-wrap:anywhere]">
          {s.bobinas.length > 0 && (
            <>
              <span className="block text-p-etiqueta text-xs">
                {s.bobinas.length === 1 ? 'Bobina' : 'Bobinas'}
              </span>
              {s.bobinas.join(', ')}
            </>
          )}
        </span>
        <span className="sm:text-right">
          {controles.length > 0 && (
            <Pastilla tono={malos ? 'mal' : 'ok'}>
              {malos
                ? `${malos} de ${controles.length} controles no conformes`
                : `${controles.length} ${controles.length === 1 ? 'control conforme' : 'controles conformes'}`}
            </Pastilla>
          )}
        </span>
      </button>
      {abierta && <TablaRegistros operario={s.operario} eventos={s.eventos} />}
    </li>
  )
}

function Paso({ paso, onVerPuesto }: { paso: PasoOrden; onVerPuesto: (codigo: string) => void }) {
  const estado = ESTADO_PASO[paso.estado] ?? { texto: paso.estado, tono: 'gris' as Tono }
  const titulo = paso.nombre ?? paso.puesto ?? 'Sin puesto'
  return (
    <li aria-label={`Paso ${paso.linea}: ${titulo}`} className="flex flex-col gap-2.5">
      <div className="flex flex-wrap items-center gap-x-3 gap-y-1.5">
        <h3 className="m-0 text-base font-bold text-p-texto">
          {paso.linea}. {titulo}
        </h3>
        <Pastilla tono={estado.tono}>{estado.texto}</Pastilla>
        <span className="text-sm text-p-texto2">
          <strong className="text-p-texto">{fmtNum(paso.producidas)}</strong> de {fmtNum(paso.total)} piezas
        </span>
        {paso.puesto && (
          <button
            type="button"
            onClick={() => onVerPuesto(paso.puesto as string)}
            className="ml-auto min-h-[40px] text-[13px] text-p-texto2 underline cursor-pointer hover:text-p-texto"
          >
            Ver puesto {paso.puesto}
          </button>
        )}
      </div>
      <BarraProgreso
        pct={paso.total > 0 ? (paso.producidas / paso.total) * 100 : 0}
        tono={paso.estado === 'stopped' ? 'mal' : 'ok'}
        etiqueta={`Avance en ${titulo}`}
      />
      {paso.sesiones.length === 0 ? (
        <p className="m-0 text-sm text-p-texto2">Todavía no ha trabajado nadie en este paso.</p>
      ) : (
        <ul className="m-0 p-0 list-none flex flex-col gap-2">
          {paso.sesiones.map((s) => (
            <SesionOrden key={`${s.inicio}-${s.operario}`} s={s} />
          ))}
        </ul>
      )}
    </li>
  )
}

/** Seguimiento de una orden (T-211): por qué puestos ha pasado, quién ha trabajado en cada
 *  uno, en qué turno y qué hizo, con todo lo ocurrido debajo y filtros comunes a ambos. */
export function SeguimientoDeOrden({
  id,
  onVolver,
  onVerPuesto,
}: {
  id: string
  onVolver: () => void
  onVerPuesto: (codigo: string) => void
}) {
  const [cargada, setCargada] = useState<{ id: string; ficha: FichaTrazabilidad } | null>(null)
  const [error, setError] = useState('')
  const [filtros, setFiltros] = useState<FiltrosOrden>(SIN_FILTROS)
  const [tipo, setTipo] = useState<CategoriaTraza | 'hitos' | 'todo'>('hitos')
  const [visibles, setVisibles] = useState(30)

  useEffect(() => {
    let vivo = true
    setError('')
    setFiltros(SIN_FILTROS)
    setTipo('hitos')
    setVisibles(30)
    api
      .getFichaTrazabilidad(id)
      .then((ficha) => vivo && setCargada({ id, ficha }))
      .catch(() => vivo && setError('No se pudo cargar el seguimiento de la orden.'))
    return () => {
      vivo = false
    }
  }, [id])

  const ficha = cargada?.id === id ? cargada.ficha : null
  const opciones = useMemo(
    () => (ficha ? opcionesFiltro(ficha.linea_tiempo, ficha.recorrido) : null),
    [ficha],
  )

  const volver = (
    <button
      type="button"
      onClick={onVolver}
      className="self-start min-h-[40px] px-3 rounded-[8px] border border-p-borde bg-p-tarjeta text-sm font-semibold cursor-pointer hover:bg-p-linea"
    >
      ← Volver
    </button>
  )

  if (!ficha || !opciones) {
    return (
      <>
        {volver}
        <p className={`m-0 text-sm ${error ? 'text-p-mal' : 'text-p-texto2'}`}>{error || 'Cargando…'}</p>
      </>
    )
  }

  const { resumen } = ficha
  const estado = ESTADO_DE_ORDEN[resumen.estado]
  const pasos = filtrarRecorrido(ficha.recorrido, filtros)
  const eventos = filtrarEventos(ficha.linea_tiempo, filtros)
  const deTipo = (t: typeof tipo) =>
    t === 'todo'
      ? eventos
      : t === 'hitos'
        ? eventos.filter((e) => !esApunteDePiezas(e))
        : eventos.filter((e) => e.categoria === t)
  const lista = deTipo(tipo)
  const tipos: { valor: typeof tipo; texto: string }[] = [
    { valor: 'hitos', texto: 'Lo importante' },
    { valor: 'todo', texto: 'Todo' },
    ...ficha.categorias
      .filter((c) => ficha.linea_tiempo.some((e) => e.categoria === c))
      .map((c) => ({ valor: c, texto: ETIQUETAS[c] })),
  ]
  const cambiar = (parte: Partial<FiltrosOrden>) => {
    setFiltros({ ...filtros, ...parte })
    setVisibles(30)
  }
  const nombrePuesto = (codigo: string) => {
    const nombre = ficha.recorrido.find((p) => p.puesto === codigo)?.nombre
    return nombre ? `${nombre} (${codigo})` : codigo
  }

  return (
    <>
      {volver}
      <div>
        <h1 className="m-0 flex flex-wrap items-center gap-3 text-[26px] font-bold tracking-tight">
          Orden {resumen.numero}
          {estado && <Pastilla tono={estado.tono}>{estado.texto}</Pastilla>}
        </h1>
        <p className="m-0 mt-1 text-sm text-p-texto2">
          {resumen.cliente ?? 'Sin cliente'}
          {resumen.fecha_entrega && ` · Entrega ${fmtEntrega(resumen.fecha_entrega)}`}
        </p>
      </div>

      <section
        aria-label="Resumen de la orden"
        className="grid grid-cols-2 sm:grid-cols-3 xl:grid-cols-6 gap-2"
      >
        <Dato
          etiqueta="Piezas terminadas"
          valor={`${fmtNum(resumen.piezas_producidas)} de ${fmtNum(resumen.piezas_objetivo)}`}
          nota={resumen.lineas.length > 1 ? 'las del último puesto' : undefined}
        />
        <Dato etiqueta="Personas" valor={fmtNum(resumen.personas.length)} />
        <Dato etiqueta="Material usado" valor={`${fmtNum(resumen.kg_consumidos, 1)} kg`} />
        <Dato etiqueta="Merma" valor={`${fmtNum(resumen.merma_kg, 1)} kg`} />
        <Dato
          etiqueta="Tiempo parado"
          valor={fmtDuracion(resumen.paradas_minutos)}
          nota={resumen.paradas_abiertas > 0 ? `${resumen.paradas_abiertas} sin cerrar` : undefined}
        />
        <Dato etiqueta="Incidencias" valor={fmtNum(resumen.incidencias)} />
      </section>

      <section
        aria-label="Filtros"
        className="grid grid-cols-2 xl:grid-cols-[repeat(4,1fr)_auto] gap-3 items-end"
      >
        <Desplegable
          etiqueta="Operario"
          todos="Todos"
          valor={filtros.operario}
          opciones={opciones.operarios.map((o) => ({ valor: o, texto: o }))}
          onCambio={(operario) => cambiar({ operario })}
        />
        <Desplegable
          etiqueta="Turno"
          todos="Todos"
          valor={filtros.turno}
          opciones={opciones.turnos.map((t) => ({ valor: t, texto: nombreTurno(t) }))}
          onCambio={(turno) => cambiar({ turno })}
        />
        <Desplegable
          etiqueta="Puesto"
          todos="Todos"
          valor={filtros.puesto}
          opciones={opciones.puestos.map((p) => ({ valor: p, texto: nombrePuesto(p) }))}
          onCambio={(puesto) => cambiar({ puesto })}
        />
        <Desplegable
          etiqueta="Fecha"
          todos="Todas"
          valor={filtros.dia}
          opciones={opciones.dias.map((d) => ({ valor: d, texto: etiquetaDia(d) }))}
          onCambio={(dia) => cambiar({ dia })}
        />
        <button
          type="button"
          disabled={!hayFiltros(filtros)}
          onClick={() => cambiar(SIN_FILTROS)}
          className="col-span-2 xl:col-span-1 min-h-[44px] px-4 rounded-[10px] border border-p-borde bg-p-tarjeta text-sm font-semibold cursor-pointer hover:bg-p-linea disabled:opacity-50 disabled:cursor-default"
        >
          Quitar filtros
        </button>
      </section>

      <Seccion
        titulo="¿Por dónde ha pasado y quién la ha trabajado?"
        subtitulo="Cada puesto en su orden. Pulsa a una persona para ver sus registros con hora, bobina y cotas."
      >
        {pasos.length === 0 ? (
          <p className="m-0 text-sm text-p-texto2">
            {hayFiltros(filtros)
              ? 'Nadie trabajó en la orden con esos filtros.'
              : 'La orden no tiene puestos asignados.'}
          </p>
        ) : (
          <ol className="m-0 p-0 list-none flex flex-col gap-6">
            {pasos.map((p) => (
              <Paso key={p.linea} paso={p} onVerPuesto={onVerPuesto} />
            ))}
          </ol>
        )}
      </Seccion>

      {resumen.kg_por_bobina.length > 0 && (
        <Seccion titulo="¿De qué bobinas ha salido?">
          <ul className="m-0 p-0 list-none flex flex-col gap-2">
            {resumen.kg_por_bobina.map((b) => (
              <li
                key={b.stock_item_id ?? b.lote ?? 'sin-bobina'}
                className="flex flex-wrap items-center justify-between gap-x-4 gap-y-1 text-sm [overflow-wrap:anywhere]"
              >
                <span>
                  <strong>{b.coil_id ?? 'Sin código'}</strong>
                  {b.lote && <span className="text-p-texto2"> · lote {b.lote}</span>}
                  {b.origen === 'alta_manual' && (
                    <span className="ml-2">
                      <Pastilla tono={b.pendiente_verificacion ? 'aviso' : 'gris'}>
                        {b.pendiente_verificacion ? 'Alta manual · sin verificar' : 'Alta manual · verificada'}
                      </Pastilla>
                    </span>
                  )}
                </span>
                <span className="font-semibold whitespace-nowrap">{fmtNum(b.kg, 1)} kg</span>
              </li>
            ))}
          </ul>
        </Seccion>
      )}

      <Seccion titulo="¿Qué ha pasado y cuándo?" subtitulo="De lo más reciente a lo más antiguo. Los registros no se pueden modificar.">
        <div className="flex flex-wrap gap-2" role="group" aria-label="Tipo de registro">
          {tipos.map((t) => (
            <button
              key={t.valor}
              type="button"
              aria-pressed={tipo === t.valor}
              onClick={() => {
                setTipo(t.valor)
                setVisibles(30)
              }}
              className={`min-h-[40px] px-3.5 rounded-full border text-[13px] cursor-pointer ${
                tipo === t.valor
                  ? 'bg-p-texto text-white border-p-texto font-semibold'
                  : 'border-p-borde text-p-texto2 hover:text-p-texto'
              }`}
            >
              {t.texto} ({deTipo(t.valor).length})
            </button>
          ))}
        </div>
        {lista.length === 0 ? (
          <p className="m-0 text-sm text-p-texto2">No hay registros de este tipo con esos filtros.</p>
        ) : (
          <ol aria-label="Registros de la orden" className="m-0 p-0 list-none">
            {lista.slice(0, visibles).map((e) => (
              <li
                key={e.id}
                className="grid grid-cols-[96px_1fr_auto] gap-x-4 py-2.5 border-t border-p-linea text-sm"
              >
                <span className="text-p-texto2">
                  <strong className="block text-p-texto">{horaPlanta(e.timestamp)}</strong>
                  <span className="text-[13px]">{etiquetaDia(diaDe(e.timestamp))}</span>
                </span>
                <span className="min-w-0 [overflow-wrap:anywhere]">
                  <strong className="block text-p-texto">{e.titulo}</strong>
                  <span className="block text-[13px] text-p-texto2">
                    {[e.quien, `Turno ${e.turno}`, e.puesto].filter(Boolean).join(' · ')}
                  </span>
                  {e.detalle && <span className="block text-[13px] text-p-texto2">{e.detalle}</span>}
                </span>
                <span className="font-semibold whitespace-nowrap">
                  {e.cantidad ? `${fmtNum(e.cantidad, 1)} ${e.unidad === 'uds' ? 'piezas' : (e.unidad ?? '')}` : ''}
                </span>
              </li>
            ))}
          </ol>
        )}
        {lista.length > visibles && (
          <button
            type="button"
            onClick={() => setVisibles((n) => n + 30)}
            className="min-h-[44px] w-full border border-p-borde rounded-[8px] bg-transparent text-sm font-semibold text-p-texto2 hover:text-p-texto cursor-pointer"
          >
            Ver más ({lista.length - visibles} restantes)
          </button>
        )}
      </Seccion>
    </>
  )
}
