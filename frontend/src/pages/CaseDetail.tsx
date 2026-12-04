// Pattern 2, Detail / Record: one case, with its audit trail on its own tab.

import { useState } from 'react'
import { Link, useParams } from 'react-router-dom'
import { Download, ShieldCheck } from 'lucide-react'
import { useQuery } from '@tanstack/react-query'
import { download, get } from '@/api/client'
import { useCase, useQueue } from '@/api/hooks'
import { humanise, localTime, nextStepLabel, statusLabel } from '@/lib/labels'
import { Empty, ErrorNote, Field, Notice, StatusBadge } from '@/components/bits'
import { CaseActions } from '@/components/CaseActions'
import { Button } from '@/components/ui/button'
import { Skeleton } from '@/components/ui/skeleton'
import { Tabs, TabsContent, TabsList, TabsTrigger } from '@/components/ui/tabs'

interface Chain {
  valid: boolean
  events: number
  broken_at_seq?: number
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

  if (isLoading) return <Skeleton className="h-64 w-full" />
  if (error || !data) return <ErrorNote error={error} retry={refetch} />
  const item = queue.data?.items.find((i) => i.dma_id === data.dma_id)
  const context = data.opened_context as { rank?: number; priority_score?: number; confidence_band?: string; review_required?: boolean }
  const save = (format: 'csv' | 'json') =>
    download(`/api/v1/cases/${data.id}/audit/export?format=${format}`, `${data.case_ref}-audit.${format}`).catch(setExportError)

  return (
    <div className="space-y-4">
      <nav aria-label="Breadcrumb" className="text-sm text-muted-foreground">
        <Link to="/cases" className="hit inline-flex items-center text-primary underline-offset-2 hover:underline">
          Cases
        </Link>{' '}
        › {data.case_ref}
      </nav>
      <header className="space-y-2">
        <h1 className="text-xl font-semibold">
          {data.case_ref} · {data.title}
        </h1>
        <div className="flex flex-wrap items-center gap-2 text-sm text-muted-foreground">
          <StatusBadge status={data.status} />
          <span>
            <Link to={`/dma/${data.dma_id}`} className="text-primary underline-offset-2 hover:underline">
              {data.dma_id}
            </Link>{' '}
            · owner {data.owner} · opened {localTime(data.opened_as_of)}
          </span>
        </div>
        {data.is_open ? (
          <CaseActions record={data} reviewRequired={Boolean(item?.review_required)} />
        ) : (
          <p className="text-sm text-muted-foreground">This case is closed. Its history stays available below.</p>
        )}
      </header>

      <Tabs defaultValue="details">
        <TabsList>
          <TabsTrigger value="details">Details</TabsTrigger>
          <TabsTrigger value="audit">Audit trail</TabsTrigger>
        </TabsList>
        <TabsContent value="details" className="pt-3">
          <dl className="grid grid-cols-2 gap-4 rounded-lg border bg-card p-4 md:grid-cols-3">
            <Field label="Owner">{data.owner}</Field>
            <Field label="Sent to">{data.sent_to ? humanise(data.sent_to) : 'Not assigned yet'}</Field>
            <Field label="Crew">{data.assigned_crew_id ?? '—'}</Field>
            <Field label="Next step">{nextStepLabel(data.next_step)}</Field>
            <Field label="Work order">{data.work_order_id ?? '—'}</Field>
            <Field label="Closure reason">{data.closure_reason ? humanise(data.closure_reason) : '—'}</Field>
            <Field label="Rank when opened">{context.rank ? `#${context.rank}, priority ${context.priority_score}` : 'Seeded from the starter data'}</Field>
            <Field label="Confidence when opened">{context.confidence_band ? humanise(context.confidence_band) : '—'}</Field>
            <Field label="Review needed when opened">{context.review_required === undefined ? '—' : context.review_required ? 'Yes' : 'No'}</Field>
          </dl>
        </TabsContent>
        <TabsContent value="audit" className="space-y-3 pt-3">
          <div className="flex flex-wrap items-center gap-2">
            {chain.data &&
              (chain.data.valid ? (
                <span className="inline-flex items-center gap-1.5 text-sm text-ok">
                  <ShieldCheck className="size-4" aria-hidden /> History verified: {chain.data.events} events, none altered
                </span>
              ) : (
                <Notice tone="risk">The history fails verification at event {chain.data.broken_at_seq}. It may have been altered.</Notice>
              ))}
            <span className="ml-auto flex gap-2">
              <Button variant="outline" size="sm" onClick={() => save('csv')}>
                <Download aria-hidden /> Export CSV
              </Button>
              <Button variant="outline" size="sm" onClick={() => save('json')}>
                <Download aria-hidden /> Export JSON
              </Button>
            </span>
          </div>
          {exportError !== null && <ErrorNote error={exportError} />}
          <ol className="overflow-hidden rounded-lg border bg-card">
            {(data.events ?? []).map((event) => (
              <li key={event.seq} className="border-b px-4 py-3 text-sm last:border-b-0">
                <div className="flex flex-wrap items-baseline justify-between gap-x-3">
                  <span className="font-medium">
                    {humanise(event.event_type)}
                    {event.to_status && event.to_status !== event.from_status && (
                      <span className="font-normal text-muted-foreground">
                        {' '}
                        · {event.from_status ? `${statusLabel(event.from_status)} → ` : ''}
                        {statusLabel(event.to_status)}
                      </span>
                    )}
                  </span>
                  <span className="text-xs text-muted-foreground">{localTime(event.occurred_as_of)}</span>
                </div>
                <p className="text-muted-foreground">
                  {event.actor} ({humanise(event.actor_role).toLowerCase()})
                </p>
                {event.note && <p className="mt-1 break-words">{event.note}</p>}
              </li>
            ))}
            {(data.events ?? []).length === 0 && <Empty title="No events yet" />}
          </ol>
        </TabsContent>
      </Tabs>
    </div>
  )
}
