import type { TourStep } from '../components/Tour'
import type { Role } from './roles'

type Acciones = {
  /** Va a otra ruta (por ejemplo, '/supervisor?vista=paradas'). */
  ir: (ruta: string) => void
}

const A = (nombre: string) => `[data-tour-step="${nombre}"]`

/** Recorrido con el que se abre cada rol la primera vez. */
export const TOUR_INICIAL: Record<Role, string> = {
  operator: 'operario-puesto',
  supervisor: 'vivo',
  materials: 'materias',
  admin: 'admin',
}

/** Recorrido del operario según la pantalla en la que está (lo dice la URL: ?ws=puesto&order=orden). */
export function tourDelOperario(params: URLSearchParams): string {
  if (!params.get('ws')) return 'operario-puesto'
  if (!params.get('order')) return 'operario-cola'
  return 'operario-bobina'
}

/** Recorrido de cada sección del panel del supervisor. */
export const TOUR_DE_VISTA: Record<string, string> = {
  vivo: 'vivo',
  produccion: 'produccion',
  calidad: 'calidad',
  paradas: 'paradas',
  ordenes: 'ordenes',
  estadisticas: 'estadisticas',
}

/**
 * Los recorridos de Steelworks: uno por rol y, en el supervisor, uno por pestaña
 * encadenados. Las anclas son los `data-tour-step` de las pantallas, los `aria-label`
 * de sus secciones y algún id que ya existía.
 */
export function crearTours({ ir }: Acciones): Record<string, TourStep[]> {
  const vista = (v: string) => () => ir(`/supervisor?vista=${v}`)
  return {
    'operario-puesto': [
      {
        id: 'op-guia',
        anchor: A('op-guia'),
        title: 'Tres pasos y a producir',
        content:
          'El operario trabaja en tres pantallas sencillas: elegir el puesto, elegir la orden y vincular la bobina.\nEs una pantalla con pocos botones y muy grandes, para usarla de pie junto a la máquina.',
      },
      {
        id: 'op-puestos',
        anchor: A('op-puestos'),
        title: 'Elige tu puesto',
        content:
          'Cada tarjeta es una máquina de la planta. Pulsa la tuya para pasar a la cola de órdenes.\nCuando quieras la ayuda de la siguiente pantalla, pulsa «Tour» arriba.',
      },
    ],
    'operario-cola': [
      {
        id: 'op-cola',
        anchor: A('op-cola'),
        title: 'La cola de órdenes',
        content: 'Las órdenes pendientes de este puesto, con su número, su estado y su cliente. Pulsa la que vas a fabricar.',
      },
      {
        id: 'op-volver',
        anchor: A('op-volver'),
        title: '¿Te has equivocado de puesto?',
        content: 'Con este botón vuelves a la lista de puestos.\nCuando elijas orden, pulsa «Tour» arriba para ver la pantalla de trabajo.',
      },
    ],
    'operario-bobina': [
      {
        id: 'op-paso',
        anchor: A('op-paso'),
        title: 'Siempre sabes qué toca',
        content:
          'Arriba pone el paso actual: vincular bobina, producir piezas o, si hay una avería, máquina parada.',
      },
      {
        id: 'op-orden',
        anchor: [A('op-orden'), A('op-puesto')],
        title: 'Tu orden y tu puesto',
        content: 'Cambia de orden o de puesto desde aquí. Si no eliges ninguno, trabaja en el puesto por defecto.',
      },
      {
        id: 'op-ficha',
        anchor: '[aria-label="Orden en curso"]',
        title: 'La orden en curso',
        content: 'El cliente, el modelo, el material, el largo de pieza, el ritmo previsto y cuántas piezas lleva hechas, de un vistazo.',
      },
      {
        id: 'op-bobina',
        anchor: A('op-bobina'),
        title: 'Vincula la bobina',
        content:
          'Escanea la etiqueta o escribe el código de la bobina que montas en la máquina. Hasta entonces no se puede registrar producción.\nSi la bobina no está dada de alta, puedes registrarla a mano justo debajo.',
      },
      {
        id: 'op-disponibles',
        anchor: A('op-disponibles'),
        title: 'Las bobinas disponibles',
        content: 'Las bobinas que valen para esta orden. Toca una para vincularla sin escribir nada; las que ya están en tu puesto salen primero.',
      },
      {
        id: 'op-cerrar',
        anchor: A('op-cerrar'),
        title: 'Cerrar la jornada',
        content: 'Al acabar el turno se cierra desde aquí. Si te queda una bobina sin medir, te pide medirla antes de salir.',
      },
      {
        id: 'op-alertas',
        anchor: A('op-alertas'),
        title: 'Avisos de almacén',
        content: 'Las alertas de almacén llegan en tiempo real, sin tener que preguntar a nadie.',
      },
      {
        id: 'op-fin',
        title: 'Y después, a producir',
        content:
          'Con una orden y una bobina vinculada, esta pantalla pasa a «Producir piezas»: un teclado numérico para registrar lo fabricado y un botón para parar la máquina si hay una avería.\nPara ver otro rol, pulsa Salir arriba y elige Supervisor, Materias Primas o Admin: cada uno tiene su propio tour.',
      },
    ],

    vivo: [
      {
        id: 'sv-pestanas',
        anchor: '[aria-label="Vistas del panel"]',
        title: 'Una pestaña por pregunta',
        content:
          'En vivo: ¿qué pasa ahora?\nProducción: ¿cuánto se ha hecho en cada turno?\nCalidad: ¿qué ha salido mal?\nParadas: ¿qué se ha parado y por qué?\nÓrdenes: ¿llego a las entregas?\nEstadísticas: ¿vamos a mejor o a peor?',
        action: vista('vivo'),
      },
      {
        id: 'sv-kpis',
        anchor: A('sv-kpis'),
        title: 'Las cifras del turno',
        content:
          'Piezas buenas, eficiencia, tiempo parado y chatarra, cada una comparada con su plan u objetivo y con una etiqueta de color que dice cómo va.',
      },
      {
        id: 'sv-plan',
        anchor: '[aria-label="¿Llego al plan del turno?"]',
        title: '¿Llego al plan?',
        content: 'Las piezas buenas acumuladas frente al plan, con la previsión de cierre del turno.',
      },
      {
        id: 'sv-pendiente',
        anchor: '[aria-label="Pendiente de actuar"]',
        title: 'Lo que pide atención',
        content: 'Los avisos, ordenados por urgencia. Cada uno lleva un botón para ir directo a donde se resuelve.',
      },
      {
        id: 'sv-puestos',
        anchor: '[aria-label="Puestos ahora"]',
        title: 'Los puestos, ahora',
        content:
          'Una tarjeta por puesto con su estado y el avance de su orden. «Ver ficha» abre el detalle, con cada control de calidad marcado Conforme o No conforme. Con «Ver cotas» se ve lo que midió el operario.',
      },
      {
        id: 'sv-en-curso',
        anchor: '[aria-label="Órdenes en curso"]',
        title: 'Las órdenes en curso',
        content: 'Cuánto lleva hecho cada una y si llega a su entrega. Las que van tarde salen arriba.',
        siguiente: 'produccion',
      },
    ],
    produccion: [
      {
        id: 'sv-turnos',
        anchor: '[aria-label="Turnos recientes"]',
        title: 'El turno actual y los dos anteriores',
        content: 'Lo que hizo cada turno: piezas, material, chatarra, paradas y controles. Pulsa uno para abrir su informe; para otro día, cambia la fecha del informe.',
        action: vista('produccion'),
      },
      {
        id: 'sv-informe',
        anchor: '#informe',
        title: 'Informe de turno',
        content: 'El detalle del turno elegido, puesto por puesto. Se descarga en CSV o se imprime en PDF.',
        action: vista('produccion'),
        siguiente: 'calidad',
      },
    ],
    calidad: [
      {
        id: 'sv-calidad',
        anchor: A('sv-calidad'),
        title: 'Los autocontroles',
        content: 'Arriba, cuántos controles se han hecho hoy y cuántos han salido mal. Debajo, los últimos de los operarios con sus medidas; «Con fallos» deja solo los que no salieron conformes.',
        action: vista('calidad'),
      },
      {
        id: 'sv-trazabilidad',
        anchor: A('sv-trazabilidad'),
        title: 'Trazabilidad ISO 9001',
        content: 'Busca una orden por número, cliente, bobina u operario y ábrela: verás por qué puestos ha pasado, quién trabajó en cada uno, en qué turno y qué hizo.',
        action: vista('calidad&sub=trazabilidad'),
        siguiente: 'paradas',
      },
    ],
    paradas: [
      {
        id: 'sv-abiertas',
        anchor: '[aria-label="Paradas abiertas ahora"]',
        title: 'Lo que está parado ahora',
        content: 'Los puestos parados en este momento, con el motivo y el tiempo que llevan.',
        action: vista('paradas'),
      },
      {
        id: 'sv-paradas',
        anchor: '[aria-label="¿Por qué paramos?"]',
        title: 'Por qué se para la planta',
        content: 'El tiempo parado en el periodo, repartido por causa.',
        action: vista('paradas'),
      },
      {
        id: 'sv-lista-paradas',
        anchor: '[aria-label="Paradas una a una"]',
        title: 'Cada parada, con su hora',
        content: 'Cada parada con lo que duró en grande y de qué hora a qué hora. La más reciente va primero y la que sigue parada sale en rojo.',
        action: vista('paradas'),
      },
      {
        id: 'sv-incidencias',
        anchor: '#incidencias',
        title: 'Incidencias de planta',
        content: 'Las incidencias que reportan los operarios. Salen primero las pendientes, que son las que se pueden resolver; las ya resueltas están en su pestaña.',
        siguiente: 'ordenes',
      },
    ],
    ordenes: [
      {
        id: 'sv-entregas',
        anchor: '[aria-label="¿Qué entregas están en peligro?"]',
        title: 'Las entregas en peligro',
        content:
          'Lo que tardará cada orden, contando la cola de su puesto, frente a las horas de trabajo que quedan hasta su entrega. Primero las que van tarde. «En riesgo» quiere decir que va muy justa.',
        action: vista('ordenes'),
      },
      {
        id: 'sv-ordenes',
        anchor: '#ordenes',
        title: 'Gestión de órdenes',
        content: 'Las órdenes por estado: En curso, Borradores, Completadas y Canceladas. Busca por número, cliente, puesto, bobina u operario; cada una enseña su avance y su plazo, y con «Seguimiento» ves quién ha hecho qué. Desde aquí se crean, lanzan, completan o cancelan.',
        siguiente: 'estadisticas',
      },
    ],
    estadisticas: [
      {
        id: 'sv-oee',
        anchor: '[aria-label^="¿De dónde sale"]',
        title: '¿De dónde sale la eficiencia?',
        content:
          'Eficiencia = tiempo en marcha × velocidad × piezas buenas. La barra más corta frente a su objetivo es la que más resta.',
        action: vista('estadisticas'),
      },
      {
        id: 'sv-cuello',
        anchor: '[aria-label="¿Qué puesto frena la planta?"]',
        title: 'El cuello de botella',
        content: 'La eficiencia de cada puesto frente al objetivo. Pulsa uno para ver su ficha.',
        action: vista('estadisticas'),
      },
      {
        id: 'sv-material-uso',
        anchor: '[aria-label="¿Qué material se ha usado?"]',
        title: 'Material y merma',
        content: 'Los kilos y la merma de cada familia de material en las órdenes cerradas del periodo.',
        action: vista('estadisticas&sub=material'),
      },
      {
        id: 'sv-picos',
        anchor: '[aria-label="Picos acumulados"]',
        title: 'Los picos',
        content: 'Los restos de bobina que quedan por material. Los operarios los ven primero al elegir bobina, para gastarlos antes.',
        action: vista('estadisticas&sub=material'),
      },
      {
        id: 'sv-fin',
        title: 'Hasta aquí el supervisor',
        content:
          'Puedes repetir este recorrido en cada sección con el botón «Tour» de arriba.\nPara ver otro rol, pulsa Salir y elige Operario, Materias Primas o Admin.',
      },
    ],

    materias: [
      {
        id: 'mp-cab',
        anchor: A('mp-cab'),
        title: 'Recepción de material',
        content: 'Aquí entra la bobina que llega a la planta. Es el primer eslabón de la trazabilidad.',
      },
      {
        id: 'mp-form',
        anchor: A('mp-form'),
        title: 'Registrar una bobina',
        content:
          'Elige el material y apunta lote o etiqueta, peso, ancho, espesor y ubicación. La bobina queda registrada en el almacén.\nPara ver otro rol, pulsa Salir arriba y elige Operario, Supervisor o Admin.',
      },
    ],

    admin: [
      {
        id: 'ad-tabs',
        anchor: A('ad-tabs'),
        title: 'La configuración de la planta',
        content: 'Empresa, usuarios, secuencias, puestos, productos y roles: lo que se configura una vez y luego va solo.',
      },
      {
        id: 'ad-empresa',
        anchor: `${A('ad-tabs')} ~ *`,
        title: 'Empresa',
        content:
          'Nombre, color y nombre mostrado de la empresa, y el coste global de la mano de obra.\nEl interruptor «Mostrar costes en euros» decide si el panel del supervisor enseña euros o solo kilos y merma.',
      },
      {
        id: 'ad-fin',
        title: 'Lo demás, en sus pestañas',
        content:
          'Cada pestaña de arriba abre su configuración. Es una demo con datos ficticios: puedes mirar sin miedo.\nPara ver otro rol, pulsa Salir y elige Operario, Supervisor o Materias Primas.',
      },
    ],
  }
}
