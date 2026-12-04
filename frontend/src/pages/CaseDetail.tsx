// Pattern 2, Detail / Record: one case. Where it stands, who holds it, and its full history.

import { useState } from 'react'
import { Link, useParams } from 'react-router-dom'
import {
  Ban, Check, CircleCheck, Download, Lock, MessageSquare, Play, Plus, ShieldAlert, ShieldCheck, TriangleAlert, UserCheck, Wrench,
} from 'lucide-react'
import { useQuery } from '@tanstack/react-query'
import { download, get } from '@/api/client'
import { useCase, useQueue } from '@/api/hooks'
import type { CaseEvent } from '@/api/types'
import { humanise, localTime, nextStepLabel, statusLabel } from '@/lib/labels'
import { Empty, ErrorNote, Field, StatusBadge } from '@/components/bits'
import { CaseActions } from '@/components/CaseActions'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Card, CardAction, CardContent, CardHeader, CardTitle } from '@/components/ui/card'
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

function TimelineItem({ event, last }: { event: CaseEvent; last: boolean }) {
  const Icon = ICON[event.event_type] ?? MessageSquare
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
            {event.to_status && event.to_status !== event.from_status && (
              <span className="font-normal text-muted-foreground"> → {statusLabel(event.to_status)}</span>
            )}
          </span>
          <span className="text-xs text-muted-foreground">{localTime(event.occurred_as_of)}</span>
        </p>
        <p className="text-xs text-muted-foreground">
          {event.actor} · {humanise(event.actor_role).toLowerCase()}
        </p>
        {event.note && <p className="mt-1.5 rounded-lg bg-muted/60 px-3 py-2 text-sm break-words">{event.note}</p>}
      </div>
    </li>
  )
}

export function CaseDetail() {
  const { caseId = '' } = useParams()
  const { data, isLoading, error, refetch } = useCase(caseId)
  const queue = useQueue()
  const [exportError, setExportError] = useState<unknown>(null)
  const chain = useQuery({
    queryKey: ['chain', caseId, data?.version],
    queryFn: () => get<Chain>(`/api/v1/cases/${caseId}/audit/verify`),
    enabled: Boolean(data),
  })

  if (isLoading) return <Skeleton className="h-72 w-full" />
  if (error || !data) return <ErrorNote error={error} retry={refetch} />
  const item = queue.data?.items.find((i) => i.dma_id === data.dma_id)
  const context = data.opened_context as { rank?: number; priority_score?: number; confidence_band?: string; review_required?: boolean }
  const events = data.events ?? []
  const save = (format: 'csv' | 'json') =>
    download(`/api/v1/cases/${data.id}/audit/export?format=${format}`, `${data.case_ref}-audit.${format}`).catch(setExportError)

  return (
    <div className="space-y-4">
      <nav aria-label="Breadcrumb" className="text-sm text-muted-foreground">
        <Link to="/cases" className="link-draw hit inline-flex items-center text-primary">
          Cases
        </Link>{' '}
        › {data.case_ref}
      </nav>

      <Card>
        <CardContent className="space-y-5">
          <div className="flex flex-wrap items-start justify-between gap-3">
            <div className="min-w-0 space-y-1.5">
              <p className="flex flex-wrap items-center gap-2 text-sm text-muted-foreground">
                {data.case_ref}
                <StatusBadge status={data.status} />
                {data.status === 'escalated' && <Badge variant="destructive">Needs a decision</Badge>}
              </p>
              <h1 className="text-xl font-semibold tracking-tight md:text-2xl">{data.title}</h1>
            </div>
            {data.is_open && <CaseActions record={data} reviewRequired={Boolean(item?.review_required)} />}
          </div>
          <Progress status={data.status} />
        </CardContent>
      </Card>

      <div className="grid gap-4 lg:grid-cols-3">
        <Card className="lg:col-span-2">
          <CardHeader>
            <CardTitle>History</CardTitle>
            <CardAction className="flex flex-wrap items-center gap-2">
              {chain.data &&
                (chain.data.valid ? (
                  <span className="inline-flex items-center gap-1.5 text-xs font-medium text-ok" title="Every event's hash was recomputed and matches">
                    <ShieldCheck className="size-4" aria-hidden /> Verified
                  </span>
                ) : (
                  <span className="inline-flex items-center gap-1.5 text-xs font-medium text-risk">
                    <ShieldAlert className="size-4" aria-hidden /> Altered at event {chain.data.broken_at_seq}
                  </span>
                ))}
              <Button variant="outline" size="sm" onClick={() => save('csv')}>
                <Download aria-hidden /> CSV
              </Button>
              <Button variant="outline" size="sm" onClick={() => save('json')}>
                <Download aria-hidden /> JSON
              </Button>
            </CardAction>
          </CardHeader>
          <CardContent>
            {exportError !== null && <ErrorNote error={exportError} />}
            {events.length === 0 ? (
              <Empty title="No events yet" />
            ) : (
              <ol>
                {[...events].reverse().map((event, index) => (
                  <TimelineItem key={event.seq} event={event} last={index === events.length - 1} />
                ))}
              </ol>
            )}
          </CardContent>
        </Card>

        <Card className="self-start">
          <CardHeader>
            <CardTitle>Details</CardTitle>
          </CardHeader>
          <CardContent>
            <dl className="grid grid-cols-2 gap-x-3 gap-y-4 lg:grid-cols-1">
              <Field label="DMA">
                <Link to={`/dma/${data.dma_id}`} className="link-draw text-primary">
                  {data.dma_id}
                </Link>
              </Field>
              <Field label="Owner">{data.owner}</Field>
              <Field label="Sent to">{data.sent_to ? humanise(data.sent_to) : 'Not assigned yet'}</Field>
              <Field label="Crew">{data.assigned_crew_id ?? '—'}</Field>
              <Field label="Next step">{nextStepLabel(data.next_step)}</Field>
              <Field label="Work order">{data.work_order_id ?? '—'}</Field>
              <Field label="Opened">{localTime(data.opened_as_of)}</Field>
              <Field label="Rank when opened">{context.rank ? `#${context.rank} · priority ${context.priority_score}` : 'Seeded from starter data'}</Field>
              {context.confidence_band && <Field label="Confidence when opened">{humanise(context.confidence_band)}</Field>}
              {data.closure_reason && <Field label="Closure reason">{humanise(data.closure_reason)}</Field>}
            </dl>
          </CardContent>
        </Card>
      </div>
    </div>
  )
}
