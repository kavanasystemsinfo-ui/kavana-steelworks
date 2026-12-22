import { useEffect } from 'react'
import type { EstadoControl } from '../lib/useQualityReminders'

export interface ControlPlan {
  id: string
  name: string
  tipo: string
  tool_id: string | null
  nominal_value: number | string | null
  tolerance_plus: number | string | null
  tolerance_minus: number | string | null
  is_critical: boolean
}

export type Mediciones = Record<string, number | boolean | string>

const num = (v: number | string) => Number(v).toLocaleString('es-ES', { maximumFractionDigits: 3 })

/** «Nominal 80 ±0,5 mm» sin los ceros que arrastra la base de datos. */
function textoNominal(c: ControlPlan): string | null {
  if (c.nominal_value == null) return null
  const mas = num(c.tolerance_plus ?? 0)
  const menos = num(c.tolerance_minus ?? 0)
  return `${num(c.nominal_value)} ${mas === menos ? `±${mas}` : `+${mas} / -${menos}`}`
}

/** Acceso al autocontrol: una sola fila en el panel, con su estado a la vista. */
export function BotonAutocontrol({
  estado,
  ultimo,
  onAbrir,
}: {
  estado: EstadoControl
  ultimo: string | null
  onAbrir: () => void
}) {
  const pendiente = estado === 'pendiente'
  const detalle = ultimo
    ? `Último a las ${new Date(ultimo).toLocaleTimeString('es-ES', { hour: '2-digit', minute: '2-digit' })}${pendiente ? ' · toca otro' : ''}`
    : pendiente
      ? 'Sin registrar en este turno'
      : 'Medir y registrar'

  return (
    <button
      type="button"
      onClick={onAbrir}
      aria-haspopup="dialog"
      data-tour-step="op-calidad"
      className={`flex w-full min-h-[72px] items-center gap-3 rounded-2xl border border-t-4 bg-p-tarjeta px-5 py-3 text-left hover:border-p-plan ${
        pendiente ? 'border-kavana-orange' : 'border-p-borde border-t-p-gris'
      }`}
    >
      <span className="flex-1">
        <span className="block text-lg font-bold">Autocontrol de calidad</span>
        <span className={`block text-sm ${pendiente ? 'font-semibold text-kavana-orange' : 'text-p-texto2'}`}>
          {detalle}
        </span>
      </span>
      <span aria-hidden="true" className="text-2xl text-p-texto2">›</span>
    </button>
  )
}

/** Ventana del autocontrol: dos columnas para verlo entero sin bajar. */
export function VentanaAutocontrol({
  modelo,
  controles,
  mediciones,
  onMedir,
  onRegistrar,
  onCerrar,
}: {
  modelo: string
  controles: ControlPlan[]
  mediciones: Mediciones
  onMedir: (nombre: string, valor: number | boolean | string) => void
  onRegistrar: (e: React.FormEvent) => void
  onCerrar: () => void
}) {
  useEffect(() => {
    const alPulsar = (e: KeyboardEvent) => e.key === 'Escape' && onCerrar()
    window.addEventListener('keydown', alPulsar)
    return () => window.removeEventListener('keydown', alPulsar)
  }, [onCerrar])

  return (
    <div className="fixed inset-0 z-[70] flex items-center justify-center bg-black/60 p-4">
      <form
        onSubmit={onRegistrar}
        role="dialog"
        aria-modal="true"
        aria-label="Autocontrol de calidad"
        className="flex max-h-full w-full max-w-3xl flex-col rounded-2xl border border-p-borde bg-p-tarjeta"
      >
        <div className="flex items-start justify-between gap-3 border-b border-p-borde px-6 py-4">
          <div>
            <h2 className="text-xl font-bold">Autocontrol de calidad</h2>
            <p className="text-sm text-p-texto2">{modelo}</p>
          </div>
          <button
            type="button"
            onClick={onCerrar}
            aria-label="Cerrar autocontrol"
            className="min-h-[48px] min-w-[48px] rounded-xl border border-p-borde text-lg hover:border-p-plan"
          >
            ✕
          </button>
        </div>

        <div className="grid gap-x-5 gap-y-4 overflow-y-auto px-6 py-4 sm:grid-cols-2">
          {controles.map((c) => {
            const nominal = textoNominal(c)
            const valor = mediciones[c.name]
            return (
              <div key={c.id} className="space-y-1">
                <div className="flex items-baseline justify-between gap-2">
                  <label htmlFor={`qc-${c.id}`} className="text-sm font-semibold">
                    {c.name}
                    {c.is_critical && <span className="text-kavana-orange"> *</span>}
                  </label>
                  {c.tool_id && <span className="text-xs text-p-texto2">{c.tool_id}</span>}
                </div>
                {c.tipo === 'numeric' ? (
                  <input
                    id={`qc-${c.id}`}
                    type="number"
                    step="any"
                    value={(valor as string | number | undefined) ?? ''}
                    onChange={(e) => onMedir(c.name, e.target.value === '' ? '' : Number(e.target.value))}
                    placeholder="Medida"
                    className="mono-data w-full min-h-[48px] rounded-xl border border-p-borde bg-p-fondo px-3 text-lg outline-none focus:border-kavana-orange"
                  />
                ) : (
                  <div className="grid grid-cols-2 gap-2">
                    <button
                      type="button"
                      aria-label={`Aprobar ${c.name}`}
                      aria-pressed={valor === true}
                      onClick={() => onMedir(c.name, true)}
                      className={`min-h-[48px] rounded-xl border font-bold ${
                        valor === true ? 'border-kavana-ok bg-kavana-ok text-black' : 'border-p-borde hover:border-kavana-ok'
                      }`}
                    >
                      OK
                    </button>
                    <button
                      type="button"
                      aria-label={`Rechazar ${c.name}`}
                      aria-pressed={valor === false}
                      onClick={() => onMedir(c.name, false)}
                      className={`min-h-[48px] rounded-xl border font-bold ${
                        valor === false ? 'border-kavana-danger bg-kavana-danger text-white' : 'border-p-borde hover:border-kavana-danger'
                      }`}
                    >
                      NO
                    </button>
                  </div>
                )}
                {c.tipo === 'numeric' && nominal && <p className="text-xs text-p-texto2">Nominal {nominal}</p>}
              </div>
            )
          })}
        </div>

        <div className="border-t border-p-borde px-6 py-4">
          <button
            type="submit"
            className="w-full min-h-[56px] rounded-xl bg-kavana-orange text-lg font-extrabold text-white hover:opacity-90"
          >
            Registrar autocontrol
          </button>
        </div>
      </form>
    </div>
  )
}
