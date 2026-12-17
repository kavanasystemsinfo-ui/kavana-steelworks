import { useState, useEffect } from 'react'
import { useNavigate } from 'react-router-dom'
import { api, getJwtPayload, ApiError } from '../lib/api'
import { HOME_BY_ROLE, type Role } from '../lib/roles'

const DEMO_ROLES = [
  { key: 'operator', label: 'Operario', description: 'Registra producción', icono: 'M12 4a4 4 0 1 0 0 8 4 4 0 0 0 0-8zM4 20c0-4 4-6 8-6s8 2 8 6' },
  { key: 'supervisor', label: 'Supervisor', description: 'Planta, OEE y paradas', icono: 'M5 20v-7M12 20V5M19 20v-10' },
  { key: 'materials', label: 'Materias Primas', description: 'Bobinas y stock', icono: 'M12 3l8 4.5v9L12 21l-8-4.5v-9L12 3zM12 12l8-4.5M12 12v9M12 12 4 7.5' },
  { key: 'admin', label: 'Admin', description: 'Puestos y catálogos', icono: 'M4 7h10M18 7h2M4 17h2M10 17h10M16 5a2 2 0 1 0 0 4 2 2 0 0 0 0-4zM8 15a2 2 0 1 0 0 4 2 2 0 0 0 0-4z' },
] as const

const VENTAJAS = [
  'Órdenes y puestos al momento',
  'Controles de calidad con cotas',
  'OEE y paradas explicadas',
]

function Icono({ d, className = 'h-4 w-4' }: { d: string; className?: string }) {
  return (
    <svg className={className} fill="none" stroke="currentColor" strokeWidth={1.8} strokeLinecap="round" strokeLinejoin="round" viewBox="0 0 24 24" aria-hidden="true">
      <path d={d} />
    </svg>
  )
}

type DemoRoleKey = typeof DEMO_ROLES[number]['key']

/**
 * Pantalla de entrada: formulario de cuenta siempre visible y, debajo, el acceso a la demo por rol.
 * En pantallas anchas lleva a la izquierda una columna que explica qué es el producto.
 */
export function LoginPage() {
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [error, setError] = useState('')
  const [demoLoggingIn, setDemoLoggingIn] = useState<string | null>(null)
  const navigate = useNavigate()

  const goHomeByRole = () => {
    const role = getJwtPayload()?.role as Role | undefined
    navigate(role && HOME_BY_ROLE[role] ? HOME_BY_ROLE[role] : '/operario', {
      replace: true,
    })
  }

  // Auto demo login from query param ?demo=<role>
  useEffect(() => {
    const params = new URLSearchParams(window.location.search)
    const demoRole = params.get('demo')
    if (demoRole && DEMO_ROLES.some(r => r.key === demoRole)) {
      handleDemoLogin(demoRole as DemoRoleKey)
      window.history.replaceState({}, document.title, window.location.pathname)
    }
  }, [])

  const handleDemoLogin = async (role: DemoRoleKey) => {
    setError('')
    setDemoLoggingIn(role)

    try {
      const data = await api.demoLogin(role)
      sessionStorage.setItem('kavana_token', data.access_token)
      goHomeByRole()
    } catch (err) {
      if (err instanceof ApiError) {
        if (err.status === 404) {
          setError('Acceso demo desactivado. Contacta con el administrador.')
        } else if (err.status === 400) {
          setError('Rol no permitido para demo.')
        } else if (err.status === 429) {
          setError('Demasiados intentos. Espera un momento.')
        } else {
          setError(err.message)
        }
      } else {
        setError(err instanceof Error ? err.message : 'Error de conexión')
      }
    } finally {
      setDemoLoggingIn(null)
    }
  }

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault()
    setError('')
    try {
      const data = await api.login(email, password)
      sessionStorage.setItem('kavana_token', data.access_token)
      goHomeByRole()
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Error de conexión')
    }
  }

  return (
    <div className="min-h-screen bg-kavana-dark flex items-center justify-center p-4">
      <div className="w-full max-w-sm lg:max-w-4xl grid lg:grid-cols-[1fr_1.05fr] bg-kavana-surface border border-kavana-border rounded-sm overflow-hidden">
        {/* Columna del producto */}
        <div className="p-6 lg:p-8 lg:border-r border-kavana-border lg:bg-kavana-dark/40 flex flex-col justify-between gap-8">
          <div>
            <div className="flex items-center gap-3 lg:mb-8">
              <img src="/kavana-logo.png" alt="" className="h-9 w-9" width={36} height={36} />
              <h1 className="label-industrial text-kavana-orange text-lg">KAVANA Steelworks</h1>
            </div>
            <div className="hidden lg:block">
              <p className="text-2xl font-medium leading-tight text-kavana-text">
                Toda la planta,
                <br />
                en una sola pantalla
              </p>
              <p className="mt-3 text-sm leading-relaxed text-kavana-text-dim">
                MES/MOM para fabricación metalúrgica: órdenes, calidad y paradas desde el puesto hasta el despacho.
              </p>
            </div>
          </div>
          <ul className="hidden lg:block space-y-3 text-sm text-kavana-text-dim">
            {VENTAJAS.map((v) => (
              <li key={v} className="flex items-center gap-3">
                <span className="h-1.5 w-1.5 rounded-full bg-kavana-orange" aria-hidden="true" />
                {v}
              </li>
            ))}
          </ul>
        </div>

        {/* Columna de acceso */}
        <div className="p-6 lg:p-8 space-y-5">
          <div className="flex items-center justify-between">
            <h2 className="text-base font-medium text-kavana-text">Acceder</h2>
            <span className="label-industrial text-[11px] px-2 py-1 border border-kavana-orange/60 text-kavana-orange rounded-sm">
              Proyecto demo
            </span>
          </div>

          {error && (
            <p role="alert" className="text-kavana-danger text-sm border border-kavana-danger/40 rounded-sm p-2">
              {error}
            </p>
          )}

          <form onSubmit={handleSubmit} className="space-y-3">
            <label className="block">
              <span className="label-industrial text-xs text-kavana-text-dim">Usuario</span>
              <input
                type="email"
                value={email}
                onChange={(e) => setEmail(e.target.value)}
                className="mt-1 w-full bg-kavana-dark border border-kavana-border rounded-sm px-3 py-2 min-h-[44px] text-kavana-text focus:border-kavana-orange outline-none"
                required
                autoComplete="username"
                placeholder="usuario@empresa.com"
              />
            </label>
            <label className="block">
              <span className="label-industrial text-xs text-kavana-text-dim">Contraseña</span>
              <input
                type="password"
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                className="mt-1 w-full bg-kavana-dark border border-kavana-border rounded-sm px-3 py-2 min-h-[44px] text-kavana-text focus:border-kavana-orange outline-none"
                required
                autoComplete="current-password"
                placeholder="••••••••"
              />
            </label>
            <button
              type="submit"
              className="w-full min-h-[48px] bg-kavana-orange text-black font-bold uppercase tracking-widest rounded-sm hover:opacity-90 transition-opacity"
            >
              Entrar
            </button>
          </form>

          <div className="flex items-center gap-3 text-xs text-kavana-text-dim">
            <div className="flex-1 border-t border-kavana-border" />
            <span>Probar la demo, sin registro</span>
            <div className="flex-1 border-t border-kavana-border" />
          </div>

          <div className="grid grid-cols-2 gap-2" role="group" aria-label="Roles de demo">
            {DEMO_ROLES.map(({ key, label, description, icono }) => (
              <button
                key={key}
                type="button"
                disabled={demoLoggingIn === key}
                onClick={() => handleDemoLogin(key)}
                className="text-left rounded-sm p-3 border transition-all active:scale-[0.99] bg-kavana-dark/50 border-kavana-border hover:bg-kavana-dark hover:border-kavana-orange text-kavana-text disabled:opacity-50 disabled:cursor-not-allowed"
                aria-busy={demoLoggingIn === key}
              >
                <span className="flex items-center gap-2 font-medium text-sm">
                  <Icono d={icono} className="h-4 w-4 text-kavana-orange shrink-0" />
                  {label}
                  {demoLoggingIn === key && (
                    <span className="ml-auto animate-spin h-4 w-4 border-2 border-kavana-orange border-t-transparent rounded-full" aria-hidden="true" />
                  )}
                </span>
                <span className="mt-1 block text-xs text-kavana-text-dim">{description}</span>
              </button>
            ))}
          </div>

          <p className="text-[11px] text-center text-kavana-text-dim">
            Datos simulados de una planta de estanterías metálicas
          </p>
        </div>
      </div>
    </div>
  )
}
