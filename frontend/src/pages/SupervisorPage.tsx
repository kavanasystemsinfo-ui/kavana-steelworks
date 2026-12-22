import { useCallback, useEffect, useState } from 'react'
import { useSearchParams } from 'react-router-dom'
import { api } from '../lib/api'
import { EntregasDeLaPlanta, VistaParadas } from '../components/BloquesPlanta'
import { FichaPuesto } from '../components/FichaPuesto'
import { BuscadorOrdenes } from '../components/BuscadorOrdenes'
import { SeguimientoDeOrden } from '../components/SeguimientoDeOrden'
import { InformeTurno } from '../components/InformeTurno'
import { TurnosDelDia } from '../components/TurnosDelDia'
import { ModoTv } from '../components/ModoTv'
import { VistaCostes } from '../components/VistaCostes'
import { VistaMaterial } from '../components/VistaMaterial'
import { VistaPlanta } from '../components/VistaPlanta'
import { VistaTurno, type DestinoTurno } from '../components/VistaTurno'
import { PanelLayout } from '../panel/PanelLayout'
import { BarraProgreso, KpiCard, Pastilla, Selector } from '../panel/ui'
import {
  contarIncidencias,
  contarOrdenes,
  filtrarOrdenes,
  type FiltroOrdenes,
  type SeguimientoOrden,
  esPendiente,
  filtrarControles,
  filtrarIncidencias,
  COLOR_TURNO,
  resumenCalidad,
  type FiltroControles,
  type FiltroIncidencias,
  type TurnoId,
} from '../panel/secciones'
import { turnoActual } from '../lib/tiempo'
import { fmtDuracion, fmtEntrega, fmtNum, fmtTramo, horaPlanta } from '../panel/formato'
import type { Tono } from '../panel/tokens'
import { ESTADO_ORDEN, useTurno } from '../panel/turno'
import { useBusquedaOrdenes } from '../panel/busqueda'
import { useMostrarCostes } from '../panel/opciones'
import { vistaDeUrl, type Vista } from '../panel/vistas'
import type {
  MaterialOut,
  OrderDetailOut,
  OrderItem,
  OrderLineIn,
  ProductOut,
  QualityModel,
  WorkstationModel,
  QualityRecordOut,
  WorkstationOut,
} from '../lib/api'

interface IncidenciaItem {
  id: string
  linea_id: string | null
  puesto: string
  descripcion: string
  tipo: string
  estado: string
  foto_data_url: string | null
  resolucion_tipo: string | null
  resolucion_descripcion: string | null
  tiempo_parada_min: number | null
  coste: number | null
  created_at: string
  operario: { id: string; name: string } | null
  responsable: { id: string; name: string } | null
}

const SUB_CALIDAD = [
  { valor: 'controles', texto: 'Controles' },
  { valor: 'trazabilidad', texto: 'Trazabilidad' },
]

const SUB_ESTADISTICAS = [
  { valor: 'eficiencia', texto: 'Eficiencia' },
  { valor: 'material', texto: 'Material' },
  { valor: 'costes', texto: 'Costes' },
]

function Cabecera({ titulo, texto }: { titulo: string; texto: string }) {
  return (
    <div>
      <h1 className="m-0 text-[26px] font-bold tracking-tight">{titulo}</h1>
      <p className="m-0 mt-1 text-sm text-p-texto2">{texto}</p>
    </div>
  )
}

/** Panel de Supervisor: "planta en un vistazo" (filosofía Jorge).
 *  OEE y KPIs reales del backend (spec 03), polling cada 10 s.
 *  Trazabilidad ISO 9001 (spec 04): buscador de órdenes y seguimiento de cada una,
 *  carga bajo demanda (no polling).
 */
export function SupervisorPage() {
  const [modoTv, setModoTv] = useState(false)
  const salirTv = useCallback(() => setModoTv(false), [])
  const turno = useTurno()

  const [orders, setOrders] = useState<OrderItem[]>([])
  const [traceError, setTraceError] = useState('')

  // Incidencias de planta (spec 04 §3.3): listado y resolución
  const [incidencias, setIncidencias] = useState<IncidenciaItem[]>([])
  const [incError, setIncError] = useState('')
  const [incMsg, setIncMsg] = useState('')
  const [resolviendoId, setResolviendoId] = useState<string | null>(null)
  const [filtroInc, setFiltroInc] = useState<FiltroIncidencias>('pendientes')
  const [incVisibles, setIncVisibles] = useState(10)
  // Fecha y turno del informe: los comparte con "Turnos del día" de la sección Producción
  const [informeFecha, setInformeFecha] = useState(() => turnoActual().fecha)
  const [informeTurno, setInformeTurno] = useState<TurnoId>(() => turnoActual().turno)
  const [resForm, setResForm] = useState({
    estado: 'resuelta',
    resolucion_tipo: '',
    resolucion_descripcion: '',
    tiempo_parada_min: '',
    coste: '',
  })

  const cuentaInc = contarIncidencias(incidencias)
  const incFiltradas = filtrarIncidencias(incidencias, filtroInc)

  const cargarIncidencias = () => {
    api.listIncidencias?.().then((data) => {
      if (data && Array.isArray(data.incidencias)) setIncidencias(data.incidencias)
    }).catch(() => setIncError('No se pudieron cargar las incidencias'))
  }

  useEffect(() => {
    cargarIncidencias()
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [])

  const handleResolver = async (id: string) => {
    setIncMsg('')
    setIncError('')
    try {
      await api.updateIncidencia(id, {
        estado: resForm.estado,
        resolucion_tipo: resForm.resolucion_tipo || null,
        resolucion_descripcion: resForm.resolucion_descripcion || null,
        tiempo_parada_min:
          resForm.tiempo_parada_min === ''
            ? null
            : Number(resForm.tiempo_parada_min),
        coste: resForm.coste === '' ? null : Number(resForm.coste),
      })
      setIncMsg('Incidencia actualizada')
      setResolviendoId(null)
      setResForm({
        estado: 'resuelta',
        resolucion_tipo: '',
        resolucion_descripcion: '',
        tiempo_parada_min: '',
        coste: '',
      })
      cargarIncidencias()
    } catch (e) {
      setIncError(e instanceof Error ? e.message : 'Error de conexión')
    }
  }

  // Sección, sub-pestaña y ficha abierta van en la URL: se pueden enlazar y sobreviven a recargar
  const [params, setParams] = useSearchParams()
  const mostrarCostes = useMostrarCostes()
  const vista: Vista = vistaDeUrl(params.get('vista'))
  const sub = params.get('sub')
  const puesto = params.get('puesto')
  const subCalidad = sub === 'trazabilidad' ? 'trazabilidad' : 'controles'
  // Sin costes en euros activados, el enlace a Costes cae en Material (kilos y merma)
  const subEstadisticas =
    sub === 'costes' && mostrarCostes
      ? 'costes'
      : sub === 'costes' || sub === 'material'
        ? 'material'
        : 'eficiencia'
  const irAVista = (v: Vista) => setParams({ vista: v })
  const irASub = (s: string) => setParams({ vista, sub: s })
  // La ficha de un puesto se abre encima de la sección en la que estás, y Volver te deja en ella
  const aqui: Record<string, string> = sub ? { vista, sub } : { vista }
  const verPuesto = (codigo: string) => setParams({ ...aqui, puesto: codigo })
  // El seguimiento de una orden se abre encima de todo; Volver deja donde se estaba (la
  // sección o la ficha del puesto desde la que se abrió)
  const orden = params.get('orden')
  const verOrden = (id: string) =>
    setParams(puesto ? { ...aqui, puesto, orden: id } : { ...aqui, orden: id })

  // Los avisos de En vivo llevan a donde se resuelven
  const irDesdeTurno = (destino: DestinoTurno) => {
    if (destino === 'puestos') {
      document.getElementById('puestos-turno')?.scrollIntoView({ behavior: 'smooth', block: 'start' })
      return
    }
    setParams({ vista: destino === 'incidencias' ? 'paradas' : 'ordenes' })
    setTimeout(() => {
      document.getElementById(destino)?.scrollIntoView({ behavior: 'smooth', block: 'start' })
    }, 50)
  }

  const cargarOrders = () => {
    api.listOrders()
      .then((data) => {
        setOrders(Array.isArray(data) ? data : [])
      })
      .catch(() => setTraceError('No se pudieron cargar las órdenes'))
  }

  useEffect(() => {
    cargarOrders()
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [])

  return (
    <>
      {modoTv && <ModoTv datos={turno.datos} onSalir={salirTv} />}
      <PanelLayout vista={vista} onVista={irAVista} onModoTv={() => setModoTv(true)}>
        {orden ? (
          <SeguimientoDeOrden
            id={orden}
            onVolver={() => setParams(puesto ? { ...aqui, puesto } : aqui)}
            onVerPuesto={verPuesto}
          />
        ) : puesto ? (
          <FichaPuesto codigo={puesto} onVolver={() => setParams(aqui)} onVerOrden={verOrden} />
        ) : (
          <>
            {vista === 'vivo' && (
              <VistaTurno
                datos={turno.datos}
                error={turno.error}
                onIr={irDesdeTurno}
                onFicha={verPuesto}
                onNuevaOrden={() => setParams({ vista: 'ordenes', nueva: '1' })}
              />
            )}

            {vista === 'produccion' && (
              <div className="flex flex-col gap-6">
                <Cabecera titulo="Producción" texto="Lo que se ha hecho en cada turno." />

                <TurnosDelDia
                  fecha={informeFecha}
                  turno={informeTurno}
                  onElegir={(f, t) => {
                    setInformeFecha(f)
                    setInformeTurno(t)
                  }}
                />

                {/* Informe de turno exportable (adopción de Reports del legacy) */}
                <div
                  id="informe"
                  style={{ borderLeft: `6px solid ${COLOR_TURNO[informeTurno]}` }}
                  className="bg-p-tarjeta border border-p-borde rounded-[14px] p-5 sm:px-6 space-y-4"
                >
                  <h2 className="m-0 text-lg font-bold text-p-texto flex items-center gap-3">
                    Informe de turno
                    <span
                      style={{ backgroundColor: COLOR_TURNO[informeTurno] }}
                      className="inline-flex items-center justify-center w-7 h-7 rounded-full text-white text-sm font-extrabold"
                    >
                      {informeTurno}
                    </span>
                  </h2>
                  <InformeTurno
                    fecha={informeFecha}
                    turno={informeTurno}
                    onFecha={setInformeFecha}
                    onTurno={(t) => setInformeTurno(t as TurnoId)}
                  />
                </div>
              </div>
            )}

            {vista === 'calidad' && (
              <div className="flex flex-col gap-6">
                <Cabecera titulo="Calidad" texto="Autocontroles de los operarios y trazabilidad de cada orden." />

                <Selector
                  opciones={SUB_CALIDAD}
                  valor={subCalidad}
                  onCambio={irASub}
                  etiqueta="Calidad"
                />
                {subCalidad === 'controles' ? (
                  <div data-tour-step="sv-calidad">
                    <QualityBoard />
                  </div>
                ) : (
                  <div data-tour-step="sv-trazabilidad" className="bg-p-tarjeta border border-p-borde rounded-[14px] p-5 sm:px-6 space-y-4">
                    <div className="flex flex-col gap-1">
                      <h2 className="m-0 text-lg font-bold text-p-texto">
                        Trazabilidad ISO 9001
                      </h2>
                      <p className="m-0 text-sm text-p-texto2">
                        Abre una orden para ver quién hizo qué, dónde y cuándo.
                      </p>
                    </div>

                    <BuscadorOrdenes ultimas={orders} error={traceError} onVerOrden={verOrden} />
                  </div>
                )}
              </div>
            )}

            {vista === 'paradas' && (
              <div className="flex flex-col gap-6">
                <Cabecera titulo="Paradas" texto="Qué está parado, cuánto se ha parado y por qué." />

                <VistaParadas turno={turno.datos} onFicha={verPuesto} />

                {/* Incidencias de planta (spec 04 §3.3) */}
                <div id="incidencias" className="bg-p-tarjeta border border-p-borde rounded-[14px] p-5 sm:px-6 space-y-4">
                  <div className="flex items-center justify-between">
                    <h2 className="m-0 text-lg font-bold text-p-texto">
                      Incidencias de planta
                    </h2>
                    <span className="text-[10px] text-kavana-text-dim">
                      {cuentaInc.pendientes} pendientes · {cuentaInc.total} reportadas
                    </span>
                  </div>

                  <Selector
                    opciones={[
                      { valor: 'pendientes', texto: `Pendientes (${cuentaInc.pendientes})` },
                      { valor: 'resueltas', texto: `Resueltas (${cuentaInc.resueltas})` },
                      { valor: 'todas', texto: `Todas (${cuentaInc.total})` },
                    ]}
                    valor={filtroInc}
                    onCambio={(f) => {
                      setFiltroInc(f)
                      setIncVisibles(10)
                    }}
                    etiqueta="Incidencias"
                  />

                  {incMsg && (
                    <p className="text-kavana-ok text-sm border border-kavana-ok/40 rounded-sm p-2">
                      {incMsg}
                    </p>
                  )}
                  {incError && <p className="text-kavana-danger text-sm">{incError}</p>}

                  {incidencias.length === 0 && !incError && (
                    <p className="text-kavana-text-dim text-sm">
                      Sin incidencias reportadas.
                    </p>
                  )}
                  {incidencias.length > 0 && incFiltradas.length === 0 && (
                    <p className="text-kavana-text-dim text-sm">
                      {filtroInc === 'pendientes'
                        ? `No hay incidencias pendientes. Las ${cuentaInc.resueltas} resueltas están en «Resueltas».`
                        : 'No hay incidencias en esta lista.'}
                    </p>
                  )}

                  {incFiltradas.length > 0 && (
                    <ul className="space-y-3">
                      {incFiltradas.slice(0, incVisibles).map((inc) => (
                        <li key={inc.id} className="border-t border-kavana-border pt-2 text-sm">
                          <div className="flex items-start justify-between gap-3">
                            <div className="min-w-0">
                              <p className="font-semibold">{inc.descripcion}</p>
                              <p className="text-kavana-text-dim text-xs">
                                {inc.puesto || inc.linea_id || '—'} · {inc.tipo} ·{' '}
                                {inc.operario?.name ?? '—'} ·{' '}
                                {new Date(inc.created_at).toLocaleString('es-ES')}
                              </p>
                              {inc.foto_data_url && (
                                <img
                                  src={inc.foto_data_url}
                                  alt={`Evidencia de ${inc.descripcion}`}
                                  className="mt-2 max-h-32 rounded-sm border border-kavana-border object-cover"
                                />
                              )}
                              {inc.resolucion_descripcion && (
                                <p className="text-kavana-text-dim text-xs">
                                  Resolución: {inc.resolucion_descripcion}
                                </p>
                              )}
                              <TiempoIncidencia inc={inc} mostrarCostes={mostrarCostes} />
                            </div>
                            <div className="flex flex-col items-end gap-1">
                              <Pastilla tono={ESTADO_INCIDENCIA[inc.estado]?.tono ?? 'gris'}>
                                {ESTADO_INCIDENCIA[inc.estado]?.texto ?? inc.estado}
                              </Pastilla>
                              {esPendiente(inc.estado) && (
                                <button
                                  type="button"
                                  onClick={() => setResolviendoId(inc.id)}
                                  className="text-kavana-orange text-xs uppercase tracking-widest hover:underline"
                                >
                                  Resolver
                                </button>
                              )}
                            </div>
                          </div>

                          {resolviendoId === inc.id && (
                            <div className="mt-2 grid grid-cols-2 gap-2">
                              <label className="block">
                                <span className="label-industrial text-[10px] text-kavana-text-dim">
                                  Estado final
                                </span>
                                <select
                                  value={resForm.estado}
                                  onChange={(e) =>
                                    setResForm({ ...resForm, estado: e.target.value })
                                  }
                                  className="w-full bg-kavana-dark border border-kavana-border rounded-sm px-2 py-1 text-sm"
                                >
                                  <option value="resuelta">Resuelta</option>
                                  <option value="cerrada">Cerrada</option>
                                </select>
                              </label>
                              <label className="block">
                                <span className="label-industrial text-[10px] text-kavana-text-dim">
                                  Tipo de resolución
                                </span>
                                <select
                                  value={resForm.resolucion_tipo}
                                  onChange={(e) =>
                                    setResForm({ ...resForm, resolucion_tipo: e.target.value })
                                  }
                                  className="w-full bg-kavana-dark border border-kavana-border rounded-sm px-2 py-1 text-sm"
                                >
                                  <option value="">—</option>
                                  <option value="reparacion">Reparación</option>
                                  <option value="cambio_pieza">Cambio de pieza</option>
                                  <option value="ajuste">Ajuste</option>
                                </select>
                              </label>
                              <input
                                type="number"
                                step="0.5"
                                min="0"
                                placeholder="Minutos de parada"
                                value={resForm.tiempo_parada_min}
                                onChange={(e) =>
                                  setResForm({ ...resForm, tiempo_parada_min: e.target.value })
                                }
                                className="w-full bg-kavana-dark border border-kavana-border rounded-sm px-2 py-1 text-sm"
                              />
                              {mostrarCostes && (
                                <input
                                  type="number"
                                  step="0.01"
                                  min="0"
                                  placeholder="Coste (€)"
                                  value={resForm.coste}
                                  onChange={(e) =>
                                    setResForm({ ...resForm, coste: e.target.value })
                                  }
                                  className="w-full bg-kavana-dark border border-kavana-border rounded-sm px-2 py-1 text-sm"
                                />
                              )}
                              <button
                                type="button"
                                onClick={() => handleResolver(inc.id)}
                                className="col-span-2 min-h-[44px] border border-kavana-orange text-kavana-orange font-bold uppercase tracking-widest rounded-sm hover:bg-kavana-orange hover:text-white transition-colors"
                              >
                                Confirmar resolución
                              </button>
                            </div>
                          )}
                        </li>
                      ))}
                    </ul>
                  )}
                  {incFiltradas.length > incVisibles && (
                    <button
                      type="button"
                      onClick={() => setIncVisibles((n) => n + 20)}
                      className="min-h-[40px] w-full border border-p-borde rounded-[8px] bg-transparent text-sm font-semibold text-p-texto2 hover:text-p-texto cursor-pointer"
                    >
                      Ver más ({incFiltradas.length - incVisibles} restantes)
                    </button>
                  )}
                </div>
              </div>
            )}

            {vista === 'ordenes' && (
              <div className="flex flex-col gap-6">
                <Cabecera titulo="Órdenes" texto="Entregas en peligro, y crear y lanzar órdenes." />

                <EntregasDeLaPlanta />
                <div id="ordenes">
                  <OrdersManager
                    onCambio={cargarOrders}
                    onVerOrden={verOrden}
                    seguimiento={turno.datos?.ordenes ?? []}
                  />
                </div>
              </div>
            )}

            {vista === 'estadisticas' && (
              <>
                <Selector
                  opciones={mostrarCostes ? SUB_ESTADISTICAS : SUB_ESTADISTICAS.slice(0, 2)}
                  valor={subEstadisticas}
                  onCambio={irASub}
                  etiqueta="Estadísticas"
                />
                {subEstadisticas === 'eficiencia' && <VistaPlanta onPuesto={verPuesto} />}
                {subEstadisticas === 'material' && <VistaMaterial />}
                {subEstadisticas === 'costes' && <VistaCostes />}
              </>
            )}
          </>
        )}
      </PanelLayout>
    </>
  )
}

/** Cuánto estuvo parado el puesto por una incidencia, en grande, con su hora de inicio y de fin.
 *  Empieza al reportarse y dura lo que declaró quien la cerró; abierta, cuenta hasta ahora.
 */
function TiempoIncidencia({
  inc,
  mostrarCostes,
}: {
  inc: IncidenciaItem
  mostrarCostes: boolean
}) {
  const abierta = esPendiente(inc.estado)
  if (!abierta && inc.tiempo_parada_min == null) return null
  const minutos = abierta
    ? Math.max(0, (Date.now() - new Date(inc.created_at).getTime()) / 60000)
    : (inc.tiempo_parada_min as number)
  const fin = abierta ? null : new Date(new Date(inc.created_at).getTime() + minutos * 60000).toISOString()
  const t = fmtTramo(inc.created_at, fin)
  return (
    <p className="m-0 mt-2 flex flex-wrap items-baseline gap-x-3 gap-y-0.5">
      <span className={`text-[22px] font-extrabold tracking-tight ${abierta ? 'text-p-mal' : 'text-p-texto'}`}>
        {fmtDuracion(minutos)}
      </span>
      <span className="text-sm text-p-texto2">
        {abierta ? (
          <>
            parado desde las <strong className="text-p-texto">{horaPlanta(inc.created_at)}</strong>
          </>
        ) : (
          <>
            de parada · <strong className="text-p-texto">{t.rango}</strong>
          </>
        )}{' '}
        · {t.dia}
        {mostrarCostes && !abierta ? ` · ${inc.coste ?? 0} €` : ''}
      </span>
    </p>
  )
}

const ESTADO_INCIDENCIA: Record<string, { texto: string; tono: Tono }> = {
  abierta: { texto: 'Abierta', tono: 'mal' },
  en_revision: { texto: 'En revisión', tono: 'aviso' },
  resuelta: { texto: 'Resuelta', tono: 'ok' },
  cerrada: { texto: 'Cerrada', tono: 'gris' },
}

const PESTANAS_ORDEN: { valor: FiltroOrdenes; texto: string }[] = [
  { valor: 'active', texto: 'En curso' },
  { valor: 'draft', texto: 'Borradores' },
  { valor: 'completed', texto: 'Completadas' },
  { valor: 'cancelled', texto: 'Canceladas' },
  { valor: 'todas', texto: 'Todas' },
]

/** Etiqueta de estado de la fila. Las órdenes en curso no la llevan: su etiqueta es
 *  "A tiempo" / "En riesgo" / "Retraso", que dice más. */
const ESTADO_FILA: Record<string, { texto: string; tono: Tono }> = {
  draft: { texto: 'Borrador', tono: 'gris' },
  completed: { texto: 'Completada', tono: 'ok' },
  cancelled: { texto: 'Cancelada', tono: 'mal' },
}

const BTN = 'min-h-[36px] px-3.5 rounded-[8px] text-sm font-semibold border cursor-pointer disabled:opacity-40'
const BTN_NEUTRO = 'bg-transparent text-p-texto2 border-p-borde hover:text-p-texto'
const BTN_PRINCIPAL = 'bg-p-plan text-white border-p-plan hover:opacity-90'
const BTN_OK = 'bg-p-ok text-white border-p-ok hover:opacity-90'
const BTN_PELIGRO = 'bg-transparent text-p-mal border-p-mal-borde hover:bg-p-mal-bg'

const ESTADOS_ORDEN: Record<string, { label: string; badge: string }> = {
  draft: { label: 'Borrador', badge: 'border-kavana-border text-kavana-text-dim' },
  active: { label: 'Activa', badge: 'border-kavana-orange text-kavana-orange' },
  completed: { label: 'Completada', badge: 'border-kavana-ok text-kavana-ok' },
  cancelled: { label: 'Cancelada', badge: 'border-red-500/50 text-red-400' },
}

const ESTADOS_LINEA: Record<string, string> = {
  pending: 'pendiente',
  in_progress: 'en curso',
  stopped: 'parada',
  completed: 'completada',
}

interface LineDraft {
  workstation_id: string
  modelo_id: string
  product_id: string
  material_id: string
  total_quantity: string
  meters_per_piece: string
}

const LINEA_VACIA: LineDraft = {
  workstation_id: '',
  modelo_id: '',
  product_id: '',
  material_id: '',
  total_quantity: '',
  meters_per_piece: '',
}

const selectCls =
  'bg-kavana-dark border border-kavana-border rounded-sm px-2 py-1 text-sm min-h-[40px] w-full'
const inputSmCls =
  'bg-kavana-dark border border-kavana-border rounded-sm px-2 py-1 text-sm min-h-[40px] w-full'

/** Gestión de órdenes (Fase A1): CRUD y máquina de estados desde la UI. */
function OrdersManager({
  onCambio,
  onVerOrden,
  seguimiento,
}: {
  onCambio: () => void
  onVerOrden: (id: string) => void
  seguimiento: SeguimientoOrden[]
}) {
  const [orders, setOrders] = useState<OrderItem[]>([])
  const [filtro, setFiltro] = useState<FiltroOrdenes>('active')
  const [busqueda, setBusqueda] = useState('')
  const [visibles, setVisibles] = useState(15)
  const [err, setErr] = useState('')
  const [msg, setMsg] = useState('')
  const [showForm, setShowForm] = useState(false)
  const [creando, setCreando] = useState(false)
  const [ocupoId, setOcupoId] = useState<string | null>(null)
  const [form, setForm] = useState({
    cliente: '',
    fecha_entrega: '',
    notas: '',
    estado_inicial: 'draft',
  })
  const [lines, setLines] = useState<LineDraft[]>([{ ...LINEA_VACIA }])
  const [workstations, setWorkstations] = useState<WorkstationOut[]>([])
  const [models, setModels] = useState<QualityModel[]>([])
  // Cascada: modelos asignados a cada puesto (se piden al elegir el puesto)
  const [modelosPuesto, setModelosPuesto] = useState<Record<string, WorkstationModel[]>>({})
  const [products, setProducts] = useState<ProductOut[]>([])
  const [materials, setMaterials] = useState<MaterialOut[]>([])
  const [detalle, setDetalle] = useState<OrderDetailOut | null>(null)
  const [editForm, setEditForm] = useState({ cliente: '', fecha_entrega: '', notas: '' })

  const cargar = () =>
    api
      .listOrders()
      .then(setOrders)
      .catch(() => setErr('No se pudieron cargar las órdenes'))

  useEffect(() => {
    cargar()
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [])

  // Acceso directo desde el panel de turno (?nueva=1): abre el formulario y baja a él
  const [paramsOrden, setParamsOrden] = useSearchParams()
  useEffect(() => {
    if (paramsOrden.get('nueva') !== '1') return
    abrirForm()
    setParamsOrden({ vista: 'ordenes' }, { replace: true })
    setTimeout(() => {
      document.getElementById('ordenes')?.scrollIntoView({ behavior: 'smooth', block: 'start' })
    }, 50)
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [])

  // Lo escrito se busca también en el servidor: las cargadas son solo las últimas 50
  const enTodas = useBusquedaOrdenes(busqueda)
  const conAntiguas = (f: FiltroOrdenes) => {
    const cercanas = filtrarOrdenes(orders, seguimiento, f, busqueda)
    const ids = new Set(cercanas.map((o) => o.id))
    const resto = (enTodas.ordenes ?? []).filter(
      (o) => !ids.has(o.id) && (f === 'todas' || o.estado === f),
    )
    return [...cercanas, ...resto]
  }
  const lista = conAntiguas(filtro)
  const enOtras = busqueda.trim() ? conAntiguas('todas').length - lista.length : 0
  const cuenta = contarOrdenes(orders)
  const segPorNumero = new Map(seguimiento.map((x) => [x.numero, x]))

  const cancelar = (o: OrderItem) => {
    if (!window.confirm(`¿Cancelar la orden ${o.numero}? Dejará de aparecer en producción.`)) return
    transitar(o, 'cancelled')
  }

  const abrirForm = () => {
    const siguiente = !showForm
    setShowForm(siguiente)
    setMsg('')
    setErr('')
    if (siguiente) {
      if (workstations.length === 0)
        api.getWorkstations().then(setWorkstations).catch(() => undefined)
      if (models.length === 0)
        api.getQualityModels().then(setModels).catch(() => undefined)
      if (products.length === 0)
        api.listProducts().then(setProducts).catch(() => undefined)
      if (materials.length === 0)
        api.listMaterials().then(setMaterials).catch(() => undefined)
    }
  }

  const trasCambio = async () => {
    await cargar()
    onCambio()
  }

  const handleCrear = async (e: React.FormEvent) => {
    e.preventDefault()
    setErr('')
    setMsg('')
    const payload: OrderLineIn[] = []
    for (const [i, ln] of lines.entries()) {
      if (!ln.workstation_id) {
        setErr(`La línea ${i + 1} necesita puesto de trabajo`)
        return
      }
      if (!ln.total_quantity || Number(ln.total_quantity) <= 0) {
        setErr(`La línea ${i + 1} necesita una cantidad mayor que 0`)
        return
      }
      payload.push({
        workstation_id: ln.workstation_id,
        total_quantity: Number(ln.total_quantity),
        linea_numero: i + 1,
        ...(ln.product_id ? { product_id: ln.product_id } : {}),
        ...(ln.modelo_id ? { modelo_id: ln.modelo_id } : {}),
        ...(ln.material_id ? { material_id: ln.material_id } : {}),
        ...(ln.meters_per_piece && Number(ln.meters_per_piece) > 0
          ? { meters_per_piece: Number(ln.meters_per_piece) }
          : {}),
      })
    }
    setCreando(true)
    try {
      const creada = await api.createOrder({
        cliente: form.cliente || null,
        fecha_entrega: form.fecha_entrega || null,
        notas: form.notas || null,
        estado_inicial: form.estado_inicial as 'draft' | 'active',
        lines: payload,
      })
      setMsg(`Orden ${creada.numero} creada`)
      setForm({ cliente: '', fecha_entrega: '', notas: '', estado_inicial: 'draft' })
      setLines([{ ...LINEA_VACIA }])
      setShowForm(false)
      await trasCambio()
    } catch (e) {
      setErr(e instanceof Error ? e.message : 'Error al crear la orden')
    } finally {
      setCreando(false)
    }
  }

  const transitar = async (o: OrderItem, to: 'active' | 'completed' | 'cancelled') => {
    setErr('')
    setMsg('')
    setOcupoId(o.id)
    try {
      await api.transitionOrder(o.id, to)
      setMsg(`${o.numero}: ${ESTADOS_ORDEN[to]?.label ?? to}`)
      if (detalle?.id === o.id) setDetalle(null)
      await trasCambio()
    } catch (e) {
      setErr(e instanceof Error ? e.message : 'Error de transición')
    } finally {
      setOcupoId(null)
    }
  }

  const eliminar = async (o: OrderItem) => {
    if (!window.confirm(`¿Eliminar el borrador ${o.numero}?`)) return
    setErr('')
    setMsg('')
    setOcupoId(o.id)
    try {
      await api.deleteOrder(o.id)
      setMsg(`Orden ${o.numero} eliminada`)
      if (detalle?.id === o.id) setDetalle(null)
      await trasCambio()
    } catch (e) {
      setErr(e instanceof Error ? e.message : 'Error al eliminar')
    } finally {
      setOcupoId(null)
    }
  }

  const abrirDetalle = async (o: OrderItem) => {
    if (detalle?.id === o.id) {
      setDetalle(null)
      return
    }
    setErr('')
    try {
      const d = await api.getOrder(o.id)
      setDetalle(d)
      setEditForm({
        cliente: d.cliente ?? '',
        fecha_entrega: (d.fecha_entrega ?? '').slice(0, 10),
        notas: d.notas ?? '',
      })
    } catch (e) {
      setErr(e instanceof Error ? e.message : 'No se pudo cargar la orden')
    }
  }

  const guardarCabecera = async (e: React.FormEvent) => {
    e.preventDefault()
    if (!detalle) return
    setErr('')
    setMsg('')
    try {
      await api.updateOrder(detalle.id, {
        cliente: editForm.cliente || null,
        fecha_entrega: editForm.fecha_entrega || null,
        notas: editForm.notas || null,
      })
      setMsg(`Orden ${detalle.numero} actualizada`)
      await trasCambio()
    } catch (e2) {
      setErr(e2 instanceof Error ? e2.message : 'Error al guardar')
    }
  }

  const setLinea = (idx: number, campo: keyof LineDraft, valor: string) => {
    setLines((prev) => prev.map((ln, i) => (i === idx ? { ...ln, [campo]: valor } : ln)))
  }

  // Elegir puesto desbloquea sus modelos y limpia lo que dependía del anterior
  const cambiarPuesto = (idx: number, code: string) => {
    setLines((prev) =>
      prev.map((ln, i) =>
        i === idx ? { ...ln, workstation_id: code, modelo_id: '', material_id: '' } : ln,
      ),
    )
    if (code && !modelosPuesto[code]) {
      api
        .getWorkstationModels(code)
        .then((ms) => setModelosPuesto((prev) => ({ ...prev, [code]: ms })))
        .catch(() => setModelosPuesto((prev) => ({ ...prev, [code]: [] })))
    }
  }

  // Elegir modelo fija solo su material en ese puesto
  const cambiarModelo = (idx: number, modeloId: string) => {
    const modelo = (modelosPuesto[lines[idx].workstation_id] ?? []).find((m) => m.id === modeloId)
    setLines((prev) =>
      prev.map((ln, i) =>
        i === idx ? { ...ln, modelo_id: modeloId, material_id: modelo?.material_id ?? '' } : ln,
      ),
    )
  }

  return (
    <div className="bg-p-tarjeta border border-p-borde rounded-[14px] p-5 sm:px-6 space-y-4">
      <div className="flex items-center justify-between">
        <h2 className="m-0 text-lg font-bold text-p-texto">Gestión de órdenes</h2>
        <button
          type="button"
          onClick={abrirForm}
          className="min-h-[40px] px-4 border border-kavana-orange text-kavana-orange text-xs font-bold uppercase tracking-widest rounded-sm hover:bg-kavana-orange hover:text-white transition-colors"
        >
          {showForm ? 'Cerrar' : '+ Nueva orden'}
        </button>
      </div>

      {msg && (
        <p className="text-kavana-ok text-sm border border-kavana-ok/40 rounded-sm p-2">{msg}</p>
      )}
      {err && <p className="text-kavana-danger text-sm">{err}</p>}

      {showForm && (
        <form onSubmit={handleCrear} className="border border-kavana-border rounded-sm p-3 space-y-3">
          <div className="grid grid-cols-2 md:grid-cols-4 gap-2">
            <label className="block">
              <span className="label-industrial text-[10px] text-kavana-text-dim">Cliente</span>
              <input
                className={inputSmCls}
                value={form.cliente}
                onChange={(e) => setForm({ ...form, cliente: e.target.value })}
              />
            </label>
            <label className="block">
              <span className="label-industrial text-[10px] text-kavana-text-dim">
                Fecha de entrega
              </span>
              <input
                type="date"
                className={inputSmCls}
                value={form.fecha_entrega}
                onChange={(e) => setForm({ ...form, fecha_entrega: e.target.value })}
              />
            </label>
            <label className="block">
              <span className="label-industrial text-[10px] text-kavana-text-dim">
                Estado inicial
              </span>
              <select
                className={selectCls}
                value={form.estado_inicial}
                onChange={(e) => setForm({ ...form, estado_inicial: e.target.value })}
              >
                <option value="draft">Borrador</option>
                <option value="active">Activa</option>
              </select>
            </label>
            <label className="block">
              <span className="label-industrial text-[10px] text-kavana-text-dim">Notas</span>
              <input
                className={inputSmCls}
                value={form.notas}
                onChange={(e) => setForm({ ...form, notas: e.target.value })}
              />
            </label>
          </div>

          <div className="space-y-2">
            <div className="flex items-center justify-between">
              <span className="label-industrial text-[10px] text-kavana-text-dim">Líneas</span>
              <button
                type="button"
                onClick={() => setLines((prev) => [...prev, { ...LINEA_VACIA }])}
                className="text-kavana-orange text-xs uppercase tracking-widest hover:underline"
              >
                + Añadir línea
              </button>
            </div>
            {lines.map((ln, idx) => (
              <div
                key={idx}
                className="grid grid-cols-2 md:grid-cols-6 gap-2 border-t border-kavana-border pt-2"
              >
                <label className="block">
                  <span className="label-industrial text-[10px] text-kavana-text-dim">Puesto</span>
                  <select
                    required
                    className={selectCls}
                    value={ln.workstation_id}
                    onChange={(e) => cambiarPuesto(idx, e.target.value)}
                  >
                    <option value="">—</option>
                    {workstations.filter((w) => w.is_active).map((w) => (
                      <option key={w.id} value={w.code}>
                        {w.code} · {w.name}
                      </option>
                    ))}
                  </select>
                </label>
                <label className="block">
                  <span className="label-industrial text-[10px] text-kavana-text-dim">Pieza</span>
                  <select
                    className={selectCls}
                    value={ln.modelo_id}
                    disabled={!ln.workstation_id}
                    onChange={(e) => cambiarModelo(idx, e.target.value)}
                  >
                    <option value="">
                      {!ln.workstation_id
                        ? 'Elige puesto'
                        : (modelosPuesto[ln.workstation_id] ?? []).length === 0
                          ? 'Sin modelos asignados'
                          : '—'}
                    </option>
                    {(modelosPuesto[ln.workstation_id] ?? []).map((m) => (
                      <option key={m.id} value={m.id}>
                        {m.code}
                      </option>
                    ))}
                  </select>
                </label>
                <label className="block">
                  <span className="label-industrial text-[10px] text-kavana-text-dim">
                    Producto
                  </span>
                  <select
                    className={selectCls}
                    value={ln.product_id}
                    onChange={(e) => setLinea(idx, 'product_id', e.target.value)}
                  >
                    <option value="">—</option>
                    {products.filter((p) => p.is_active).map((p) => (
                      <option key={p.id} value={p.id}>
                        {p.code}
                      </option>
                    ))}
                  </select>
                </label>
                <label className="block">
                  <span className="label-industrial text-[10px] text-kavana-text-dim">
                    Material
                  </span>
                  {(() => {
                    const modelo = (modelosPuesto[ln.workstation_id] ?? []).find((m) => m.id === ln.modelo_id)
                    const stock = modelo ? materials.find((m) => m.id === modelo.material_id)?.stock_current : undefined
                    return (
                      <div className={`${selectCls} flex flex-col justify-center mono-data`}>
                        <span>{modelo?.material_code ?? '—'}</span>
                        {modelo && stock != null && (
                          <span
                            className={`text-[10px] ${stock > 0 ? 'text-kavana-text-dim' : 'text-kavana-warn'}`}
                          >
                            {stock > 0
                              ? `${Number(stock).toLocaleString('es-ES', { maximumFractionDigits: 0 })} kg en stock`
                              : 'Sin stock registrado'}
                          </span>
                        )}
                      </div>
                    )
                  })()}
                </label>
                <label className="block">
                  <span className="label-industrial text-[10px] text-kavana-text-dim">Cant.</span>
                  <input
                    type="number"
                    min="1"
                    step="1"
                    required
                    className={inputSmCls}
                    value={ln.total_quantity}
                    onChange={(e) => setLinea(idx, 'total_quantity', e.target.value)}
                  />
                </label>
                <label className="block">
                  <span className="label-industrial text-[10px] text-kavana-text-dim">m/ud</span>
                  <div className="flex gap-1">
                    <input
                      type="number"
                      min="0"
                      step="0.01"
                      className={inputSmCls}
                      value={ln.meters_per_piece}
                      onChange={(e) => setLinea(idx, 'meters_per_piece', e.target.value)}
                    />
                    {lines.length > 1 && (
                      <button
                        type="button"
                        aria-label="Quitar línea"
                        onClick={() => setLines((prev) => prev.filter((_, i) => i !== idx))}
                        className="px-2 border border-red-500/50 text-red-400 rounded-sm text-sm hover:bg-red-500/10"
                      >
                        ✕
                      </button>
                    )}
                  </div>
                </label>
              </div>
            ))}
          </div>

          <button
            type="submit"
            disabled={creando}
            className="w-full min-h-[44px] bg-kavana-orange text-white font-bold uppercase tracking-widest rounded-sm hover:opacity-90 disabled:opacity-40"
          >
            {creando ? 'Creando…' : 'Crear orden'}
          </button>
        </form>
      )}

      {orders.length === 0 && !err && (
        <p className="text-kavana-text-dim text-sm">Sin órdenes. Crea la primera desde aquí.</p>
      )}

      {orders.length > 0 && (
        <div className="flex flex-wrap items-center gap-3">
          <Selector
            opciones={PESTANAS_ORDEN.map((p) => ({ valor: p.valor, texto: `${p.texto} (${cuenta[p.valor]})` }))}
            valor={filtro}
            onCambio={(f) => {
              setFiltro(f)
              setVisibles(15)
            }}
            etiqueta="Estado de las órdenes"
          />
          <input
            type="search"
            aria-label="Buscar órdenes"
            placeholder="N.º de orden, cliente, puesto, bobina u operario"
            value={busqueda}
            onChange={(e) => {
              setBusqueda(e.target.value)
              setVisibles(15)
            }}
            className="flex-1 min-w-[220px] min-h-[44px] px-3 rounded-[10px] border border-p-borde bg-p-tarjeta text-sm text-p-texto"
          />
        </div>
      )}

      {orders.length > 0 && lista.length === 0 && (
        <p className="m-0 text-sm text-p-texto2">
          {enTodas.buscando
            ? 'Buscando también en las antiguas…'
            : busqueda.trim()
              ? 'Ninguna orden encaja con lo que buscas en esta pestaña.'
              : 'No hay órdenes en esta pestaña.'}
        </p>
      )}

      {enOtras > 0 && (
        <button
          type="button"
          onClick={() => setFiltro('todas')}
          className={`${BTN} ${BTN_NEUTRO} self-start`}
        >
          {enOtras === 1 ? 'Hay 1 más en otras pestañas' : `Hay ${enOtras} más en otras pestañas`}: ver todas
        </button>
      )}

      <ul className="m-0 p-0 list-none flex flex-col gap-2.5">
        {lista.slice(0, visibles).map((o) => {
          const ocupada = ocupoId === o.id
          const seg = segPorNumero.get(o.numero)
          const pct = seg && seg.objetivo > 0 ? (seg.piezas / seg.objetivo) * 100 : null
          const estOrden = seg ? ESTADO_ORDEN[seg.estado] : null
          const pastilla = ESTADO_FILA[o.estado]
          return (
            <li key={o.id} className="rounded-[10px] border border-p-borde p-3 text-sm">
              <div className="grid grid-cols-1 md:grid-cols-[minmax(0,1.3fr)_minmax(0,1fr)_auto] items-center gap-x-6 gap-y-2">
                <div className="min-w-0">
                  <p className="m-0 flex flex-wrap items-center gap-2">
                    <span className="mono-data font-bold text-base text-p-texto">{o.numero}</span>
                    {pastilla && <Pastilla tono={pastilla.tono}>{pastilla.texto}</Pastilla>}
                  </p>
                  <p className="m-0 text-xs text-p-texto2 truncate">
                    {[o.cliente ?? 'Sin cliente', seg?.producto, seg?.puesto].filter(Boolean).join(' · ')}
                  </p>
                </div>
                <div className="min-w-0">
                  {seg && pct !== null && (
                    <>
                      <p className="m-0 mb-1 text-xs text-p-texto2">
                        <strong className="text-p-texto">{fmtNum(seg.piezas)}</strong> de {fmtNum(seg.objetivo)}{' '}
                        piezas · {fmtNum(Math.round(pct))} %
                      </p>
                      <BarraProgreso pct={pct} tono={estOrden?.tono ?? 'gris'} etiqueta={`Avance de ${o.numero}`} />
                    </>
                  )}
                </div>
                <div className="flex md:flex-col md:items-end items-center gap-x-3 gap-y-1">
                  <span className="text-sm font-semibold text-p-texto whitespace-nowrap">
                    {o.fecha_entrega ? `Entrega ${fmtEntrega(o.fecha_entrega)}` : 'Sin fecha de entrega'}
                  </span>
                  {estOrden && <Pastilla tono={estOrden.tono}>{estOrden.texto}</Pastilla>}
                </div>
              </div>

              <div className="mt-2.5 flex flex-wrap items-center gap-2">
                <button
                  type="button"
                  aria-label={`Seguimiento de ${o.numero}`}
                  onClick={() => onVerOrden(o.id)}
                  className={`${BTN} ${BTN_NEUTRO}`}
                >
                  Seguimiento
                </button>
                <button
                  type="button"
                  onClick={() => abrirDetalle(o)}
                  className={`${BTN} ${BTN_NEUTRO}`}
                >
                  {detalle?.id === o.id ? 'Cerrar detalle' : 'Detalle'}
                </button>
                {o.estado === 'draft' && (
                  <>
                    <button
                      type="button"
                      disabled={ocupada}
                      onClick={() => transitar(o, 'active')}
                      className={`${BTN} ${BTN_PRINCIPAL}`}
                    >
                      Lanzar
                    </button>
                    <button
                      type="button"
                      disabled={ocupada}
                      onClick={() => eliminar(o)}
                      className={`${BTN} ${BTN_PELIGRO}`}
                    >
                      Eliminar
                    </button>
                  </>
                )}
                {o.estado === 'active' && (
                  <>
                    <button
                      type="button"
                      disabled={ocupada}
                      onClick={() => transitar(o, 'completed')}
                      className={`${BTN} ${BTN_OK}`}
                    >
                      Completar
                    </button>
                    <button
                      type="button"
                      disabled={ocupada}
                      onClick={() => cancelar(o)}
                      className={`${BTN} ${BTN_PELIGRO}`}
                    >
                      Cancelar
                    </button>
                  </>
                )}
              </div>

              {detalle?.id === o.id && (
                <div className="mt-2 border border-kavana-border rounded-sm p-3 space-y-3">
                  <form onSubmit={guardarCabecera} className="grid grid-cols-3 gap-2">
                    <label className="block">
                      <span className="label-industrial text-[10px] text-kavana-text-dim">
                        Cliente
                      </span>
                      <input
                        className={inputSmCls}
                        value={editForm.cliente}
                        onChange={(e) => setEditForm({ ...editForm, cliente: e.target.value })}
                      />
                    </label>
                    <label className="block">
                      <span className="label-industrial text-[10px] text-kavana-text-dim">
                        Entrega
                      </span>
                      <input
                        type="date"
                        className={inputSmCls}
                        value={editForm.fecha_entrega}
                        onChange={(e) =>
                          setEditForm({ ...editForm, fecha_entrega: e.target.value })
                        }
                      />
                    </label>
                    <label className="block">
                      <span className="label-industrial text-[10px] text-kavana-text-dim">
                        Notas
                      </span>
                      <input
                        className={inputSmCls}
                        value={editForm.notas}
                        onChange={(e) => setEditForm({ ...editForm, notas: e.target.value })}
                      />
                    </label>
                    <button
                      type="submit"
                      className="col-span-3 min-h-[40px] border border-kavana-orange text-kavana-orange text-xs font-bold uppercase tracking-widest rounded-sm hover:bg-kavana-orange hover:text-white transition-colors"
                    >
                      Guardar cabecera
                    </button>
                  </form>

                  <table className="w-full text-xs">
                    <thead>
                      <tr className="text-kavana-text-dim text-left">
                        <th className="py-1">Línea</th>
                        <th>Puesto</th>
                        <th>Estado</th>
                        <th className="text-right">Producido / total</th>
                      </tr>
                    </thead>
                    <tbody>
                      {detalle.lines.map((ln) => (
                        <tr key={ln.id} className="border-t border-kavana-border">
                          <td className="py-1 mono-data">#{ln.linea_numero}</td>
                          <td className="mono-data">{ln.workstation_id}</td>
                          <td>{ESTADOS_LINEA[ln.estado] ?? ln.estado}</td>
                          <td className="text-right mono-data">
                            {ln.produced_quantity} / {ln.total_quantity} uds
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
            </li>
          )
        })}
      </ul>

      {lista.length > visibles && (
        <button
          type="button"
          onClick={() => setVisibles((n) => n + 20)}
          className="min-h-[40px] w-full border border-p-borde rounded-[8px] bg-transparent text-sm font-semibold text-p-texto2 hover:text-p-texto cursor-pointer"
        >
          Ver más ({lista.length - visibles} restantes)
        </button>
      )}
    </div>
  )
}

const ESTADOS_CALIDAD: Record<string, { label: string; badge: string }> = {
  approved: { label: 'Aprobado', badge: 'border-kavana-ok text-kavana-ok' },
  rejected: { label: 'Rechazado', badge: 'border-red-500/50 text-red-400' },
  rework: { label: 'Retrabajo', badge: 'border-kavana-orange text-kavana-orange' },
}

/** Bandeja de calidad (Fase A3): resumen de hoy y últimos autocontroles de la planta. */
function QualityBoard() {
  const [records, setRecords] = useState<QualityRecordOut[]>([])
  const [cargado, setCargado] = useState(false)
  const [err, setErr] = useState('')
  const [abierto, setAbierto] = useState<string | null>(null)
  const [filtro, setFiltro] = useState<FiltroControles>('todos')
  const [visibles, setVisibles] = useState(10)

  useEffect(() => {
    api
      .getQualityRecords(200)
      .then((r) => {
        setRecords(r.records)
        setCargado(true)
      })
      .catch(() => setErr('No se pudieron cargar los registros de calidad'))
  }, [])

  const hoy = resumenCalidad(records)
  const fallos = records.filter((r) => r.overall_status !== 'approved').length
  const lista = filtrarControles(records, filtro)

  return (
    <div className="flex flex-col gap-6">
      {cargado && (
        <div className="grid grid-cols-1 sm:grid-cols-3 gap-4" aria-label="Resumen de calidad de hoy">
          <KpiCard
            label="Controles hoy"
            valor={hoy.total === 0 ? '--' : fmtNum(hoy.total)}
            contexto={hoy.total === 0 ? 'Aún no hay controles hoy.' : `${fmtNum(hoy.conformes)} conformes`}
          />
          <KpiCard
            label="Conformes"
            valor={hoy.pct === null ? '--' : fmtNum(hoy.pct)}
            unidad={hoy.pct === null ? undefined : '%'}
            barra={hoy.pct === null ? undefined : { pct: hoy.pct, tono: hoy.noConformes === 0 ? 'ok' : 'aviso' }}
            contexto="Controles aprobados sobre los de hoy."
          />
          <KpiCard
            label="No conformes hoy"
            valor={fmtNum(hoy.noConformes)}
            estado={
              hoy.total === 0
                ? undefined
                : hoy.noConformes === 0
                  ? { texto: 'Ninguno', tono: 'ok' }
                  : { texto: 'Revisar', tono: 'mal' }
            }
            contexto={
              hoy.noConformes === 0
                ? 'Ningún control rechazado ni a retrabajar.'
                : 'Rechazados o a retrabajar. Filtra «Con fallos» para verlos.'
            }
          />
        </div>
      )}

      <div className="bg-p-tarjeta border border-p-borde rounded-[14px] p-5 sm:px-6 space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <h2 className="m-0 text-lg font-bold text-p-texto">Autocontroles de calidad</h2>
          <Selector
            opciones={[
              { valor: 'todos', texto: `Todos (${records.length})` },
              { valor: 'fallos', texto: `Con fallos (${fallos})` },
            ]}
            valor={filtro}
            onCambio={(f) => {
              setFiltro(f)
              setVisibles(10)
            }}
            etiqueta="Filtro de controles"
          />
        </div>

        {err && <p className="text-kavana-danger text-sm">{err}</p>}
        {!err && cargado && records.length === 0 && (
          <p className="text-kavana-text-dim text-sm">Sin autocontroles registrados.</p>
        )}
        {!err && records.length > 0 && lista.length === 0 && (
          <p className="text-kavana-text-dim text-sm">
            Ningún control con fallos entre los {records.length} últimos.
          </p>
        )}

        <ul className="space-y-2">
          {lista.slice(0, visibles).map((r) => {
            const est = ESTADOS_CALIDAD[r.overall_status] ?? {
              label: r.overall_status,
              badge: '',
            }
            const pasan = r.measurements.filter((m) => m.is_passed).length
            const total = r.measurements.length
            return (
              <li key={r.id} className="border-t border-kavana-border pt-2 text-sm">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div className="min-w-0">
                    <p className="mono-data">{r.workstation_id ?? '—'}</p>
                    <p className="text-kavana-text-dim text-xs">
                      {r.operator?.name ?? '—'} ·{' '}
                      {new Date(r.created_at).toLocaleString('es-ES')}
                      {total > 0 ? ` · ${pasan}/${total} controles conformes` : ''}
                    </p>
                  </div>
                  <div className="flex items-center gap-2">
                    <span
                      className={`mono-data text-[10px] uppercase px-2 py-0.5 border rounded-sm ${est.badge}`}
                    >
                      {est.label}
                    </span>
                    {total > 0 && (
                      <button
                        type="button"
                        onClick={() => setAbierto(abierto === r.id ? null : r.id)}
                        className="text-kavana-text-dim text-xs uppercase tracking-widest hover:underline"
                      >
                        {abierto === r.id ? 'Ocultar' : 'Medidas'}
                      </button>
                    )}
                  </div>
                </div>

                {abierto === r.id && (
                  <ul className="mt-2 space-y-1 text-xs">
                    {r.measurements.map((m, i) => (
                      <li key={i} className="flex items-center justify-between gap-2">
                        <span className={m.is_passed ? 'text-kavana-ok' : 'text-kavana-danger'}>
                          {m.is_passed ? '✓' : '✗'} {m.check_name}
                        </span>
                        <span className="mono-data text-kavana-text-dim">
                          {String(m.value_entered)}
                          {m.nominal != null
                            ? ` (nominal ${m.nominal}${m.tol_plus != null ? ` +${m.tol_plus}` : ''}${
                                m.tol_minus != null ? ` -${m.tol_minus}` : ''
                              })`
                            : ''}
                        </span>
                      </li>
                    ))}
                  </ul>
                )}
              </li>
            )
          })}
        </ul>

        {lista.length > visibles && (
          <button
            type="button"
            onClick={() => setVisibles((n) => n + 20)}
            className="min-h-[40px] w-full border border-p-borde rounded-[8px] bg-transparent text-sm font-semibold text-p-texto2 hover:text-p-texto cursor-pointer"
          >
            Ver más ({lista.length - visibles} restantes)
          </button>
        )}
      </div>
    </div>
  )
}
