// Pattern 3, Form (auth). The first screen shows the product itself, not a slogan: a still of
// the ranked queue stands beside the form. It enters once on load and then stays put.

import { useRef, useState, type FormEvent } from 'react'
import { Navigate } from 'react-router-dom'
import { ArrowRight, Droplets, Eye, EyeOff, LoaderCircle } from 'lucide-react'
import gsap from 'gsap'
import { useGSAP } from '@gsap/react'
import { useAuth } from '@/auth/AuthContext'
import type { Role } from '@/api/types'
import { roleLabel } from '@/lib/labels'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { cn } from '@/lib/utils'

const USERS: { username: string; role: Role }[] = [
  { username: 'coordinator', role: 'coordinator' },
  { username: 'crew_lead', role: 'crew_lead' },
  { username: 'analyst', role: 'analyst' },
  { username: 'admin', role: 'admin' },
]

// A still of the real queue, from the starter data.
const PREVIEW = [
  { rank: 1, name: 'Mohammadpur Beribadh', note: 'Suspected physical loss', score: 78.7, tone: 'bg-emerald-400' },
  { rank: 2, name: 'Mirpur-10 Block A', note: 'Loss on top of higher demand', score: 78.4, tone: 'bg-emerald-400' },
  { rank: 3, name: 'Dhanmondi Rd 27 West', note: 'Report-driven suspicion', score: 8.5, tone: 'bg-rose-400' },
]

export function Login() {
  const { user, signIn } = useAuth()
  const [username, setUsername] = useState('coordinator')
  const [password, setPassword] = useState('')
  const [show, setShow] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)
  const [shake, setShake] = useState(0)
  const root = useRef<HTMLDivElement>(null)

  // One entrance, on load: the name first, then what to do. Skipped under reduced motion.
  useGSAP(
    () => {
      const mm = gsap.matchMedia()
      mm.add('(prefers-reduced-motion: no-preference)', () => {
        const ease = 'power3.out'
        gsap.from('[data-brand] > *', { y: 16, opacity: 0, duration: 0.7, stagger: 0.08, ease })
        gsap.from('[data-row]', { y: 18, opacity: 0, duration: 0.6, stagger: 0.09, delay: 0.25, ease })
        gsap.from('[data-meter]', { scaleX: 0, transformOrigin: 'left', duration: 0.9, stagger: 0.09, delay: 0.5, ease })
        gsap.from('[data-form] > *', { y: 12, opacity: 0, duration: 0.52, stagger: 0.06, delay: 0.15, ease })
      })
      return () => mm.revert()
    },
    { scope: root },
  )

  if (user) return <Navigate to="/" replace />

  const submit = async (event: FormEvent) => {
    event.preventDefault()
    if (!password) {
      setError('Enter your password.')
      setShake((n) => n + 1)
      return
    }
    setBusy(true)
    setError(null)
    try {
      await signIn(username.trim(), password)
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : 'Sign-in failed. Try again.')
      setShake((n) => n + 1)
    } finally {
      setBusy(false)
    }
  }

  return (
    <div ref={root} className="grid min-h-dvh w-full lg:grid-cols-[1.1fr_1fr]">
      {/* Brand panel: a band on phones, half the screen on desktop. */}
      <aside className="relative isolate overflow-hidden bg-ink px-6 py-8 text-white lg:flex lg:flex-col lg:justify-between lg:px-14 lg:py-12">
        <div
          aria-hidden
          className="absolute inset-0 -z-10"
          style={{
            background:
              'radial-gradient(40rem 26rem at 12% 0%, oklch(0.5 0.13 230 / 0.55), transparent 65%), radial-gradient(34rem 24rem at 100% 100%, oklch(0.55 0.11 195 / 0.4), transparent 60%)',
          }}
        />
        <svg aria-hidden className="absolute inset-0 -z-10 size-full opacity-[0.07]">
          <defs>
            <pattern id="grid" width="40" height="40" patternUnits="userSpaceOnUse">
              <path d="M40 0H0V40" fill="none" stroke="white" strokeWidth="1" />
            </pattern>
          </defs>
          <rect width="100%" height="100%" fill="url(#grid)" />
        </svg>

        <div data-brand className="space-y-3 lg:space-y-5">
          <div className="flex items-center gap-2.5">
            <span className="grid size-9 place-items-center rounded-xl bg-white/10 ring-1 ring-white/20">
              <Droplets className="size-5" aria-hidden />
            </span>
            <span className="text-sm font-medium tracking-wide text-white/80">Leak Prioritization</span>
          </div>
          <h1 className="max-w-md text-2xl font-semibold tracking-tight text-balance lg:text-4xl lg:leading-[1.1]">
            Know which leak to send the crew to first.
          </h1>
          <p className="hidden max-w-sm text-white/70 lg:block">Ranked, explained, and honest about what it does not know.</p>
        </div>

        <ul className="mt-10 hidden max-w-md space-y-2.5 lg:block" aria-label="Preview of the priority queue">
          {PREVIEW.map((row) => (
            <li key={row.rank} data-row className="flex items-center gap-3 rounded-xl bg-white/[0.07] px-4 py-3 ring-1 ring-white/10 backdrop-blur-sm">
              <span className="grid size-7 shrink-0 place-items-center rounded-lg bg-white/10 text-sm font-semibold tabular-nums">{row.rank}</span>
              <span className="min-w-0 flex-1">
                <span className="flex items-baseline justify-between gap-2">
                  <span className="truncate text-sm font-medium">{row.name}</span>
                  <span className="text-sm tabular-nums text-white/70">{row.score.toFixed(1)}</span>
                </span>
                <span className="mt-0.5 block truncate text-xs text-white/60">{row.note}</span>
                <span className="mt-2 block h-1 overflow-hidden rounded-full bg-white/10">
                  <span data-meter className={cn('block h-full rounded-full', row.tone)} style={{ width: `${Math.max(6, row.score)}%` }} />
                </span>
              </span>
            </li>
          ))}
        </ul>
      </aside>

      <main className="flex items-center justify-center px-5 py-10 lg:px-10">
        <form onSubmit={submit} noValidate data-form className="w-full max-w-sm space-y-6">
          <div>
            <h2 className="text-2xl font-semibold tracking-tight">Sign in</h2>
            <p className="mt-1 text-sm text-muted-foreground">Choose a role, then enter its password.</p>
          </div>

          <div role="group" aria-label="Role" className="grid grid-cols-2 gap-2">
            {USERS.map((option) => {
              const active = username === option.username
              return (
                <button
                  key={option.username}
                  type="button"
                  aria-pressed={active}
                  onClick={() => {
                    setUsername(option.username)
                    setError(null)
                  }}
                  className={cn(
                    'min-h-11 rounded-lg border px-3 py-2 text-left text-sm transition-[background-color,border-color,color,transform,box-shadow] duration-150 ease-ui active:scale-[.985]',
                    active
                      ? 'border-primary bg-accent font-medium text-accent-foreground shadow-card'
                      : 'bg-card text-muted-foreground hover:border-input hover:text-foreground [@media(hover:hover)]:hover:-translate-y-px',
                  )}
                >
                  {roleLabel(option.role)}
                </button>
              )
            })}
          </div>

          <div className="space-y-1.5">
            <Label htmlFor="username">Username</Label>
            <Input id="username" autoComplete="username" value={username} onChange={(e) => setUsername(e.target.value)} className="h-11" />
          </div>

          <div className="space-y-1.5">
            <Label htmlFor="password">Password</Label>
            <div key={shake} className={cn('relative', shake > 0 && 'shake')}>
              <Input
                id="password"
                type={show ? 'text' : 'password'}
                autoComplete="current-password"
                value={password}
                onChange={(e) => {
                  setPassword(e.target.value)
                  if (error) setError(null) // the message clears as soon as they start fixing it
                }}
                aria-invalid={Boolean(error)}
                aria-describedby={error ? 'login-error' : undefined}
                className="h-11 pr-11"
              />
              <button
                type="button"
                onClick={() => setShow(!show)}
                aria-label={show ? 'Hide password' : 'Show password'}
                aria-pressed={show}
                className="absolute inset-y-0 right-0 grid w-11 place-items-center rounded-r-md text-muted-foreground transition-colors duration-150 hover:text-foreground"
              >
                {show ? <EyeOff className="size-4" aria-hidden /> : <Eye className="size-4" aria-hidden />}
              </button>
            </div>
            {error && (
              <p id="login-error" role="alert" className="enter-drop text-sm text-risk">
                {error}
              </p>
            )}
          </div>

          <Button type="submit" className="group h-11 w-full text-base" aria-busy={busy}>
            {busy ? (
              <>
                <LoaderCircle className="animate-spin" aria-hidden /> Signing in
              </>
            ) : (
              <>
                Sign in <ArrowRight className="transition-transform duration-150 ease-ui group-hover:translate-x-[3px]" aria-hidden />
              </>
            )}
          </Button>
        </form>
      </main>
    </div>
  )
}
