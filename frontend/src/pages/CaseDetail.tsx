// Pattern 2, Detail / Record: one case. Where it stands, who holds it, and its full history.

import { useMemo, useState, type ReactNode } from 'react'
import { Link, useParams } from 'react-router-dom'
import {
  ArrowDownUp, ArrowRight, Ban, Check, CircleCheck, Download, History, Info, Lock, MapPin, MessageSquare, Play, Plus, ShieldAlert, ShieldCheck,
  TriangleAlert, UserCheck, Wrench,
} from 'lucide-react'
import { useQuery } from '@tanstack/react-query'
import { download, get } from '@/api/client'
import { useCase, useCases, useQueue } from '@/api/hooks'
import type { Case, CaseEvent, QueueItem } from '@/api/types'
import { assessmentLabel, humanise, localTime, nextStepLabel, statusLabel } from '@/lib/labels'
import { BandBadge, ConfidenceRing, Empty, ErrorNote, Notice, ReviewBadge, Segmented, StatusBadge } from '@/components/bits'
import { Metric, RecordNav, Section } from '@/components/record'
import { CaseActions } from '@/components/CaseActions'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Card } from '@/components/ui/card'
import { Tooltip, TooltipContent, TooltipTrigger } from '@/components/ui/tooltip'
import { Skeleton } from '@/components/ui/skeleton'
import { cn } from '@/lib/utils'

interface Chain {
  valid: boolean
  events: number
  broken_at_seq?: number
}

const PATH = ['new', 'assigned', 'acknowledged', 'in_progress', 'resolved', 'closed'] as const
const ICON: Record<string, typeof Plus> = {
  created: Plus, assign: UserCheck, reassigned: UserCheck, acknowledge: Check, start: Play, resolve: CircleCheck, close: Lock,
  escalate: TriangleAlert, false_positive: Ban, closed_by_work_order_update: Wrench,
}
const TONE: Record<string, string> = {
  escalate: 'bg-risk-soft text-risk', false_positive: 'bg-secondary text-muted-foreground', resolve: 'bg-ok-soft text-ok',
  close: 'bg-ok-soft text-ok', closed_by_work_order_update: 'bg-ok-soft text-ok',
}

/** The workflow as a line of steps, with the current one marked. */
function Progress({ status }: { status: string }) {
  const offPath = !PATH.includes(status as (typeof PATH)[number])
  const reached = offPath ? (status === 'escalated' ? 3 : PATH.length - 1) : PATH.indexOf(status as (typeof PATH)[number])
  return (
    <ol className="flex items-start" aria-label="Progress">
      {PATH.map((step, index) => {
        const done = index < reached || (index === reached && status.startsWith('closed'))
        const current = index === reached && !offPath && !status.startsWith('closed')
        return (
          <li key={step} className="relative flex min-w-0 flex-1 flex-col items-center gap-1.5 text-center" aria-current={current ? 'step' : undefined}>
            {index > 0 && (
              <span className="absolute top-3 right-1/2 h-0.5 w-full -translate-y-1/2 bg-muted" aria-hidden>
                <span className={cn('block h-full origin-left bg-primary transition-transform duration-500 ease-enter', index <= reached ? 'scale-x-100' : 'scale-x-0')} />
              </span>
            )}
            <span
              className={cn(
                'relative z-10 grid size-6 place-items-center rounded-full border-2 text-[11px] font-semibold transition-colors duration-300',
                done ? 'border-primary bg-primary text-primary-foreground' : current ? 'border-primary bg-card text-primary ring-4 ring-accent' : 'border-input bg-card text-muted-foreground',
              )}
            >
              {done ? <Check className="size-3.5" aria-hidden /> : index + 1}
            </span>
            <span className={cn('hidden text-xs sm:block', current ? 'font-medium' : 'text-muted-foreground')}>{statusLabel(step)}</span>
          </li>
        )
      })}
    </ol>
  )
}

const DETAIL_KEYS = ['crew_id', 'assignee_role', 'reason_code', 'resolution_code', 'work_order_id'] as const
const changedStatus = (event: CaseEvent) => Boolean(event.to_status) && event.to_status !== event.from_status

function TimelineItem({ event, last }: { event: CaseEvent; last: boolean }) {
  const Icon = ICON[event.event_type] ?? MessageSquare
  const facts = DETAIL_KEYS.filter((key) => event.details[key]).map((key) => `${humanise(key)}: ${humanise(String(event.details[key]))}`)
  return (
    <li className="enter-fade relative flex gap-3 pb-5 last:pb-0">
      {!last && <span className="absolute top-8 bottom-0 left-4 w-px bg-border" aria-hidden />}
      <span className={cn('relative z-10 grid size-8 shrink-0 place-items-center rounded-full', TONE[event.event_type] ?? 'bg-accent text-accent-foreground')}>
        <Icon className="size-4" aria-hidden />
      </span>
      <div className="min-w-0 flex-1 pt-0.5">
        <p className="flex flex-wrap items-baseline justify-between gap-x-3 text-sm">
          <span className="font-medium">
            {humanise(event.event_type)}
            {changedStatus(event) && <span className="font-normal text-muted-foreground"> → {statusLabel(event.to_status!)}</span>}
          </span>
          <span className="text-xs text-muted-foreground">{localTime(event.occurred_as_of)}</span>
        </p>
        <p className="flex flex-wrap items-center gap-x-2 text-xs text-muted-foreground">
          <span>
            {event.actor} · {humanise(event.actor_role).toLowerCase()}
          </span>
          <Tooltip>
            <TooltipTrigger asChild>
              <span tabIndex={0} className="rounded bg-muted px-1.5 py-0.5 font-mono text-[11px] outline-none focus-visible:ring-2 focus-visible:ring-ring">
                #{event.seq} · {event.hash.slice(0, 8)}
              </span>
            </TooltipTrigger>
            <TooltipContent>Event {event.seq} in the audit chain. Its hash covers this event and the one before it.</TooltipContent>
          </Tooltip>
        </p>
        {facts.length > 0 && (
          <ul className="mt-1.5 flex flex-wrap gap-1.5">
            {facts.map((fact) => (
              <li key={fact} className="rounded-full border bg-card px-2 py-0.5 text-xs text-muted-foreground">
                {fact}
              </li>
            ))}
          </ul>
        )}
        {event.note && <p className="mt-1.5 rounded-lg bg-muted/60 px-3 py-2 text-sm break-words">{event.note}</p>}
      </div>
    </li>
  )
}

/** How long between two moments, in the largest unit that fits. */
function span(from: string | null | undefined, to: string | null | undefined) {
  if (!from || !to) return '—'
  const minutes = Math.max(0, Math.round((Date.parse(to) - Date.parse(from)) / 60000))
  if (minutes < 60) return `${minutes} min`
  const hours = Math.floor(minutes / 60)
  return hours < 48 ? `${hours} h` : `${Math.floor(hours / 24)} d`
}

interface Opened {
  rank?: number
  priority_score?: number
  confidence_band?: string
}

/** The DMA as it stands now, next to how it stood when the case was opened. */
function DmaNow({ record, item }: { record: Case; item?: QueueItem }) {
  const opened = record.opened_context as Opened
  if (!item) return <Skeleton className="h-24 w-full" />
  const moved = opened.rank !== undefined && opened.rank !== item.rank
  return (
    <div className="space-y-3">
      <div className="flex items-center gap-3">
        <ConfidenceRing band={item.confidence_band} value={item.confidence} size={56} />
        <div className="min-w-0 space-y-1">
          <p className="truncate font-medium">{item.dma_name}</p>
          <p className="text-sm text-muted-foreground">{assessmentLabel(item.assessment)}</p>
          <div className="flex flex-wrap gap-1.5">
            <BandBadge band={item.confidence_band} />
            {item.review_required && <ReviewBadge />}
          </div>
        </div>
      </div>
      <dl className="grid grid-cols-2 gap-2 text-sm">
        <div className="rounded-xl border px-3 py-2">
          <dt className="text-xs text-muted-foreground">Rank</dt>
          <dd className="mt-0.5 flex items-center gap-1.5 font-semibold tabular-nums">
            {moved && (
              <>
                <span className="font-normal text-muted-foreground">#{opened.rank}</span>
                <ArrowRight className="size-3.5 text-muted-foreground" aria-label="now" />
              </>
            )}
            #{item.rank}
          </dd>
        </div>
        <div className="rounded-xl border px-3 py-2">
          <dt className="text-xs text-muted-foreground">Priority</dt>
          <dd className="mt-0.5 flex items-center gap-1.5 font-semibold tabular-nums">
            {opened.priority_score !== undefined && opened.priority_score !== item.priority_score && (
              <>
                <span className="font-normal text-muted-foreground">{opened.priority_score}</span>
                <ArrowRight className="size-3.5 text-muted-foreground" aria-label="now" />
              </>
            )}
            {item.priority_score.toFixed(1)}
          </dd>
        </div>
      </dl>
      <Button asChild variant="outline" size="sm" className="w-full">
        <Link to={`/dma/${item.dma_id}`}>Open the DMA record</Link>
      </Button>
    </div>
  )
}

function Row({ label, children }: { label: string; children: ReactNode }) {
  return (
    <div className="flex items-baseline justify-between gap-4 border-b py-2 text-sm last:border-b-0">
      <dt className="shrink-0 text-muted-foreground">{label}</dt>
      <dd className="min-w-0 text-right font-medium break-words">{children}</dd>
    </div>
  )
}

type Show = 'all' | 'changes' | 'notes'

export function CaseDetail() {
  const { caseId = '' } = useParams()
  const { data, isLoading, error, refetch } = useCase(caseId)
  const queue = useQueue()
  const cases = useCases()
  const [exportError, setExportError] = useState<unknown>(null)
  const [show, setShow] = useState<Show>('all')
  const [newestFirst, setNewestFirst] = useState(true)
  const chain = useQuery({
    queryKey: ['chain', caseId, data?.version],
    queryFn: () => get<Chain>(`/api/v1/cases/${caseId}/audit/verify`),
    enabled: Boolean(data),
  })
  const ordered = useMemo(() => [...(cases.data ?? [])].sort((a, b) => a.id - b.id), [cases.data])
  const at = ordered.findIndex((entry) => String(entry.id) === caseId)
  const neighbour = (entry?: Case) => entry && { to: `/cases/${entry.id}`, label: `${entry.case_ref} · ${statusLabel(entry.status)}` }
  const nav = <RecordNav back={{ to: '/cases', label: 'Cases' }} position={at + 1} total={ordered.length} previous={neighbour(ordered[at - 1])} next={neighbour(ordered[at + 1])} />

  if (isLoading) {
    return (
      <div className="space-y-4" aria-busy>
        {nav}
        <Skeleton className="h-44 w-full rounded-xl" />
        <div className="grid gap-4 lg:grid-cols-3">
          <Skeleton className="h-72 rounded-xl lg:col-span-2" />
          <Skeleton className="h-72 rounded-xl" />
        </div>
      </div>
    )
  }
  if (error || !data) {
    return (
      <div className="space-y-4">
        {nav}
        <ErrorNote error={error} retry={refetch} />
      </div>
    )
  }
  const item = queue.data?.items.find((i) => i.dma_id === data.dma_id)
  const opened = data.opened_context as Opened
  const events = data.events ?? []
  const counts = { all: events.length, changes: events.filter(changedStatus).length, notes: events.filter((e) => !changedStatus(e)).length }
  const shown = events.filter((e) => show === 'all' || (show === 'changes') === changedStatus(e))
  const listed = newestFirst ? [...shown].reverse() : shown
  const ended = data.is_open ? queue.data?.as_of : events.at(-1)?.occurred_as_of
  const save = (format: 'csv' | 'json') =>
    download(`/api/v1/cases/${data.id}/audit/export?format=${format}`, `${data.case_ref}-audit.${format}`).catch(setExportError)

  return (
    <div className="space-y-4">
      {nav}

      <Card className="gap-5 p-4 md:p-5">
        <div className="flex flex-col gap-4 lg:flex-row lg:items-center lg:justify-between">
          <div className="min-w-0 space-y-1.5">
            <p className="flex flex-wrap items-center gap-2 text-sm text-muted-foreground">
              {data.case_ref}
              <StatusBadge status={data.status} />
              {data.status === 'escalated' && <Badge variant="destructive">Needs a decision</Badge>}
            </p>
            <h1 className="text-xl font-semibold tracking-tight md:text-2xl">{data.title}</h1>
            <p className="flex items-center gap-1.5 text-sm text-muted-foreground">
              <MapPin className="size-3.5" aria-hidden />
              <Link to={`/dma/${data.dma_id}`} className="link-draw text-primary">
                {data.dma_id}
              </Link>
              · opened {localTime(data.opened_as_of)}
            </p>
          </div>
          <dl className="grid grid-cols-3 divide-x border-t pt-3 lg:shrink-0 lg:border-t-0 lg:pt-0">
            <Metric label={data.is_open ? 'Open for' : 'Took'}>{span(data.opened_as_of, ended)}</Metric>
            <Metric label="Events">{events.length}</Metric>
            <Metric label="Rank now">{item ? `#${item.rank}` : '—'}</Metric>
          </dl>
        </div>
        <Progress status={data.status} />
        {data.is_open && (
          <div className="flex flex-wrap items-center justify-between gap-3 border-t pt-4">
            <p className="text-sm text-muted-foreground">
              Next step: <span className="font-medium text-foreground">{nextStepLabel(data.next_step)}</span>
            </p>
            <CaseActions record={data} reviewRequired={Boolean(item?.review_required)} />
          </div>
        )}
      </Card>

      {data.status === 'escalated' && <Notice tone="risk">Escalated. A coordinator has to decide what happens next.</Notice>}
      {!data.is_open && (
        <Notice>
          Closed{data.closure_reason ? `: ${humanise(data.closure_reason).toLowerCase()}` : ''}. The history below can no longer change.
        </Notice>
      )}

      <div className="grid gap-4 lg:grid-cols-3 lg:items-start">
        <Section
          title="History"
          icon={History}
          className="lg:col-span-2"
          aside={
            <div className="flex flex-wrap items-center gap-2">
              {chain.data &&
                (chain.data.valid ? (
                  <Tooltip>
                    <TooltipTrigger asChild>
                      <span tabIndex={0} className="inline-flex items-center gap-1.5 rounded-full bg-ok-soft px-2 py-0.5 text-xs font-medium text-ok outline-none focus-visible:ring-2 focus-visible:ring-ring">
                        <ShieldCheck className="size-3.5" aria-hidden /> Verified
                      </span>
                    </TooltipTrigger>
                    <TooltipContent>Every event's hash was recomputed and matches.</TooltipContent>
                  </Tooltip>
                ) : (
                  <span className="inline-flex items-center gap-1.5 rounded-full bg-risk-soft px-2 py-0.5 text-xs font-medium text-risk">
                    <ShieldAlert className="size-3.5" aria-hidden /> Altered at event {chain.data.broken_at_seq}
                  </span>
                ))}
              <Button variant="outline" size="sm" onClick={() => save('csv')}>
                <Download aria-hidden /> CSV
              </Button>
              <Button variant="outline" size="sm" onClick={() => save('json')}>
                <Download aria-hidden /> JSON
              </Button>
            </div>
          }
        >
          <div className="flex flex-wrap items-center justify-between gap-2">
            <Segmented
              label="Show"
              value={show}
              onChange={setShow}
              options={[
                { value: 'all', label: `All ${counts.all}` },
                { value: 'changes', label: `Status ${counts.changes}` },
                { value: 'notes', label: `Notes ${counts.notes}` },
              ]}
            />
            <Button variant="ghost" size="sm" onClick={() => setNewestFirst(!newestFirst)}>
              <ArrowDownUp aria-hidden /> {newestFirst ? 'Newest first' : 'Oldest first'}
            </Button>
          </div>
          {exportError !== null && <ErrorNote error={exportError} />}
          {listed.length === 0 ? (
            <Empty title={events.length === 0 ? 'No events yet' : 'Nothing of this kind yet'} />
          ) : (
            <ol className="pt-1">
              {listed.map((event, index) => (
                <TimelineItem key={event.seq} event={event} last={index === listed.length - 1} />
              ))}
            </ol>
          )}
        </Section>

        <div className="min-w-0 space-y-4">
          <Section title="The DMA now" icon={MapPin}>
            <DmaNow record={data} item={item} />
          </Section>
          <Section title="Details" icon={Info}>
            <dl>
              <Row label="Owner">{data.owner}</Row>
              <Row label="Sent to">{data.sent_to ? humanise(data.sent_to) : 'Not assigned yet'}</Row>
              <Row label="Crew">{data.assigned_crew_id ?? '—'}</Row>
              <Row label="Work order">{data.work_order_id ?? '—'}</Row>
              <Row label="Rank when opened">{opened.rank ? `#${opened.rank} · priority ${opened.priority_score}` : 'Seeded from starter data'}</Row>
              {opened.confidence_band && <Row label="Confidence when opened">{humanise(opened.confidence_band)}</Row>}
              {data.closure_reason && <Row label="Closure reason">{humanise(data.closure_reason)}</Row>}
            </dl>
          </Section>
        </div>
      </div>
    </div>
  )
}
