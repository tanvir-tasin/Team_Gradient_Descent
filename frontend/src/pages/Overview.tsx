// Pattern 4, Dashboard / Overview: a fixed glance at how the system and the queue stand.
// Five headline numbers, three small panels, and links out. Charts over time live in Grafana.

import type { ReactNode } from 'react'
import { Link } from 'react-router-dom'
import { ArrowUpRight } from 'lucide-react'
import { useCases, useHealth, useQueue, useRejections } from '@/api/hooks'
import { humanise } from '@/lib/labels'
import { ErrorNote } from '@/components/bits'
import { Skeleton } from '@/components/ui/skeleton'
import { cn } from '@/lib/utils'

type Tone = 'ok' | 'warn' | 'risk' | 'plain'
const DOT: Record<Tone, string> = { ok: 'bg-ok', warn: 'bg-warn', risk: 'bg-risk', plain: 'bg-input' }
const TEXT: Record<Tone, string> = { ok: 'text-ok', warn: 'text-warn', risk: 'text-risk', plain: 'text-foreground' }

const toneOf = (status: string): Tone =>
  ({ ok: 'ok', live: 'ok', primary: 'ok', degraded: 'warn', stale: 'warn', fallback: 'risk', down: 'risk', offline: 'risk', unavailable: 'risk' })[status] as Tone ?? 'plain'

function Tile({ label, value, tone, to, wide }: { label: string; value: ReactNode; tone: Tone; to?: string; wide?: boolean }) {
  const body = (
    <>
      <span className="flex items-center gap-1.5 text-xs text-muted-foreground">
        <span className={cn('size-2 rounded-full', DOT[tone])} aria-hidden />
        {label}
      </span>
      <span className={cn('mt-1 block text-2xl font-semibold tracking-tight tabular-nums', TEXT[tone])}>{value}</span>
    </>
  )
  return to ? (
    <Link to={to} className={cn('surface lift block px-4 py-3', wide && 'col-span-2 md:col-span-1')}>
      {body}
    </Link>
  ) : (
    <div className="surface px-4 py-3">{body}</div>
  )
}

function Panel({ title, children, aside }: { title: string; children: ReactNode; aside?: ReactNode }) {
  return (
    <section className="surface overflow-hidden">
      <header className="flex items-center justify-between gap-2 border-b bg-muted/50 px-4 py-2">
        <h2 className="text-sm font-semibold">{title}</h2>
        {aside}
      </header>
      {children}
    </section>
  )
}

function StatusRow({ name, status, note }: { name: string; status: string; note?: string }) {
  const tone = toneOf(status)
  return (
    <li className="flex min-h-11 items-center justify-between gap-3 px-4 py-2 text-sm">
      <span className="min-w-0 truncate">{name}</span>
      <span className="flex shrink-0 items-center gap-2 text-muted-foreground">
        {note}
        <span className={cn('inline-flex items-center gap-1.5 font-medium', TEXT[tone])}>
          <span className={cn('size-2 rounded-full', DOT[tone])} aria-hidden />
          {humanise(status)}
        </span>
      </span>
    </li>
  )
}

const ROLE_NAMES: Record<string, string> = {
  temporal: 'Flow readings role',
  hydraulic: 'Pressure and work-order role',
  citizen: 'Citizen reports role',
  impact: 'Impact role',
}
const BANDS = [
  ['high', 'High', 'bg-ok'],
  ['medium', 'Medium', 'bg-warn'],
  ['low', 'Low', 'bg-risk'],
] as const
const external = 'link-draw inline-flex items-center gap-1 font-medium text-primary'

export function Overview() {
  const health = useHealth()
  const queue = useQueue()
  const cases = useCases()
  const rejections = useRejections()

  if (health.error) return <ErrorNote error={health.error} retry={health.refetch} />
  if (!health.data || !queue.data) return <Skeleton className="h-72 w-full" />

  const h = health.data
  const items = queue.data.items
  const review = items.filter((i) => i.review_required).length
  const degraded = items.filter((i) => i.degraded).length
  const open = (cases.data ?? []).filter((c) => c.is_open).length
  const active = items.filter((i) => i.assessment !== 'normal').length
  // Grafana and Prometheus run beside the app on their own ports.
  const host = window.location.hostname

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <h1 className="text-2xl font-semibold tracking-tight">Overview</h1>
          <p className="text-sm text-muted-foreground">How the system and the queue stand right now.</p>
        </div>
        <p className="flex flex-wrap gap-x-4 gap-y-1 text-sm">
          <a href={`http://${host}:3001`} target="_blank" rel="noreferrer" className={external}>
            Open Grafana <ArrowUpRight className="size-4" aria-hidden />
          </a>
          <a href={`http://${host}:9090/alerts`} target="_blank" rel="noreferrer" className={external}>
            Alerts <ArrowUpRight className="size-4" aria-hidden />
          </a>
        </p>
      </div>

      <div className="grid grid-cols-2 gap-3 md:grid-cols-5">
        <Tile label="System" value={humanise(h.status === 'ok' ? 'normal' : h.status)} tone={toneOf(h.status)} />
        <Tile label="Ranker" value={humanise(queue.data.ranker)} tone={toneOf(queue.data.ranker)} />
        <Tile label="Unusual patterns" value={active} tone={active ? 'warn' : 'ok'} to="/" />
        <Tile label="Need review" value={review} tone={review ? 'risk' : 'ok'} to="/" />
        <Tile label="Open cases" value={open} tone="plain" to="/cases" wide />
      </div>

      <div className="grid gap-4 lg:grid-cols-3">
        <Panel title="Services and roles">
          <ul className="divide-y">
            <StatusRow name="Database" status={h.components.database?.status ?? 'unknown'} />
            <StatusRow name="Intelligence service" status={h.components.intelligence?.status ?? 'unknown'} />
            <StatusRow name="Data ingest" status={h.ingest?.status ?? 'unknown'} />
            {Object.entries(ROLE_NAMES).map(([role, name]) => (
              <StatusRow key={role} name={name} status={h.roles?.[role] ?? 'unknown'} />
            ))}
          </ul>
        </Panel>

        <Panel title="Queue by confidence" aside={<span className="text-xs text-muted-foreground">{items.length} DMAs</span>}>
          <div className="space-y-4 px-4 py-4">
            <div className="flex h-3 overflow-hidden rounded-full bg-muted" role="img" aria-label="Queue by confidence band">
              {BANDS.map(([band, , colour]) => {
                const count = items.filter((i) => i.confidence_band === band).length
                return count ? <span key={band} className={cn('bar-grow h-full', colour)} style={{ width: `${(count / items.length) * 100}%` }} /> : null
              })}
            </div>
            <ul className="space-y-2 text-sm">
              {BANDS.map(([band, label, colour]) => (
                <li key={band} className="flex items-center justify-between">
                  <span className="flex items-center gap-2">
                    <span className={cn('size-2.5 rounded-full', colour)} aria-hidden /> {label} confidence
                  </span>
                  <span className="font-medium tabular-nums">{items.filter((i) => i.confidence_band === band).length}</span>
                </li>
              ))}
              <li className="flex items-center justify-between border-t pt-2">
                <span>On degraded data</span>
                <span className="font-medium tabular-nums">{degraded}</span>
              </li>
              <li className="flex items-center justify-between">
                <Link to="/data" className="link-draw text-primary">
                  Rejected rows
                </Link>
                <span className="font-medium tabular-nums">{rejections.data?.length ?? '—'}</span>
              </li>
            </ul>
          </div>
        </Panel>

        <Panel title="Pressure sensors" aside={<span className="text-xs text-muted-foreground">{h.feeds?.length ?? 0} of {items.length} DMAs</span>}>
          <ul className="divide-y">
            {(h.feeds ?? []).map((feed) => (
              <StatusRow
                key={feed.sensor_id}
                name={feed.dma_id}
                status={feed.feed_status}
                note={feed.feed_status !== 'live' && feed.age_minutes !== null ? `${feed.age_minutes} min` : undefined}
              />
            ))}
            {(h.feeds ?? []).length === 0 && <li className="px-4 py-6 text-center text-sm text-muted-foreground">No sensors reporting</li>}
          </ul>
        </Panel>
      </div>
    </div>
  )
}
