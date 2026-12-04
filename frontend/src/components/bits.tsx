import type { ReactNode } from 'react'
import { AlertTriangle, ChevronRight, CircleAlert, Info } from 'lucide-react'
import type { Band } from '@/api/types'
import { bandLabel, statusLabel } from '@/lib/labels'
import { cn } from '@/lib/utils'

const BAND: Record<Band, string> = {
  high: 'bg-ok-soft text-ok',
  medium: 'bg-warn-soft text-warn',
  low: 'bg-risk-soft text-risk',
}

const pill = 'inline-flex items-center gap-1 rounded-full px-2 py-0.5 text-xs font-medium whitespace-nowrap'

/** Colour always travels with a word, so the band reads without colour vision. */
export function BandBadge({ band, value }: { band: Band; value?: number }) {
  return (
    <span className={cn(pill, BAND[band])} title={`${bandLabel(band)} confidence`}>
      {bandLabel(band)}
      {value !== undefined ? ` · ${value.toFixed(2)}` : ''}
      <span className="sr-only"> confidence</span>
    </span>
  )
}

/** Supporting detail stays one tap away instead of filling the screen. */
export function Disclosure({ title, aside, children }: { title: string; aside?: ReactNode; children: ReactNode }) {
  return (
    <details className="group rounded-md border">
      <summary className="flex min-h-11 cursor-pointer list-none items-center justify-between gap-2 px-3 py-2 text-sm font-medium [&::-webkit-details-marker]:hidden">
        <span className="flex items-center gap-1.5">
          <ChevronRight className="size-4 text-muted-foreground transition-transform group-open:rotate-90" aria-hidden />
          {title}
        </span>
        {aside}
      </summary>
      <div className="border-t px-3 py-3">{children}</div>
    </details>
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
  return <span className={cn(pill, STATUS_TONE[status] ?? 'bg-secondary')}>{statusLabel(status)}</span>
}

export function Notice({ tone = 'info', children }: { tone?: 'info' | 'warn' | 'risk'; children: ReactNode }) {
  const Icon = tone === 'info' ? Info : AlertTriangle
  const style = { info: 'border-border bg-muted', warn: 'border-warn/30 bg-warn-soft', risk: 'border-risk/30 bg-risk-soft' }[tone]
  return (
    <div role={tone === 'info' ? 'status' : 'alert'} className={cn('flex gap-2 rounded-md border px-3 py-2 text-sm', style)}>
      <Icon className="mt-0.5 size-4 shrink-0" aria-hidden />
      <div className="min-w-0">{children}</div>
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

export function Section({ title, children, aside }: { title: string; children: ReactNode; aside?: ReactNode }) {
  return (
    <section className="space-y-2">
      <div className="flex items-baseline justify-between gap-2">
        <h3 className="text-sm font-semibold">{title}</h3>
        {aside}
      </div>
      {children}
    </section>
  )
}

export function Pager({ page, pages, onPage }: { page: number; pages: number; onPage: (page: number) => void }) {
  const button = 'rounded-md border px-3 py-1.5 text-sm disabled:text-muted-foreground disabled:opacity-60'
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
