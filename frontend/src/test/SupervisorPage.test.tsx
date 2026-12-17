import { fireEvent, render, screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { crearTours } from '../lib/tours'
import { MemoryRouter } from 'react-router-dom'
import { SupervisorPage } from '../pages/SupervisorPage'
import { reiniciarOpciones } from '../panel/opciones'
import { turnosRecientes } from '../panel/secciones'

// La opción de costes se lee una vez por carga: cada prueba empieza de cero
beforeEach(() => reiniciarOpciones())

/** Por defecto, Calidad · Trazabilidad: la pantalla que más pruebas tiene. */
function renderPage(url = '/supervisor?vista=calidad&sub=trazabilidad') {
  return render(
    <MemoryRouter initialEntries={[url]}>
      <SupervisorPage />
    </MemoryRouter>,
  )
}

const renderTurno = () => renderPage('/supervisor')

const turnoBody = {
  turno: {
    codigo: 'B',
    inicio: '2026-10-27T19:00:00+00:00',
    fin: '2026-10-28T03:00:00+00:00',
    transcurrido_min: 240,
    duracion_min: 480,
  },
  piezas: 1180,
  plan_turno: 2000,
  plan_ahora: 1000,
  prevision_cierre: 1940,
  serie: [
    { minuto: 0, piezas: 0 },
    { minuto: 240, piezas: 1180 },
  ],
  eficiencia: { oee: 71, disponibilidad: 90, rendimiento: 82, calidad: 97.9, mas_resta: 'rendimiento' },
  paradas: {
    minutos: 46,
    numero: 3,
    mayor: { puesto: 'PUNZ-1', motivo: 'falta de material', descripcion: 'Bobina agotada', minutos: 23, abierta: true },
  },
  chatarra: { kg: 186, pct: 2.1 },
  objetivos: { oee: 75, disponibilidad: 90, rendimiento: 88, calidad: 95, chatarra_max_pct: 3 },
  puestos: [
    {
      code: 'PUNZ-1', name: 'Punzonado', grupo: 'Punzonado', estado: 'parado',
      motivo: 'Falta de material', minutos: 23, ritmo_nominal: 40,
      orden: { numero: '2602', producto: 'Lateral 900', piezas: 48, objetivo: 120 },
    },
    {
      code: 'CORTE-1', name: 'Corte', grupo: 'Corte', estado: 'en_marcha',
      motivo: null, minutos: 2, ritmo_nominal: 60,
      orden: { numero: '2603', producto: 'Larguero 2000', piezas: 310, objetivo: 400 },
    },
  ],
  ordenes: [
    {
      numero: '2602', producto: 'Lateral 900', puesto: 'PUNZ-1', piezas: 48, objetivo: 120,
      entrega: '2026-10-28T03:00:00+00:00', horas_faltan: 3.6, horas_quedan: 3.3, estado: 'retraso',
    },
  ],
  pendientes: [
    {
      urgencia: 'urgente', titulo: 'PUNZ-1 parado · falta de material', detalle: 'Bobina agotada',
      minutos: 23, accion: 'incidencia', ref: 'i1',
    },
    {
      urgencia: 'hoy', titulo: 'Orden 2602 va con retraso', detalle: 'Necesita 3,6 h.',
      minutos: null, accion: 'orden', ref: '2602',
    },
  ],
}

const plantaBody = {
  periodo: 'semana',
  desde: '2026-10-26T05:00:00+00:00',
  hasta: '2026-10-28T17:00:00+00:00',
  piezas: 38400,
  plan: 42000,
  eficiencia: { oee: 69, disponibilidad: 84, rendimiento: 86, calidad: 96 },
  paradas: {
    minutos: 445,
    numero: 24,
    media_min: 19,
    por_causa: [
      { causa: 'falta de material', minutos: 190, pct: 43 },
      { causa: 'avería', minutos: 120, pct: 27 },
    ],
  },
  chatarra_pct: 4,
  puestos: [
    { puesto: 'PUNZ-1', oee: 58, disponibilidad: 70, rendimiento: 85, calidad: 97 },
    { puesto: 'LINEA-1', oee: 81, disponibilidad: 95, rendimiento: 88, calidad: 97 },
  ],
  detalle_puestos: [
    {
      puesto: 'PUNZ-1',
      piezas: 9000,
      plan: 12000,
      eficiencia: { oee: 58, disponibilidad: 70, rendimiento: 85, calidad: 97 },
      paradas_min: 300,
      paradas_n: 10,
      kg_material: 800,
      chatarra_kg: 24,
      chatarra_pct: 3,
    },
  ],
  anterior: { eficiencia: 66, piezas: 35000, paradas_min: 505 },
  entregas: { total: 17, a_tiempo: 14, tarde: ['2591', '2594', '2598'] },
  tendencia: [
    { semana: 'S43', oee: 66 },
    { semana: 'S44', oee: 69 },
  ],
  ordenes: [],
  objetivos: { oee: 75, disponibilidad: 90, rendimiento: 88, calidad: 95, chatarra_max_pct: 3 },
}

const informeBody = {
  fecha: '2026-10-26',
  turno: 'A',
  inicio: '2026-10-26T06:00:00-05:00',
  fin: '2026-10-26T14:00:00-05:00',
  puestos: [
    {
      puesto: 'DOBL-1', ordenes: 1, piezas: 42, consumo_kg: 470.4, consumo_m: 0,
      merma_kg: 3.2, merma_coste: 4, autocontroles: 3, autocontroles_nok: 1,
      incidencias: 1, parada_min: 15,
    },
  ],
  totales: {
    piezas: 42, consumo_kg: 470.4, consumo_m: 0, merma_kg: 3.2, merma_coste: 4,
    autocontroles: 3, autocontroles_nok: 1, incidencias: 1, parada_min: 15,
  },
}

const ordersBody = [
  { id: 'OP1', numero: 'OP-DEMO-001', estado: 'active', cliente: 'Cliente demo', fecha_entrega: '2026-08-22T00:00:00Z' },
  { id: 'OP2', numero: 'OP-DEMO-002', estado: 'completed', cliente: 'Cliente demo', fecha_entrega: '2026-08-18T00:00:00Z' },
]

function fichaDe(
  numero: string,
  eventos: unknown[],
  resumen: Record<string, unknown> = {},
) {
  return {
    resumen: {
      numero,
      estado: 'active',
      cliente: null,
      piezas_producidas: 10,
      piezas_objetivo: 100,
      merma_kg: 0,
      kg_consumidos: 12.5,
      kg_por_bobina: [
        {
          stock_item_id: 's1',
          coil_id: 'COIL-DEMO-001',
          lote: 'L1',
          kg: 12.5,
          origen: 'alta_manual',
          pendiente_verificacion: true,
        },
      ],
      personas: [{ id: 'u1', nombre: 'Operario Demo', eventos: 3, piezas: 10 }],
      paradas_minutos: 0,
      paradas_abiertas: 0,
      incidencias: 0,
      eficiencia_media_uds_h: null,
      lineas: [],
      generada_en: '2026-08-15T10:00:00Z',
      ...resumen,
    },
    linea_tiempo: eventos,
    categorias: ['produccion', 'calidad', 'bobina', 'parada', 'incidencia', 'estado'],
  }
}

const traceOP1 = fichaDe('OP-DEMO-001', [
  {
    id: 'e3',
    timestamp: '2026-08-15T09:00:00Z',
    categoria: 'estado',
    titulo: 'Línea terminada',
    detalle: '',
    quien: 'Operario Demo',
    cantidad: null,
    unidad: null,
  },
  {
    id: 'e2',
    timestamp: '2026-08-15T08:01:00Z',
    categoria: 'produccion',
    titulo: 'Producción',
    detalle: 'bobina COIL-DEMO-001 · 12,5 kg consumidos',
    quien: 'Operario Demo',
    cantidad: 10,
    unidad: 'uds',
  },
  {
    id: 'e1',
    timestamp: '2026-08-15T08:00:00Z',
    categoria: 'bobina',
    titulo: 'Bobina COIL-DEMO-001 dada de alta a mano',
    detalle: 'en LINEA-1 · pendiente de verificar',
    quien: 'Operario Demo',
    cantidad: 500,
    unidad: 'kg',
  },
])

const traceOP2 = fichaDe(
  'OP-DEMO-002',
  [
    {
      id: 'f1',
      timestamp: '2026-08-15T14:00:00Z',
      categoria: 'estado',
      titulo: 'Cierre de turno',
      detalle: 'motivo: fin de jornada',
      quien: 'Operario Demo',
      cantidad: null,
      unidad: null,
    },
  ],
  { kg_por_bobina: [], personas: [] },
)

function stubApi(
  opts: { orders?: unknown; trace?: Record<string, unknown>; costes?: boolean; turno?: unknown; planta?: object } = {},
) {
  const { orders = ordersBody, trace = {}, costes = true, turno = turnoBody, planta = {} } = opts
  vi.stubGlobal('fetch', vi.fn((url: string) => {
    if (url.includes('/supervisor/panel/opciones')) {
      return Promise.resolve({ ok: true, json: async () => ({ mostrar_costes: costes }) })
    }
    if (url.includes('/supervisor/planta')) {
      return Promise.resolve({
        ok: true,
        json: async () => ({ ...plantaBody, ...planta, periodo: url.split('periodo=')[1] }),
      })
    }
    if (url.includes('/supervisor/turno')) {
      return Promise.resolve({ ok: true, json: async () => turno })
    }
    if (url.includes('/supervisor/panel/costes')) {
      return Promise.resolve({
        ok: true,
        json: async () => ({
          periodo: 'mes',
          desde: '2026-10-01T05:00:00+00:00',
          hasta: '2026-11-01T05:00:00+00:00',
          coste_kg: {
            valor: 3.2,
            periodo_anterior: 3.5,
            objetivo: null,
            material: 2.4,
            transformacion: 0.8,
          },
          coste_total: 640,
          kg_total: 200,
          lineas_metros_excluidas: 0,
          ordenes_completadas: 2,
          desviacion: { pct: null, euros: null, ordenes_con_estimado: 0 },
          chatarra: { euros: 0, pct_material: 0 },
          por_familia: [
            {
              familia: 'sin_clasificar',
              etiqueta: 'Sin clasificar',
              kg: 200,
              material: 2.4,
              transformacion: 0.8,
              merma_pct: 0,
              ordenes: 2,
            },
          ],
          reparto: [{ clave: 'material', etiqueta: 'Material', euros: 640, pct: 100 }],
          coste_paradas: { total: 0, por_tipo: [], horas: 0 },
          tendencia: [{ semana: '2026-10-26', valor: 3.2 }],
          ordenes: [],
        }),
      })
    }
    if (url.includes('/supervisor/informe-turno')) {
      return Promise.resolve({ ok: true, json: async () => informeBody })
    }
    if (url.includes('/api/v1/orders')) {
      return Promise.resolve({ ok: true, json: async () => orders })
    }
    if (url.includes('/api/v1/trace/orders/')) {
      const partes = url.split('/')
      const id = partes[partes.length - 2]
      return Promise.resolve({
        ok: true,
        json: async () => trace[id ?? ''] ?? fichaDe('vacía', []),
      })
    }
    return Promise.resolve({ ok: false, status: 404, json: async () => ({}) })
  }))
}

describe('Panel de Supervisor (planta en un vistazo)', () => {
  it('Turno abre por defecto con la frase de estado y sus cuatro indicadores', async () => {
    stubApi()

    renderTurno()

    const estado = await screen.findByRole('region', { name: 'Estado' })
    expect(estado).toHaveTextContent('En ritmo, pero con 1 puesto parado')
    expect(estado).toHaveTextContent('cerrarás el turno en 1.940 de 2.000 piezas (97 %)')
    expect(estado).toHaveTextContent('PUNZ-1 lleva 23 min parado por falta de material')
    expect(screen.getByText('Piezas buenas').closest('article')).toHaveTextContent('1.180de 2.000')
    expect(screen.getByText('Eficiencia del turno').closest('article')).toHaveTextContent('Por debajo')
    expect(screen.getByText('Tiempo parado').closest('article')).toHaveTextContent('3 paradas')
    expect(screen.getByText('Chatarra').closest('article')).toHaveTextContent('Correcto')
    vi.unstubAllGlobals()
  })

  it('Turno muestra pendientes, puestos y órdenes', async () => {
    stubApi()

    renderTurno()

    const pendientes = await screen.findByRole('region', { name: 'Pendiente de actuar' })
    expect(pendientes).toHaveTextContent('Urgente')
    expect(pendientes).toHaveTextContent('PUNZ-1 parado · falta de material')
    expect(screen.getByRole('article', { name: 'PUNZ-1: Parado' })).toHaveTextContent('2602 · Lateral 900')
    expect(screen.getByRole('article', { name: 'CORTE-1: En marcha' })).toBeInTheDocument()
    expect(screen.getByRole('region', { name: 'Órdenes en curso' })).toHaveTextContent('Retraso')
    vi.unstubAllGlobals()
  })

  it('un aviso de incidencia lleva a Paradas', async () => {
    stubApi()
    const user = userEvent.setup()

    renderTurno()
    await user.click(await screen.findByRole('button', { name: 'Ver incidencia' }))

    expect(screen.getByRole('link', { name: 'Paradas' })).toHaveAttribute('aria-current', 'page')
    vi.unstubAllGlobals()
  })

  it('T-094: el panel de turno tiene "+ Nueva orden" y abre el formulario en Órdenes', async () => {
    stubApi()
    const user = userEvent.setup()

    renderTurno()
    await user.click(await screen.findByRole('button', { name: '+ Nueva orden' }))

    expect(screen.getByRole('link', { name: 'Órdenes' })).toHaveAttribute('aria-current', 'page')
    // El formulario ya está abierto (su botón pasa a "Cerrar") y se puede crear la orden
    expect(await screen.findByRole('button', { name: 'Crear orden' })).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Cerrar' })).toBeInTheDocument()
    vi.unstubAllGlobals()
  })

  it('sin ritmo en los puestos lo dice en vez de inventar un plan', async () => {
    stubApi()
    const original = { ...turnoBody }
    Object.assign(turnoBody, { plan_turno: null, plan_ahora: null, eficiencia: null })

    renderTurno()

    expect(await screen.findByText('Sin plan del turno')).toBeInTheDocument()
    expect(screen.getByText('Eficiencia del turno').closest('article')).toHaveTextContent('--')
    Object.assign(turnoBody, original)
    vi.unstubAllGlobals()
  })

  it('los costes viven en Estadísticas, con el €/kg del backend', async () => {
    stubApi()
    const user = userEvent.setup()

    renderTurno()

    // En vivo no aparece la vista de costes
    expect(screen.getByRole('link', { name: 'En vivo' })).toHaveAttribute('aria-current', 'page')
    expect(screen.queryByText('Cuánto cuesta producir')).not.toBeInTheDocument()

    await user.click(screen.getByRole('link', { name: 'Estadísticas' }))
    await user.click(await screen.findByRole('button', { name: 'Costes' }))

    expect(screen.getByRole('button', { name: 'Costes' })).toHaveAttribute('aria-pressed', 'true')
    const titulo = await screen.findByText('Coste por kilo')
    expect(titulo.closest('article')).toHaveTextContent('3,20')
    expect(screen.getByRole('button', { name: 'Exportar informe' })).toBeInTheDocument()
    vi.unstubAllGlobals()
  })

  it('sin costes activados no hay sub-pestaña Costes: el enlace cae en Material, sin euros', async () => {
    stubApi({ costes: false })

    renderPage('/supervisor?vista=estadisticas&sub=costes')

    expect(await screen.findByText('Material y merma')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Material' })).toHaveAttribute('aria-pressed', 'true')
    expect(screen.queryByRole('button', { name: 'Costes' })).not.toBeInTheDocument()
    expect(await screen.findByText('Kilos transformados')).toBeInTheDocument()
    const cuerpo = document.body.textContent ?? ''
    expect(cuerpo).not.toContain('€')
    expect(cuerpo).not.toContain('Exportar informe')
    vi.unstubAllGlobals()
  })

  it('con costes activados aparecen las sub-pestañas Material y Costes', async () => {
    stubApi({ costes: true })

    renderPage('/supervisor?vista=estadisticas')

    expect(await screen.findByRole('button', { name: 'Costes' })).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Material' })).toBeInTheDocument()
    vi.unstubAllGlobals()
  })

  it('abre la vista pedida en la URL: Estadísticas con su frase de estado', async () => {
    stubApi()

    renderPage('/supervisor?vista=estadisticas')

    expect(screen.getByRole('link', { name: 'Estadísticas' })).toHaveAttribute('aria-current', 'page')
    const estado = await screen.findByRole('region', { name: 'Estado' })
    expect(estado).toHaveTextContent('Eficiencia 69 %, mejorando, pero 6 puntos por debajo del objetivo')
    expect(estado).toHaveTextContent('paradas por falta de material')
    expect(estado).toHaveTextContent('El cuello de botella es PUNZ-1 (58 %)')
    expect(screen.getByText('Entregas a tiempo').closest('article')).toHaveTextContent('Tarde: 2591, 2594, 2598')
    expect(screen.getByRole('region', { name: '¿Qué puesto frena la planta?' })).toHaveTextContent('PUNZ-1')
    // Las paradas y las entregas tienen su propia sección
    expect(screen.queryByRole('region', { name: '¿Por qué paramos?' })).not.toBeInTheDocument()
    expect(screen.queryByRole('region', { name: '¿Qué entregas están en peligro?' })).not.toBeInTheDocument()
    vi.unstubAllGlobals()
  })

  it('las estadísticas cambian de periodo con el selector', async () => {
    stubApi()
    const user = userEvent.setup()
    renderPage('/supervisor?vista=estadisticas')

    await screen.findByRole('region', { name: 'Estado' })
    await user.click(screen.getByRole('button', { name: 'Hoy' }))

    expect(screen.getByRole('button', { name: 'Hoy' })).toHaveAttribute('aria-pressed', 'true')
    expect((await screen.findAllByText(/vs día anterior/)).length).toBeGreaterThan(0)
    vi.unstubAllGlobals()
  })

  it('el botón Modo TV abre la pantalla de planta y Esc la cierra', async () => {
    stubApi()
    const user = userEvent.setup()

    renderTurno()
    await screen.findByRole('region', { name: 'Estado' })
    await user.click(screen.getByRole('button', { name: 'Modo TV' }))

    const tv = screen.getByRole('dialog', { name: 'Modo TV' })
    expect(tv).toHaveTextContent('Turno B')
    expect(tv).toHaveTextContent('1.180')
    await user.keyboard('{Escape}')
    expect(screen.queryByRole('dialog', { name: 'Modo TV' })).not.toBeInTheDocument()
    vi.unstubAllGlobals()
  })

  it('muestra el informe de turno por puesto con totales', async () => {
    stubApi()

    renderPage('/supervisor?vista=produccion')

    expect(await screen.findByText('DOBL-1')).toBeInTheDocument()
    expect(screen.getByText('(1 NOK)')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Descargar CSV' })).toBeEnabled()
    expect(screen.getByRole('button', { name: 'Imprimir / PDF' })).toBeInTheDocument()
    vi.unstubAllGlobals()
  })

  it('sin conexión lo dice, no inventa valores', async () => {
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue({
      ok: false,
      status: 500,
      json: async () => ({}),
    }))
    renderTurno()
    expect(await screen.findByText(/No se pudo cargar el turno/)).toBeInTheDocument()
    vi.unstubAllGlobals()
  })
})

describe('Secciones del panel (T-194)', () => {
  it('el menú tiene seis secciones, una por pregunta', () => {
    stubApi()
    renderTurno()

    const menu = screen.getByRole('navigation', { name: 'Vistas del panel' })
    expect(within(menu).getAllByRole('link').map((a) => a.textContent)).toEqual([
      'En vivo', 'Producción', 'Calidad', 'Paradas', 'Órdenes', 'Estadísticas',
    ])
    vi.unstubAllGlobals()
  })

  it('la ficha de un puesto se abre sin cambiar de sección y Volver regresa', async () => {
    stubApi()
    const user = userEvent.setup()
    renderTurno()

    await user.click(await screen.findByRole('button', { name: 'Ver la ficha de PUNZ-1' }))

    expect(screen.getByRole('link', { name: 'En vivo' })).toHaveAttribute('aria-current', 'page')
    expect(screen.queryByRole('region', { name: 'Puestos ahora' })).not.toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: '← Volver' }))
    expect(await screen.findByRole('region', { name: 'Puestos ahora' })).toBeInTheDocument()
    vi.unstubAllGlobals()
  })

  it('Paradas enseña las abiertas ahora y por qué se para', async () => {
    stubApi()
    renderPage('/supervisor?vista=paradas')

    const abiertas = await screen.findByRole('region', { name: 'Paradas abiertas ahora' })
    expect(abiertas).toHaveTextContent('PUNZ-1')
    expect(abiertas).toHaveTextContent('Falta de material')
    expect(abiertas).toHaveTextContent('23 min')
    expect(abiertas).not.toHaveTextContent('CORTE-1')
    expect(await screen.findByRole('region', { name: '¿Por qué paramos?' })).toHaveTextContent('avería')
    vi.unstubAllGlobals()
  })

  it('Órdenes junta las entregas en peligro y la gestión de órdenes', async () => {
    stubApi()
    renderPage('/supervisor?vista=ordenes')

    expect(await screen.findByRole('region', { name: '¿Qué entregas están en peligro?' })).toBeInTheDocument()
    expect(screen.getByRole('heading', { name: 'Gestión de órdenes' })).toBeInTheDocument()
    expect(screen.queryByRole('heading', { name: 'Incidencias de planta' })).not.toBeInTheDocument()
    vi.unstubAllGlobals()
  })

  it('si ninguna orden va tarde, no dice que primero salen las que van tarde', async () => {
    const aTiempo = turnoBody.ordenes.map((o) => ({ ...o, estado: 'a_tiempo' }))
    stubApi({ turno: { ...turnoBody, ordenes: aTiempo }, planta: { ordenes: aTiempo } })
    const user = userEvent.setup()
    renderTurno()

    const enCurso = await screen.findByRole('region', { name: 'Órdenes en curso' })
    expect(enCurso).toHaveTextContent('Ninguna va tarde. Primero la que menos margen tiene')
    expect(enCurso).not.toHaveTextContent('Primero las que van tarde')

    await user.click(screen.getByRole('link', { name: 'Órdenes' }))
    const entregas = await screen.findByRole('region', { name: '¿Qué entregas están en peligro?' })
    expect(entregas).toHaveTextContent('Ninguna va tarde. Primero la que menos margen tiene')
    vi.unstubAllGlobals()
  })

  it('si alguna orden va tarde, dice que esas salen primero', async () => {
    stubApi({ planta: { ordenes: turnoBody.ordenes } })
    const user = userEvent.setup()
    renderTurno()

    const enCurso = await screen.findByRole('region', { name: 'Órdenes en curso' })
    expect(enCurso).toHaveTextContent('Primero las que van tarde')

    await user.click(screen.getByRole('link', { name: 'Órdenes' }))
    const entregas = await screen.findByRole('region', { name: '¿Qué entregas están en peligro?' })
    expect(entregas).toHaveTextContent('Primero las que van tarde')
    vi.unstubAllGlobals()
  })

  it('las horas de trabajo se enseñan en horas, no en días de calendario', async () => {
    const larga = { ...turnoBody.ordenes[0], estado: 'a_tiempo', horas_faltan: 30, horas_quedan: 117 }
    stubApi({ planta: { ordenes: [larga] } })
    renderPage('/supervisor?vista=ordenes')

    const entregas = await screen.findByRole('region', { name: '¿Qué entregas están en peligro?' })
    expect(entregas).toHaveTextContent('Tardará / quedan')
    expect(entregas).toHaveTextContent('30 h / 117 h')
    expect(entregas).toHaveTextContent('contando la cola de su puesto')
    vi.unstubAllGlobals()
  })

  it('el tour cuenta lo que hay ahora en En vivo, Paradas y Órdenes', async () => {
    const tours = crearTours({ ir: () => {} })
    const paso = (clave: string, id: string) => tours[clave]!.find((p) => p.id === id)!

    expect(paso('vivo', 'sv-puestos').content).toContain('Conforme o No conforme')
    expect(tours.paradas![0]!.id).toBe('sv-abiertas')
    expect(paso('ordenes', 'sv-entregas').content).toContain('Primero las que van tarde')

    // Los pasos nuevos apuntan a algo que está en pantalla
    stubApi()
    const user = userEvent.setup()
    renderTurno()
    await screen.findByRole('region', { name: 'Órdenes en curso' })
    expect(document.querySelector(paso('vivo', 'sv-en-curso').anchor as string)).not.toBeNull()
    await user.click(screen.getByRole('link', { name: 'Paradas' }))
    await screen.findByRole('region', { name: 'Paradas abiertas ahora' })
    expect(document.querySelector(paso('paradas', 'sv-abiertas').anchor as string)).not.toBeNull()
    vi.unstubAllGlobals()
  })

  it('Calidad abre en los controles y la trazabilidad va en su sub-pestaña', async () => {
    stubApi()
    const user = userEvent.setup()
    renderPage('/supervisor?vista=calidad')

    expect(screen.getByRole('heading', { name: 'Autocontroles de calidad' })).toBeInTheDocument()
    expect(screen.queryByRole('heading', { name: 'Trazabilidad ISO 9001' })).not.toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: 'Trazabilidad' }))
    expect(screen.getByRole('heading', { name: 'Trazabilidad ISO 9001' })).toBeInTheDocument()
    expect(screen.queryByRole('heading', { name: 'Autocontroles de calidad' })).not.toBeInTheDocument()
    vi.unstubAllGlobals()
  })
})

describe('Trazabilidad ISO 9001 en el panel Supervisor', () => {
  it('carga la primera orden y muestra su ficha con el resumen y la línea de tiempo', async () => {
    stubApi({ trace: { OP1: traceOP1 } })

    renderPage()

    expect(await screen.findByText('OP-DEMO-001 · active')).toBeInTheDocument()
    const resumen = await screen.findByRole('region', { name: 'Resumen de la orden' })
    expect(resumen).toHaveTextContent('10 de 100')
    expect(resumen).toHaveTextContent('12,5 kg')
    expect(screen.getByRole('region', { name: 'Bobinas de la orden' })).toHaveTextContent(
      'Alta manual · sin verificar',
    )
    expect(screen.getByRole('region', { name: 'Personas que intervinieron' })).toHaveTextContent('Operario Demo')
    expect(screen.getByText('10 uds')).toBeInTheDocument()
    expect(screen.getByText(/bobina COIL-DEMO-001 · 12,5 kg consumidos/)).toBeInTheDocument()
    vi.unstubAllGlobals()
  })

  it('con varias líneas aclara que las piezas terminadas son las de la última y desglosa cada línea', async () => {
    const dosLineas = fichaDe('OP-DEMO-001', [], {
      piezas_producidas: 0,
      piezas_objetivo: 12,
      lineas: [
        { numero: 1, puesto: 'PL-220', estado: 'in_progress', producidas: 11, total: 12 },
        { numero: 2, puesto: 'RB-1', estado: 'pending', producidas: 0, total: 12 },
      ],
    })
    stubApi({ trace: { OP1: dosLineas } })

    renderPage()

    const resumen = await screen.findByRole('region', { name: 'Resumen de la orden' })
    expect(resumen).toHaveTextContent('Piezas terminadas')
    expect(resumen).toHaveTextContent('0 de 12')
    expect(resumen).toHaveTextContent('las de la última línea')
    const lineas = screen.getByRole('region', { name: 'Líneas de la orden' })
    expect(lineas).toHaveTextContent('Línea 1 · PL-220')
    expect(lineas).toHaveTextContent('en curso')
    expect(lineas).toHaveTextContent('11 de 12')
    expect(lineas).toHaveTextContent('Línea 2 · RB-1')
    vi.unstubAllGlobals()
  })

  it('la línea de tiempo va de más reciente a más antiguo', async () => {
    stubApi({ trace: { OP1: traceOP1 } })

    renderPage()

    const lineaTiempo = await screen.findByRole('region', { name: 'Línea de tiempo' })
    const titulos = Array.from(lineaTiempo.querySelectorAll('li p:first-child')).map((p) => p.textContent)
    expect(titulos).toEqual([
      'Línea terminada',
      'Producción',
      'Bobina COIL-DEMO-001 dada de alta a mano',
    ])
    vi.unstubAllGlobals()
  })

  it('filtrar por categoría deja solo esos eventos y Todo los devuelve', async () => {
    stubApi({ trace: { OP1: traceOP1 } })

    renderPage()

    await screen.findByText('Línea terminada')
    fireEvent.click(screen.getByRole('button', { name: /Bobinas \(1\)/ }))
    expect(screen.getByText('Bobina COIL-DEMO-001 dada de alta a mano')).toBeInTheDocument()
    expect(screen.queryByText('Línea terminada')).not.toBeInTheDocument()

    fireEvent.click(screen.getByRole('button', { name: /Todo \(3\)/ }))
    expect(screen.getByText('Línea terminada')).toBeInTheDocument()
    vi.unstubAllGlobals()
  })

  it('al cambiar de orden carga la ficha de la nueva orden', async () => {
    stubApi({ trace: { OP1: traceOP1, OP2: traceOP2 } })

    renderPage()

    await screen.findByText('Línea terminada')
    fireEvent.change(screen.getByLabelText('Orden'), { target: { value: 'OP2' } })

    expect(await screen.findByText('Cierre de turno')).toBeInTheDocument()
    expect(screen.queryByText('Línea terminada')).not.toBeInTheDocument()
    expect(screen.getByText(/fin de jornada/)).toBeInTheDocument()
    vi.unstubAllGlobals()
  })

  it('orden sin eventos muestra mensaje vacío, no inventa eventos', async () => {
    stubApi({ trace: { OP1: fichaDe('OP-DEMO-001', [], { kg_por_bobina: [], personas: [] }) } })

    renderPage()

    expect(await screen.findByText('Sin eventos de trazabilidad para esta orden.')).toBeInTheDocument()
    vi.unstubAllGlobals()
  })

  it('sin órdenes muestra aviso y no intenta cargar traza', async () => {
    stubApi({ orders: [] })

    renderPage()

    expect(await screen.findByText('Sin órdenes disponibles.')).toBeInTheDocument()
    vi.unstubAllGlobals()
  })
})

const incidenciaDemo = {
  id: 'INC-1',
  linea_id: 'LINEA-1',
  puesto: 'LINEA-1',
  descripcion: 'Atasco de bobina en la cizalla',
  tipo: 'maquina',
  estado: 'abierta',
  foto_data_url: null,
  resolucion_tipo: null,
  resolucion_descripcion: null,
  tiempo_parada_min: null,
  coste: null,
  created_at: '2026-08-15T10:00:00Z',
  operario: { id: 'u1', name: 'Operario Demo' },
  responsable: null,
  historial: [
    { estado: 'abierta', timestamp: '2026-08-15T10:00:00Z', comentario: 'Incidencia creada', usuario: 'Operario Demo' },
  ],
}

describe('Incidencias de planta en el Supervisor (spec 04 §3.3)', () => {
  function stubConIncidencias(
    fetchMock: (url: string, init?: RequestInit) => Promise<unknown>,
    costes = true,
  ) {
    const base = vi.fn((url: string, init?: RequestInit) => {
      if (url.includes('/supervisor/panel/opciones')) {
        return Promise.resolve({ ok: true, json: async () => ({ mostrar_costes: costes }) })
      }
      if (url.includes('/api/v1/incidencias')) return fetchMock(url, init)
      if (url.includes('/api/v1/orders')) {
        return Promise.resolve({ ok: true, json: async () => [] })
      }
      return Promise.resolve({ ok: false, status: 404, json: async () => ({}) })
    })
    vi.stubGlobal('fetch', base)
  }

  it('lista las incidencias abiertas con su estado', async () => {
    stubConIncidencias(
      vi.fn(() =>
        Promise.resolve({ ok: true, json: async () => ({ success: true, incidencias: [incidenciaDemo] }) }),
      ),
    )
    renderPage('/supervisor?vista=paradas')

    expect(await screen.findByText('Incidencias de planta')).toBeInTheDocument()
    expect(screen.getByText('Atasco de bobina en la cizalla')).toBeInTheDocument()
    expect(screen.getByText('Abierta')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: /resolver/i })).toBeInTheDocument()
    vi.unstubAllGlobals()
  })

  it('sin costes activados la resolución de una incidencia no pide euros', async () => {
    const user = userEvent.setup()
    stubConIncidencias(
      vi.fn(() =>
        Promise.resolve({ ok: true, json: async () => ({ success: true, incidencias: [incidenciaDemo] }) }),
      ),
      false,
    )
    renderPage('/supervisor?vista=paradas')

    await screen.findByText('Atasco de bobina en la cizalla')
    await user.click(screen.getByRole('button', { name: /resolver/i }))

    expect(screen.getByPlaceholderText(/minutos de parada/i)).toBeInTheDocument()
    expect(screen.queryByPlaceholderText(/coste.*€/i)).not.toBeInTheDocument()
    vi.unstubAllGlobals()
  })

  it('resuelve una incidencia con cierre financiero vía PATCH', async () => {
    const user = userEvent.setup()
    stubConIncidencias(
      vi.fn((_url: string, init?: RequestInit) => {
        if (init?.method === 'PATCH') {
          const body = JSON.parse(init.body as string)
          expect(body.estado).toBe('cerrada')
          expect(body.resolucion_tipo).toBe('reparacion')
          expect(body.tiempo_parada_min).toBe(30)
          expect(body.coste).toBe(120)
          return Promise.resolve({
            ok: true,
            json: async () => ({ success: true, msg: 'Incidencia actualizada' }),
          })
        }
        return Promise.resolve({
          ok: true,
          json: async () => ({ success: true, incidencias: [incidenciaDemo] }),
        })
      }),
    )
    renderPage('/supervisor?vista=paradas')

    await screen.findByText('Atasco de bobina en la cizalla')
    await user.click(screen.getByRole('button', { name: /resolver/i }))
    await user.selectOptions(screen.getByLabelText(/estado final/i), 'cerrada')
    await user.selectOptions(screen.getByLabelText(/tipo de resolución/i), 'reparacion')
    await user.type(screen.getByPlaceholderText(/minutos de parada/i), '30')
    await user.type(screen.getByPlaceholderText(/coste.*€/i), '120')
    await user.click(screen.getByRole('button', { name: /confirmar resolución/i }))

    expect(await screen.findByText('Incidencia actualizada')).toBeInTheDocument()
    vi.unstubAllGlobals()
  })

  it('muestra la evidencia fotográfica de la incidencia si existe', async () => {
    stubConIncidencias(
      vi.fn(() =>
        Promise.resolve({
          ok: true,
          json: async () => ({
            success: true,
            incidencias: [
              {
                ...incidenciaDemo,
                foto_data_url: 'data:image/png;base64,AAAA',
              },
            ],
          }),
        }),
      ),
    )
    renderPage('/supervisor?vista=paradas')

    expect(
      await screen.findByAltText(/evidencia de atasco de bobina/i),
    ).toHaveAttribute('src', 'data:image/png;base64,AAAA')
    vi.unstubAllGlobals()
  })
})

/** stubApi + rutas propias: lo que no se pasa aquí lo contesta el stub de siempre. */
function stubConRutas(rutas: Record<string, unknown>, opts: Parameters<typeof stubApi>[0] = {}) {
  stubApi(opts)
  const base = globalThis.fetch as unknown as (url: string, init?: RequestInit) => Promise<unknown>
  vi.stubGlobal(
    'fetch',
    vi.fn((url: string, init?: RequestInit) => {
      for (const [ruta, cuerpo] of Object.entries(rutas)) {
        if (url.includes(ruta)) return Promise.resolve({ ok: true, json: async () => cuerpo })
      }
      return base(url, init)
    }),
  )
}

describe('Producción, Calidad y Paradas completas (T-194, fase 2)', () => {
  const ahora = new Date().toISOString()
  const control = (id: string, estado: string, puesto = 'PERF-LAR') => ({
    id,
    order_id: null,
    workstation_id: puesto,
    overall_status: estado,
    notes: null,
    created_at: ahora,
    operator: { id: 'o1', name: 'Operario Demo' },
    measurements: [],
  })

  it('Producción abre con el turno actual y los dos anteriores, nunca turnos que no han ocurrido', async () => {
    stubApi()
    renderPage('/supervisor?vista=produccion')

    const region = await screen.findByRole('region', { name: 'Turnos recientes' })
    const tarjetas = await within(region).findAllByRole('button', { name: /^Turno [ABC],/ })
    expect(tarjetas).toHaveLength(3)

    // la primera es el turno de ahora y las otras dos son anteriores a él
    const esperado = turnosRecientes()
    expect(tarjetas.map((t) => t.getAttribute('data-turno'))).toEqual(esperado.map((t) => t.turno))
    expect(within(tarjetas[0]).getByText('En curso')).toBeInTheDocument()
    expect(within(region).getAllByText('En curso')).toHaveLength(1)
    // el stub devuelve el mismo informe a los tres: 42 piezas y 1 control no conforme en cada uno
    expect(await within(region).findAllByText('42')).toHaveLength(3)
    expect(within(region).getAllByText('No conformes')).toHaveLength(3)
    vi.unstubAllGlobals()
  })

  it('pulsar un turno anterior lo abre en el informe de abajo, con su día', async () => {
    stubApi()
    const user = userEvent.setup()
    renderPage('/supervisor?vista=produccion')

    const region = await screen.findByRole('region', { name: 'Turnos recientes' })
    const [, anterior] = turnosRecientes()
    await user.click(await within(region).findByRole('button', { name: new RegExp(`^Turno ${anterior.turno},`) }))

    expect(screen.getByLabelText('Turno')).toHaveValue(anterior.turno)
    expect(screen.getByLabelText('Fecha')).toHaveValue(anterior.fecha)
    expect(
      within(region).getByRole('button', { name: new RegExp(`^Turno ${anterior.turno},`) }),
    ).toHaveAttribute('aria-pressed', 'true')
    vi.unstubAllGlobals()
  })

  it('Calidad resume los controles de hoy y deja filtrar los que fallaron', async () => {
    const user = userEvent.setup()
    stubConRutas({
      '/quality/records': {
        success: true,
        records: [
          control('c1', 'approved', 'PERF-LAR'),
          control('c2', 'approved', 'MON-1'),
          control('c3', 'rejected', 'PIN-1'),
          control('c4', 'approved', 'PRE-1'),
        ],
      },
    })
    renderPage('/supervisor?vista=calidad')

    const resumen = await screen.findByLabelText('Resumen de calidad de hoy')
    expect(within(resumen).getByText('Controles hoy').closest('article')).toHaveTextContent('4')
    expect(within(resumen).getByText('Conformes').closest('article')).toHaveTextContent('75')
    expect(within(resumen).getByText('No conformes hoy').closest('article')).toHaveTextContent('Revisar')

    await user.click(screen.getByRole('button', { name: 'Con fallos (1)' }))
    expect(screen.getByText('PIN-1')).toBeInTheDocument()
    expect(screen.queryByText('PERF-LAR')).not.toBeInTheDocument()
    vi.unstubAllGlobals()
  })

  it('Calidad sin fallos hoy lo dice y no pide revisar nada', async () => {
    stubConRutas({ '/quality/records': { success: true, records: [control('c1', 'approved')] } })
    renderPage('/supervisor?vista=calidad')

    const resumen = await screen.findByLabelText('Resumen de calidad de hoy')
    expect(within(resumen).getByText('No conformes hoy').closest('article')).toHaveTextContent('Ninguno')
    vi.unstubAllGlobals()
  })

  it('Incidencias: lo pendiente va primero y lo ya resuelto no ofrece "Resolver"', async () => {
    const user = userEvent.setup()
    stubConRutas({
      '/api/v1/incidencias': {
        success: true,
        incidencias: [
          { ...incidenciaDemo, id: 'I1', descripcion: 'Atasco pendiente' },
          { ...incidenciaDemo, id: 'I2', descripcion: 'Fuga ya arreglada', estado: 'resuelta' },
        ],
      },
    })
    renderPage('/supervisor?vista=paradas')

    expect(await screen.findByText('Atasco pendiente')).toBeInTheDocument()
    expect(screen.queryByText('Fuga ya arreglada')).not.toBeInTheDocument()
    expect(screen.getAllByRole('button', { name: /^resolver$/i })).toHaveLength(1)

    await user.click(screen.getByRole('button', { name: 'Resueltas (1)' }))
    expect(screen.getByText('Fuga ya arreglada')).toBeInTheDocument()
    expect(screen.queryByText('Atasco pendiente')).not.toBeInTheDocument()
    expect(screen.queryByRole('button', { name: /^resolver$/i })).not.toBeInTheDocument()
    expect(screen.getByText('Resuelta')).toBeInTheDocument()
    vi.unstubAllGlobals()
  })

  it('Incidencias: sin pendientes lo dice y manda a las resueltas', async () => {
    stubConRutas({
      '/api/v1/incidencias': {
        success: true,
        incidencias: [{ ...incidenciaDemo, id: 'I2', estado: 'resuelta' }],
      },
    })
    renderPage('/supervisor?vista=paradas')

    expect(await screen.findByText(/No hay incidencias pendientes/)).toBeInTheDocument()
    vi.unstubAllGlobals()
  })
})

describe('Paradas con hora de inicio, de fin y duración (T-194)', () => {
  const parada = (extra: object) => ({
    origen: 'parada',
    puesto: 'PERF-LAR',
    motivo: 'avería',
    descripcion: '',
    inicio: '2026-12-17T08:12:00Z',
    fin: '2026-12-17T09:05:00Z',
    minutos: 53,
    abierta: false,
    ...extra,
  })

  it('cada parada dice cuánto duró y de qué hora a qué hora', async () => {
    stubConRutas({
      '/supervisor/paradas': {
        periodo: 'semana',
        total: 2,
        paradas: [
          parada({ puesto: 'PIN-1', motivo: 'limpieza', inicio: '2026-12-17T09:30:00Z', fin: null, minutos: 20, abierta: true }),
          parada({}),
        ],
      },
    })
    renderPage('/supervisor?vista=paradas')

    const region = await screen.findByRole('region', { name: 'Paradas una a una' })
    // cerrada: duración en horas y minutos, y hora de inicio - hora de fin (horario de planta)
    expect(await within(region).findByText('53 min')).toBeInTheDocument()
    expect(within(region).getByText('09:12 – 10:05')).toBeInTheDocument()
    // abierta: dice que sigue parada y no inventa la hora de fin
    expect(within(region).getByText('10:30 – en curso')).toBeInTheDocument()
    expect(within(region).getByText('lleva parado')).toBeInTheDocument()
    vi.unstubAllGlobals()
  })

  it('una duración de más de una hora se lee en horas y minutos', async () => {
    stubConRutas({
      '/supervisor/paradas': {
        periodo: 'semana',
        total: 1,
        paradas: [parada({ minutos: 135, inicio: '2026-12-17T07:00:00Z', fin: '2026-12-17T09:15:00Z' })],
      },
    })
    renderPage('/supervisor?vista=paradas')

    expect(await screen.findByText('2 h 15 min')).toBeInTheDocument()
    expect(screen.getByText('08:00 – 10:15')).toBeInTheDocument()
    vi.unstubAllGlobals()
  })

  it('la incidencia resuelta enseña su duración en grande y su tramo', async () => {
    const user = userEvent.setup()
    stubConRutas({
      '/api/v1/incidencias': {
        success: true,
        incidencias: [
          {
            ...incidenciaDemo,
            estado: 'resuelta',
            tiempo_parada_min: 90,
            created_at: '2026-12-17T07:00:00Z',
          },
        ],
      },
    })
    renderPage('/supervisor?vista=paradas')

    await user.click(await screen.findByRole('button', { name: 'Resueltas (1)' }))
    expect(screen.getByText('1 h 30 min')).toBeInTheDocument()
    expect(screen.getByText(/08:00 – 09:30/)).toBeInTheDocument()
    vi.unstubAllGlobals()
  })
})

describe('Órdenes: pestañas, buscador y filas con avance (T-194)', () => {
  const orden = (id: string, numero: string, estado: string, cliente: string) => ({
    id, numero, estado, cliente, fecha_entrega: '2026-12-24T00:00:00Z', workstation_id: null,
  })
  const ordenes = [
    orden('a', 'OP-A', 'active', 'Ferretería del Este'),
    orden('b', 'OP-B', 'active', 'Almacenes Rodrigo'),
    orden('c', 'OP-C', 'completed', 'Logística y Montajes'),
    orden('d', 'OP-D', 'draft', 'Metálicas del Sur'),
  ]
  // El panel de turno ya conoce el avance y el plazo de las órdenes en curso
  const turnoConOrdenes = {
    ...turnoBody,
    ordenes: [
      {
        numero: 'OP-B', producto: 'Bastidor 1.100 × 3.000', cliente: 'Almacenes Rodrigo', puesto: 'PRE-1',
        piezas: 305, objetivo: 580, entrega: '2026-12-24T00:00:00Z', horas_faltan: 6.7, horas_quedan: 9.2,
        estado: 'en_riesgo',
      },
    ],
  }

  it('abre en "En curso", con el avance y el plazo, y deja las completadas en su pestaña', async () => {
    const user = userEvent.setup()
    stubConRutas({ '/api/v1/orders': ordenes }, { turno: turnoConOrdenes })
    renderPage('/supervisor?vista=ordenes')

    const gestion = (await screen.findByText('Gestión de órdenes')).closest('div')!.parentElement!
    expect(await within(gestion).findByText('OP-A')).toBeInTheDocument()
    expect(within(gestion).queryByText('OP-C')).not.toBeInTheDocument() // completada: otra pestaña
    expect(within(gestion).queryByText('OP-D')).not.toBeInTheDocument()
    // la que está en curso con seguimiento enseña producto, puesto, avance y estado
    expect(within(gestion).getByText(/Bastidor 1\.100 × 3\.000 · PRE-1/)).toBeInTheDocument()
    expect(within(gestion).getByRole('progressbar', { name: 'Avance de OP-B' })).toHaveAttribute('aria-valuenow', '53')
    expect(within(gestion).getByText('En riesgo')).toBeInTheDocument()
    // y va delante de la que no tiene seguimiento
    const numeros = within(gestion).getAllByText(/^OP-[A-D]$/).map((e) => e.textContent)
    expect(numeros).toEqual(['OP-B', 'OP-A'])

    await user.click(within(gestion).getByRole('button', { name: 'Completadas (1)' }))
    expect(within(gestion).getByText('OP-C')).toBeInTheDocument()
    expect(within(gestion).queryByText('OP-A')).not.toBeInTheDocument()
    vi.unstubAllGlobals()
  })

  it('el buscador encuentra por cliente sin importar tildes y dice cuando no hay nada', async () => {
    const user = userEvent.setup()
    stubConRutas({ '/api/v1/orders': ordenes }, { turno: turnoConOrdenes })
    renderPage('/supervisor?vista=ordenes')

    await screen.findByText('OP-A')
    await user.type(screen.getByRole('searchbox', { name: 'Buscar órdenes' }), 'ferreteria')
    expect(screen.getByText('OP-A')).toBeInTheDocument()
    expect(screen.queryByText('OP-B')).not.toBeInTheDocument()

    await user.clear(screen.getByRole('searchbox', { name: 'Buscar órdenes' }))
    await user.type(screen.getByRole('searchbox', { name: 'Buscar órdenes' }), 'zzzz')
    expect(screen.getByText(/Ninguna orden encaja/)).toBeInTheDocument()
    vi.unstubAllGlobals()
  })

  it('cancelar una orden pide confirmación y, si no se confirma, no hace nada', async () => {
    const user = userEvent.setup()
    const peticiones: string[] = []
    stubConRutas({ '/api/v1/orders': ordenes }, { turno: turnoConOrdenes })
    const base = globalThis.fetch as unknown as (u: string, i?: RequestInit) => Promise<unknown>
    vi.stubGlobal('fetch', vi.fn((u: string, i?: RequestInit) => {
      if (i?.method && i.method !== 'GET') peticiones.push(`${i.method} ${u}`)
      return base(u, i)
    }))
    const confirmar = vi.spyOn(window, 'confirm').mockReturnValue(false)
    renderPage('/supervisor?vista=ordenes')

    await screen.findByText('OP-A')
    await user.click(screen.getAllByRole('button', { name: 'Cancelar' })[0])
    expect(confirmar).toHaveBeenCalledWith(expect.stringContaining('¿Cancelar la orden'))
    expect(peticiones).toEqual([])
    confirmar.mockRestore()
    vi.unstubAllGlobals()
  })
})
