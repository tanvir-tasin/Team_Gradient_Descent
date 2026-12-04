// Pattern 3, Form (auth): one centred card, one task.
// Colours are the team palette, used flat: mint ground, cream card, deep blue for ink and
// the action, sky blue for the waves. No gradients.

import { useRef, useState, type FormEvent } from 'react'
import { Navigate } from 'react-router-dom'
import { ArrowRight, Droplets, Eye, EyeOff, LoaderCircle } from 'lucide-react'
import gsap from 'gsap'
import { useGSAP } from '@gsap/react'
import { useAuth } from '@/auth/AuthContext'
import type { Role } from '@/api/types'
import { roleLabel } from '@/lib/labels'
import { cn } from '@/lib/utils'

const PALETTE = { deep: '#3368A0', sky: '#66A3BF', mint: '#C8DFDB', cream: '#F2EFE7', ink: '#1D3B5C', soft: '#4B6785' }

const USERS: { username: string; role: Role }[] = [
  { username: 'coordinator', role: 'coordinator' },
  { username: 'crew_lead', role: 'crew_lead' },
  { username: 'analyst', role: 'analyst' },
  { username: 'admin', role: 'admin' },
]

const field =
  'h-12 w-full rounded-xl border bg-white px-4 text-base outline-none transition-[border-color,box-shadow] duration-150 ' +
  'border-[#C8DFDB] text-[#1D3B5C] placeholder:text-[#4B6785]/60 focus:border-[#3368A0] focus:ring-[3px] focus:ring-[#66A3BF]/35'

export function Login() {
  const { user, signIn } = useAuth()
  const [username, setUsername] = useState('coordinator')
  const [password, setPassword] = useState('')
  const [show, setShow] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)
  const [shake, setShake] = useState(0)
  const root = useRef<HTMLDivElement>(null)

  // One entrance on load, then everything stands still. Skipped under reduced motion.
  useGSAP(
    () => {
      const mm = gsap.matchMedia()
      mm.add('(prefers-reduced-motion: no-preference)', () => {
        const ease = 'power3.out'
        gsap.from('[data-wave]', { yPercent: 60, duration: 1.1, stagger: 0.12, ease })
        gsap.from('[data-ring]', { scale: 0.6, opacity: 0, transformOrigin: 'center', duration: 1.2, stagger: 0.14, ease })
        gsap.from('[data-card]', { y: 20, opacity: 0, duration: 0.7, delay: 0.1, ease })
        gsap.from('[data-card] [data-step]', { y: 10, opacity: 0, duration: 0.5, stagger: 0.06, delay: 0.3, ease })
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
    <div
      ref={root}
      className="relative isolate flex min-h-dvh w-full items-center justify-center overflow-hidden px-4 py-10"
      style={{ background: PALETTE.mint, backgroundImage: 'none', color: PALETTE.ink }}
    >
      {/* Ripples behind the card: thin rings, as from one drop. */}
      <svg aria-hidden viewBox="0 0 800 800" className="pointer-events-none absolute top-1/2 left-1/2 -z-10 size-[150vmin] max-w-none -translate-x-1/2 -translate-y-1/2">
        {[150, 230, 310, 390].map((r, index) => (
          <circle key={r} data-ring cx="400" cy="400" r={r} fill="none" stroke={index % 2 ? PALETTE.sky : PALETTE.cream} strokeOpacity={index % 2 ? 0.45 : 0.9} strokeWidth="2" />
        ))}
      </svg>

      {/* The palette's own stacked bands, as flat waves along the bottom. */}
      <div aria-hidden className="pointer-events-none absolute inset-x-0 bottom-0 -z-10 h-[24vh] min-h-28">
        {/* A paler tint of the mint, so the cream card stays distinct where it overlaps. */}
        <svg data-wave viewBox="0 0 1440 240" preserveAspectRatio="none" className="absolute inset-0 size-full">
          <path fill="#DDEBE8" d="M0 80C240 20 480 20 720 80S1200 140 1440 80V240H0Z" />
        </svg>
        <svg data-wave viewBox="0 0 1440 240" preserveAspectRatio="none" className="absolute inset-0 size-full">
          <path fill={PALETTE.sky} d="M0 140C240 95 480 95 720 140S1200 185 1440 140V240H0Z" />
        </svg>
        <svg data-wave viewBox="0 0 1440 240" preserveAspectRatio="none" className="absolute inset-0 size-full">
          <path fill={PALETTE.deep} d="M0 195C240 165 480 165 720 195S1200 225 1440 195V240H0Z" />
        </svg>
      </div>

      <main className="w-full max-w-[26rem]">
        <form
          onSubmit={submit}
          noValidate
          data-card
          className="rounded-3xl px-6 py-8 sm:px-9 sm:py-10"
          style={{ background: PALETTE.cream, boxShadow: '0 1px 2px rgb(29 59 92 / 0.06), 0 24px 48px -20px rgb(29 59 92 / 0.28)' }}
        >
          <div data-step className="flex flex-col items-center text-center">
            <span className="grid size-14 place-items-center rounded-2xl text-white" style={{ background: PALETTE.deep }}>
              <Droplets className="size-7" aria-hidden />
            </span>
            <h1 className="mt-4 text-2xl font-semibold tracking-tight">Leak Prioritization</h1>
            <p className="mt-1 text-sm" style={{ color: PALETTE.soft }}>
              Sign in to the command platform
            </p>
          </div>

          <div data-step role="group" aria-label="Role" className="mt-7 grid grid-cols-2 gap-2">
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
                    'min-h-11 rounded-xl border px-3 py-2 text-sm font-medium transition-[background-color,border-color,color,transform] duration-150 ease-ui active:scale-[.985]',
                    active
                      ? 'border-[#3368A0] bg-[#3368A0] text-white'
                      : 'border-[#C8DFDB] bg-white text-[#4B6785] hover:border-[#66A3BF] hover:text-[#1D3B5C] [@media(hover:hover)]:hover:-translate-y-px',
                  )}
                >
                  {roleLabel(option.role)}
                </button>
              )
            })}
          </div>

          <div data-step className="mt-5 space-y-1.5">
            <label htmlFor="username" className="text-sm font-medium">
              Username
            </label>
            <input id="username" autoComplete="username" value={username} onChange={(e) => setUsername(e.target.value)} className={field} />
          </div>

          <div data-step className="mt-4 space-y-1.5">
            <label htmlFor="password" className="text-sm font-medium">
              Password
            </label>
            <div key={shake} className={cn('relative', shake > 0 && 'shake')}>
              <input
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
                className={cn(field, 'pr-12', error && 'border-[#B3261E] focus:border-[#B3261E] focus:ring-[#B3261E]/20')}
              />
              <button
                type="button"
                onClick={() => setShow(!show)}
                aria-label={show ? 'Hide password' : 'Show password'}
                aria-pressed={show}
                className="absolute inset-y-0 right-0 grid w-12 place-items-center rounded-r-xl text-[#4B6785] transition-colors duration-150 hover:text-[#1D3B5C]"
              >
                {show ? <EyeOff className="size-5" aria-hidden /> : <Eye className="size-5" aria-hidden />}
              </button>
            </div>
            {error && (
              <p id="login-error" role="alert" className="enter-drop text-sm text-[#B3261E]">
                {error}
              </p>
            )}
          </div>

          {/* The action sits in the middle of the card. */}
          <div data-step className="mt-8 flex justify-center">
            <button
              type="submit"
              aria-busy={busy}
              className="group inline-flex h-12 min-w-48 items-center justify-center gap-2 rounded-full bg-[#3368A0] px-8 text-base font-medium text-white transition-[transform,background-color,box-shadow] duration-150 ease-ui hover:bg-[#2A5786] active:translate-y-px active:scale-[.985] active:duration-[90ms] [@media(hover:hover)]:hover:-translate-y-px"
              style={{ boxShadow: '0 10px 20px -10px rgb(51 104 160 / 0.7)' }}
            >
              {busy ? (
                <>
                  <LoaderCircle className="size-5 animate-spin" aria-hidden /> Signing in
                </>
              ) : (
                <>
                  Sign in <ArrowRight className="size-5 transition-transform duration-150 ease-ui group-hover:translate-x-[3px]" aria-hidden />
                </>
              )}
            </button>
          </div>
        </form>
      </main>
    </div>
  )
}
