import { useId, useState, type ReactNode } from 'react'
import { AlertTriangle, ChevronRight, CircleAlert, Info } from 'lucide-react'
import type { Band } from '@/api/types'
import { bandLabel, statusLabel } from '@/lib/labels'
import { cn } from '@/lib/utils'

const BAND: Record<Band, string> = {
  high: 'bg-ok-soft text-ok',
  medium: 'bg-warn-soft text-warn',
  low: 'bg-risk-soft text-risk',
}
export const BAND_STROKE: Record<Band, string> = { high: 'var(--ok)', medium: 'var(--warn)', low: 'var(--risk)' }

const pill = 'inline-flex items-center gap-1 rounded-full px-2 py-0.5 text-xs font-medium whitespace-nowrap'

/** Colour always travels with a word, so the band reads without colour vision. */
export function BandBadge({ band, value }: { band: Band; value?: number }) {
  return (
    <span className={cn(pill, BAND[band])} title={`${bandLabel(band)} confidence`}>
      <span className="size-1.5 rounded-full bg-current" aria-hidden />
      {bandLabel(band)}
      {value !== undefined ? ` · ${value.toFixed(2)}` : ''}
      <span className="sr-only"> confidence</span>
    </span>
  )
}

export function ReviewBadge() {
  return (
    <span className={cn(pill, 'bg-risk-soft text-risk')}>
      <CircleAlert className="size-3" aria-hidden /> Review
    </span>
  )
}

export function DegradedBadge() {
  return (
    <span className={cn(pill, 'bg-warn-soft text-warn')}>
      <AlertTriangle className="size-3" aria-hidden /> Degraded
    </span>
  )
}

const STATUS_TONE: Record<string, string> = {
  new: 'bg-secondary text-secondary-foreground',
  assigned: 'bg-accent text-accent-foreground',
  acknowledged: 'bg-accent text-accent-foreground',
  in_progress: 'bg-accent text-accent-foreground',
  escalated: 'bg-risk-soft text-risk',
  resolved: 'bg-ok-soft text-ok',
  closed: 'bg-secondary text-muted-foreground',
  closed_false_positive: 'bg-secondary text-muted-foreground',
}

export function StatusBadge({ status }: { status: string }) {
  // Keyed on the status so a change fades in: feedback that the action landed.
  return (
    <span key={status} className={cn(pill, 'enter-fade', STATUS_TONE[status] ?? 'bg-secondary')}>
      {statusLabel(status)}
    </span>
  )
}

/** Confidence as a ring: the number in the middle, the band in its colour and its label. */
export function ConfidenceRing({ band, value, size = 64 }: { band: Band; value: number; size?: number }) {
  const radius = 26
  const length = 2 * Math.PI * radius
  return (
    <div className="relative shrink-0" style={{ width: size, height: size }} role="img" aria-label={`${bandLabel(band)} confidence, ${value.toFixed(2)}`}>
      <svg viewBox="0 0 64 64" className="size-full -rotate-90">
        <circle cx="32" cy="32" r={radius} fill="none" stroke="var(--muted)" strokeWidth="6" />
        <circle
          cx="32"
          cy="32"
          r={radius}
          fill="none"
          stroke={BAND_STROKE[band]}
          strokeWidth="6"
          strokeLinecap="round"
          strokeDasharray={length}
          strokeDashoffset={length * (1 - value)}
          style={{ transition: 'stroke-dashoffset 700ms var(--ease-enter), stroke 240ms var(--ease)' }}
        />
      </svg>
      <span className="absolute inset-0 grid place-items-center text-sm font-semibold tabular-nums">{value.toFixed(2)}</span>
    </div>
  )
}

export function Notice({ tone = 'info', children }: { tone?: 'info' | 'warn' | 'risk'; children: ReactNode }) {
  const Icon = tone === 'info' ? Info : AlertTriangle
  const style = { info: 'border-border bg-muted', warn: 'border-warn/25 bg-warn-soft', risk: 'border-risk/25 bg-risk-soft' }[tone]
  return (
    <div role={tone === 'info' ? 'status' : 'alert'} className={cn('enter-drop flex gap-2 rounded-lg border px-3 py-2 text-sm', style)}>
      <Icon className="mt-0.5 size-4 shrink-0" aria-hidden />
      <div className="min-w-0">{children}</div>
    </div>
  )
}

/** Supporting detail stays one tap away, and opens by sliding rather than jumping. */
export function Disclosure({ title, aside, children }: { title: string; aside?: ReactNode; children: ReactNode }) {
  const [open, setOpen] = useState(false)
  const id = useId()
  return (
    <div className="rounded-lg border bg-card">
      <button
        type="button"
        aria-expanded={open}
        aria-controls={id}
        onClick={() => setOpen(!open)}
        className="flex min-h-11 w-full items-center justify-between gap-2 rounded-lg px-3 py-2 text-left text-sm font-medium transition-colors duration-150 hover:bg-muted/60"
      >
        <span className="flex items-center gap-1.5">
          <ChevronRight className={cn('size-4 text-muted-foreground transition-transform duration-200 ease-ui', open && 'rotate-90')} aria-hidden />
          {title}
        </span>
        {aside}
      </button>
      <div id={id} className="reveal" data-open={open}>
        <div inert={!open}>
          <div className="border-t px-3 py-3">{children}</div>
        </div>
      </div>
    </div>
  )
}

/** Shown inside the frame it belongs to, so the page keeps its shape when there is nothing. */
export function Empty({ title, children }: { title: string; children?: ReactNode }) {
  return (
    <div className="px-4 py-10 text-center">
      <p className="text-sm font-medium">{title}</p>
      {children && <p className="mx-auto mt-1 max-w-sm text-sm text-muted-foreground">{children}</p>}
    </div>
  )
}

export function ErrorNote({ error, retry }: { error: unknown; retry?: () => void }) {
  const message = error instanceof Error ? error.message : 'Something went wrong on our side.'
  return (
    <Notice tone="risk">
      <p>{message}</p>
      {retry && (
        <button onClick={retry} className="mt-1 font-medium underline underline-offset-2">
          Try again
        </button>
      )}
    </Notice>
  )
}

export function Field({ label, children }: { label: string; children: ReactNode }) {
  return (
    <div className="min-w-0">
      <dt className="text-xs text-muted-foreground">{label}</dt>
      <dd className="mt-0.5 text-sm break-words">{children}</dd>
    </div>
  )
}

export function Pager({ page, pages, onPage }: { page: number; pages: number; onPage: (page: number) => void }) {
  const button =
    'rounded-md border bg-card px-3 py-1.5 text-sm transition-colors duration-150 hover:bg-muted disabled:text-muted-foreground disabled:opacity-60 disabled:hover:bg-card'
  return (
    <nav aria-label="Pagination" className="flex items-center justify-between gap-2 border-t px-3 py-2 text-sm">
      <span className="text-muted-foreground">
        Page {page} of {Math.max(1, pages)}
      </span>
      <div className="flex gap-2">
        <button className={button} disabled={page <= 1} onClick={() => onPage(page - 1)}>
          Previous
        </button>
        <button className={button} disabled={page >= pages} onClick={() => onPage(page + 1)}>
          Next
        </button>
      </div>
    </nav>
  )
}

/** A two- or three-way choice. The selected segment is filled; the others answer on hover. */
export function Segmented<T extends string>({
  label,
  value,
  onChange,
  options,
}: {
  label: string
  value: T
  onChange: (value: T) => void
  options: { value: T; label: ReactNode }[]
}) {
  return (
    <div role="group" aria-label={label} className="inline-flex rounded-lg border bg-card p-0.5 shadow-card">
      {options.map((option) => (
        <button
          key={option.value}
          type="button"
          aria-pressed={value === option.value}
          onClick={() => onChange(option.value)}
          className={cn(
            'flex items-center gap-1.5 rounded-md px-3 py-1.5 text-sm transition-[background-color,color,transform] duration-150 ease-ui active:scale-[.97]',
            value === option.value ? 'bg-ink font-medium text-white' : 'text-muted-foreground hover:bg-muted hover:text-foreground',
          )}
        >
          {option.label}
        </button>
      ))}
    </div>
  )
}
