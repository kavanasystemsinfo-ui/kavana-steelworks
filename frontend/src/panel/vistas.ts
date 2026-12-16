/** Secciones del panel del supervisor, una por lo que quiere saber en ese momento. */
export type Vista = 'vivo' | 'produccion' | 'calidad' | 'paradas' | 'ordenes' | 'estadisticas'

export const VISTAS: { valor: Vista; texto: string }[] = [
  { valor: 'vivo', texto: 'En vivo' },
  { valor: 'produccion', texto: 'Producción' },
  { valor: 'calidad', texto: 'Calidad' },
  { valor: 'paradas', texto: 'Paradas' },
  { valor: 'ordenes', texto: 'Órdenes' },
  { valor: 'estadisticas', texto: 'Estadísticas' },
]

/** Sección pedida en la URL (?vista=...); cualquier otro valor cae en En vivo. */
export function vistaDeUrl(valor: string | null): Vista {
  return VISTAS.some((v) => v.valor === valor) ? (valor as Vista) : 'vivo'
}
