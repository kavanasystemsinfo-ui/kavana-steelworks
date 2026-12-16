import { useState } from 'react'
import type { PeriodoPlanta } from '../lib/api'
import { TablaPuestos } from './TablaPuestos'
import { fmtDuracion, fmtNum, plural } from '../panel/formato'
import { GraficoLinea } from '../panel/GraficoLinea'
import { CLASES_TONO, type Tono } from '../panel/tokens'
import { NOMBRE, PERIODOS, usePlanta } from '../panel/planta'
import { EstadoBanner, KpiCard, Pastilla, Seccion, Selector } from '../panel/ui'

/** Tono de una eficiencia frente a su objetivo: en objetivo, a menos de 10 puntos, o lejos. */
const tonoObjetivo = (valor: number, objetivo: number): Tono =>
  valor >= objetivo ? 'ok' : valor >= objetivo - 10 ? 'aviso' : 'mal'

const conSigno = (n: number, sufijo: string) => `${n > 0 ? '+' : ''}${fmtNum(n, 1)}${sufijo}`

/** Barra horizontal con la raya del objetivo encima (el color dice si llega). */
function BarraObjetivo({
  pct,
  objetivo,
  tono,
  etiqueta,
}: {
  pct: number
  objetivo?: number
  tono: Tono
  etiqueta: string
}) {
  const ancho = Math.max(0, Math.min(100, pct))
  return (
    <div
      className="relative h-3 rounded-full bg-p-linea"
      role="progressbar"
      aria-valuemin={0}
      aria-valuemax={100}
      aria-valuenow={Math.round(ancho)}
      aria-label={etiqueta}
    >
      <div className={`h-full rounded-full ${CLASES_TONO[tono].solido}`} style={{ width: `${ancho}%` }} />
      {objetivo !== undefined && (
        <div
          className="absolute -top-1 -bottom-1 w-[3px] rounded bg-p-texto"
          style={{ left: `calc(${Math.min(objetivo, 100)}% - 1.5px)` }}
          aria-hidden="true"
        />
      )}
    </div>
  )
}

/** Estadísticas · Eficiencia: cómo evoluciona, dónde se pierde y qué puesto frena. */
export function VistaPlanta({ onPuesto }: { onPuesto?: (codigo: string) => void }) {
  const [periodo, setPeriodo] = useState<PeriodoPlanta>('semana')
  const { datos, error } = usePlanta(periodo)

  const cabecera = (
    <div className="flex flex-wrap items-center justify-between gap-4">
      <h1 className="m-0 text-[26px] font-bold tracking-tight">Eficiencia de la planta</h1>
      <Selector opciones={PERIODOS} valor={periodo} onCambio={setPeriodo} etiqueta="Periodo" />
    </div>
  )

  if (!datos) {
    return (
      <>
        {cabecera}
        <p className="m-0 text-sm text-p-texto2">
          {error ? `No se pudo cargar la planta: ${error}` : 'Cargando…'}
        </p>
      </>
    )
  }

  const d = datos
  const n = NOMBRE[periodo]
  const obj = d.objetivos
  const ef = d.eficiencia
  const ant = d.anterior.eficiencia
  const delta = ef && ant !== null ? ef.oee - ant : null
  const causa = d.paradas.por_causa[0]
  const freno = d.puestos[0]

  // «pero» solo cuando la tendencia y el objetivo van en sentidos contrarios
  // («mejorando, pero por debajo»); si no, «y» («empeorando y por debajo»)
  const conector = (enObjetivo: boolean, dif: number | null) => {
    if (dif === null || Math.abs(dif) <= 0.5) return ', '
    return (dif > 0) !== enObjetivo ? ', pero ' : ' y '
  }

  // Frase de estado: cómo está la eficiencia, hacia dónde va y qué la frena
  let banner: { tono: Tono; titular: string; detalle: string }
  if (!ef) {
    banner = {
      tono: 'gris',
      titular: `Sin producción medida ${n.este}`,
      detalle:
        'La eficiencia necesita horas trabajadas registradas y el ritmo nominal de los puestos.',
    }
  } else {
    const tendencia =
      delta === null ? '' : delta > 0.5 ? ', mejorando' : delta < -0.5 ? ', empeorando' : ', estable'
    const frente =
      ef.oee >= obj.oee
        ? 'en objetivo'
        : `${fmtNum(obj.oee - ef.oee)} ${obj.oee - ef.oee >= 1.5 ? 'puntos' : 'punto'} por debajo del objetivo`
    const partes = []
    if (causa) {
      partes.push(
        `La mayor pérdida son las paradas por ${causa.causa}: ${fmtDuracion(causa.minutos)}, el ${fmtNum(causa.pct)} % del tiempo parado.`,
      )
    }
    if (freno && d.puestos.length > 1) {
      partes.push(`El cuello de botella es ${freno.puesto} (${fmtNum(freno.oee)} %).`)
    }
    banner = {
      tono: tonoObjetivo(ef.oee, obj.oee),
      titular: `Eficiencia ${fmtNum(ef.oee)} %${tendencia}${conector(ef.oee >= obj.oee, delta)}${frente}`,
      detalle: partes.join(' ') || 'Sin paradas registradas en el periodo.',
    }
  }

  const factores = ef
    ? [
        {
          clave: 'disponibilidad',
          titulo: 'Tiempo en marcha',
          sub: 'disponibilidad',
          valor: ef.disponibilidad,
          objetivo: obj.disponibilidad,
          nota:
            d.paradas.minutos > 0
              ? `Se pierden ${fmtDuracion(d.paradas.minutos)} por paradas.`
              : 'Sin paradas registradas.',
        },
        {
          clave: 'rendimiento',
          titulo: 'Velocidad',
          sub: 'rendimiento',
          valor: ef.rendimiento,
          objetivo: obj.rendimiento,
          nota:
            ef.rendimiento < 100
              ? `Las máquinas van un ${fmtNum(100 - ef.rendimiento)} % más lentas que su ritmo nominal.`
              : 'Las máquinas van a su ritmo nominal.',
        },
        {
          clave: 'calidad',
          titulo: 'Piezas buenas',
          sub: 'calidad',
          valor: ef.calidad,
          objetivo: obj.calidad,
          nota: `${fmtNum(100 - ef.calidad, 1)} % de chatarra sobre el material.`,
        },
      ]
    : []
  const peorFactor = factores.length
    ? factores.reduce((a, b) => (b.valor - b.objetivo < a.valor - a.objetivo ? b : a))
    : null

  const tendencia = d.tendencia.map((t) => ({ etiqueta: t.semana, valor: t.oee }))
  const conDatos = tendencia.filter((t) => t.valor !== null)

  return (
    <>
      {cabecera}
      {error && <p className="m-0 text-sm text-p-mal">Sin conexión: se muestran los últimos datos. {error}</p>}
      <EstadoBanner tono={banner.tono} titular={banner.titular} detalle={banner.detalle} />

      <div className="grid grid-cols-1 sm:grid-cols-2 xl:grid-cols-4 gap-4">
        <KpiCard
          label="Eficiencia (OEE)"
          valor={ef ? `${fmtNum(ef.oee)} %` : '--'}
          unidad={`objetivo ${fmtNum(obj.oee)} %`}
          estado={
            delta !== null
              ? { texto: `${conSigno(delta, ' pts')} vs ${n.corto}`, tono: delta >= 0 ? 'ok' : 'mal' }
              : { texto: `Sin datos de ${n.corto}`, tono: 'gris' }
          }
          contexto={ant !== null ? `${n.anterior[0].toUpperCase()}${n.anterior.slice(1)}: ${fmtNum(ant)} %.` : 'Sin periodo anterior para comparar.'}
        />
        <KpiCard
          label="Piezas buenas"
          valor={fmtNum(d.piezas)}
          unidad={d.plan ? `de ${fmtNum(d.plan)}` : undefined}
          estado={
            d.plan
              ? { texto: `${fmtNum((d.piezas / d.plan) * 100)} % del plan`, tono: tonoObjetivo((d.piezas / d.plan) * 100, 95) }
              : { texto: 'Sin plan', tono: 'gris' }
          }
          contexto={
            d.plan
              ? `Plan: lo que harían los puestos a su ritmo nominal sin paradas. ${n.anterior[0].toUpperCase()}${n.anterior.slice(1)}: ${fmtNum(d.anterior.piezas)}.`
              : 'Sin horas registradas en puestos con ritmo nominal.'
          }
        />
        <KpiCard
          label="Entregas a tiempo"
          valor={fmtNum(d.entregas.a_tiempo)}
          unidad={`de ${fmtNum(d.entregas.total)}`}
          estado={
            d.entregas.total
              ? {
                  texto: `${fmtNum((d.entregas.a_tiempo / d.entregas.total) * 100)} %`,
                  tono: d.entregas.a_tiempo === d.entregas.total ? 'ok' : 'aviso',
                }
              : { texto: 'Sin entregas', tono: 'gris' }
          }
          contexto={
            d.entregas.tarde.length
              ? `Tarde: ${d.entregas.tarde.join(', ')}.`
              : d.entregas.total
                ? 'Todas las órdenes terminadas llegaron a su fecha.'
                : `Ninguna orden con fecha terminó ${n.este}.`
          }
        />
        <KpiCard
          label="Tiempo parado"
          valor={fmtDuracion(d.paradas.minutos)}
          estado={{
            texto: `${conSigno(Math.round((d.paradas.minutos - d.anterior.paradas_min) / 6) / 10, ' h')} vs ${n.corto}`,
            tono: d.paradas.minutos <= d.anterior.paradas_min ? 'ok' : 'mal',
          }}
          contexto={
            d.paradas.numero
              ? `${plural(d.paradas.numero, 'parada', 'paradas')}. Media: ${fmtDuracion(d.paradas.media_min)} por parada.`
              : 'Ninguna incidencia ha parado un puesto.'
          }
        />
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-2 gap-6 items-start">
        <Seccion
          titulo={ef ? `¿De dónde sale el ${fmtNum(ef.oee)} %?` : '¿De dónde sale la eficiencia?'}
          subtitulo="Eficiencia = tiempo en marcha × velocidad × piezas buenas. La barra más corta frente a su objetivo es la que más resta."
        >
          {factores.length === 0 ? (
            <p className="m-0 text-sm text-p-texto2">Sin producción medida en el periodo.</p>
          ) : (
            <div className="flex flex-col gap-5">
              {factores.map((f) => (
                <div key={f.clave} className="flex flex-col gap-1.5">
                  <div className="flex items-baseline justify-between gap-3">
                    <p className="m-0 text-sm font-semibold">
                      {f.titulo} <span className="font-normal text-p-etiqueta">{f.sub}</span>
                      {peorFactor?.clave === f.clave && (
                        <span className="ml-2">
                          <Pastilla tono="aviso">Lo que más resta</Pastilla>
                        </span>
                      )}
                    </p>
                    <span className="text-2xl font-extrabold">{fmtNum(f.valor)} %</span>
                  </div>
                  <BarraObjetivo
                    pct={f.valor}
                    objetivo={f.objetivo}
                    tono={tonoObjetivo(f.valor, f.objetivo)}
                    etiqueta={`${f.titulo}: ${fmtNum(f.valor)} %, objetivo ${fmtNum(f.objetivo)} %`}
                  />
                  <p className="m-0 text-[13px] text-p-texto2">{f.nota}</p>
                </div>
              ))}
              <p className="m-0 text-xs text-p-etiqueta">La raya negra marca el objetivo de cada factor.</p>
            </div>
          )}
        </Seccion>

        <Seccion
          titulo={`Tendencia: ${tendencia.length} semanas`}
          subtitulo={
            conDatos.length >= 2
              ? `De ${fmtNum(conDatos[0].valor)} % a ${fmtNum(conDatos[conDatos.length - 1].valor)} % de eficiencia.`
              : 'Eficiencia semanal. Las semanas sin producción medida quedan en blanco.'
          }
        >
          {conDatos.length === 0 ? (
            <p className="m-0 text-sm text-p-texto2">Aún no hay semanas con producción medida.</p>
          ) : (
            <GraficoLinea
              puntos={tendencia}
              formato={(v) => `${fmtNum(v)} %`}
              objetivo={obj.oee}
              etiquetaObjetivo={`Objetivo ${fmtNum(obj.oee)} %`}
              descripcion={`Eficiencia semanal de las últimas ${tendencia.length} semanas`}
            />
          )}
        </Seccion>

        <Seccion
          titulo="¿Qué puesto frena la planta?"
          subtitulo={`Eficiencia de cada puesto ${n.este}. La raya negra es el objetivo (${fmtNum(obj.oee)} %).`}
        >
          {d.puestos.length === 0 ? (
            <p className="m-0 text-sm text-p-texto2">Sin puestos con producción medida y ritmo nominal.</p>
          ) : (
            <div className="flex flex-col gap-2.5">
              {d.puestos.map((p) => {
                const tono = tonoObjetivo(p.oee, obj.oee)
                return (
                  <div key={p.puesto} className="grid grid-cols-[80px_1fr_52px] items-center gap-3 text-sm">
                    <button
                      type="button"
                      onClick={() => onPuesto?.(p.puesto)}
                      aria-label={`Ver la ficha de ${p.puesto}`}
                      className="text-left font-semibold underline decoration-dotted underline-offset-4 cursor-pointer bg-transparent border-0 p-0 min-h-[32px]"
                    >
                      {p.puesto}
                    </button>
                    <BarraObjetivo
                      pct={p.oee}
                      objetivo={obj.oee}
                      tono={tono}
                      etiqueta={`${p.puesto}: ${fmtNum(p.oee)} %`}
                    />
                    <span className={`text-right font-bold ${CLASES_TONO[tono].texto}`}>{fmtNum(p.oee)} %</span>
                  </div>
                )
              })}
            </div>
          )}
        </Seccion>
      </div>

      <Seccion
        titulo="Comparativa de puestos"
        subtitulo="Todos los puestos lado a lado. Pulsa una columna para ordenar y un puesto para ver su ficha."
      >
        {d.detalle_puestos.length === 0 ? (
          <p className="m-0 text-sm text-p-texto2">No hay puestos configurados.</p>
        ) : (
          <TablaPuestos puestos={d.detalle_puestos} objetivoOee={obj.oee} onPuesto={onPuesto} />
        )}
      </Seccion>

    </>
  )
}
