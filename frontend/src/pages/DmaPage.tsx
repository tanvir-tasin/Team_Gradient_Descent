// Pattern 2, Detail / Record: everything known about one DMA, laid out as a record.

import { useMemo, type ReactNode } from 'react'
import { Link, useParams } from 'react-router-dom'
import { Activity, ArrowLeft, ChevronLeft, ChevronRight, ClipboardList, FolderOpen, Gauge, Languages, ListOrdered, ShieldCheck, UserCheck, type LucideIcon } from 'lucide-react'
import { useDmaContext, useItem, useQueue } from '@/api/hooks'
import type { QueueItem, QueueItemDetail } from '@/api/types'
import { assessmentLabel, humanise, patternLabel, roleLabel } from '@/lib/labels'
import { useCardMotion } from '@/lib/useCardMotion'
import { cn } from '@/lib/utils'
import { AssetGraph } from '@/components/AssetGraph'
import { BandBadge, ConfidenceRing, DegradedBadge, ErrorNote, ReviewBadge } from '@/components/bits'
import {
  AlertText,
  Alternatives,
  CasePanel,
  ConfidenceWhy,
  EvidenceTable,
  Facts,
  HumanDecisions,
  NextStep,
  NightFlow,
  Notices,
  RankFactors,
  ReportGroups,
  reportCount,
  reportGroups,
  Weather,
} from '@/components/DmaDetail'
import { Button } from '@/components/ui/button'
import { Card } from '@/components/ui/card'
import { Skeleton } from '@/components/ui/skeleton'
import { Tabs, TabsContent, TabsList, TabsTrigger } from '@/components/ui/tabs'
import { Tooltip, TooltipContent, TooltipTrigger } from '@/components/ui/tooltip'

function Section({ title, icon: Icon, aside, className, children }: { title: string; icon: LucideIcon; aside?: ReactNode; className?: string; children: ReactNode }) {
  return (
    <Card className={cn('min-w-0 gap-3 p-4 md:p-5', className)}>
      <div className="flex items-center justify-between gap-2">
        <h2 className="flex items-center gap-2 text-sm font-semibold">
          <Icon className="size-4 text-primary" aria-hidden />
          {title}
        </h2>
        {aside}
      </div>
      {children}
    </Card>
  )
}

/** Step to the DMA ranked just above or below without going back to the queue. */
function Step({ to, label, children }: { to?: QueueItem; label: string; children: ReactNode }) {
  if (!to) {
    return (
      <Button variant="outline" size="icon" disabled aria-label={label}>
        {children}
      </Button>
    )
  }
  return (
    <Tooltip>
      <TooltipTrigger asChild>
        <Button asChild variant="outline" size="icon">
          <Link to={`/dma/${to.dma_id}`} aria-label={`${label}: ${to.dma_name}`}>
            {children}
          </Link>
        </Button>
      </TooltipTrigger>
      <TooltipContent>
        #{to.rank} {to.dma_name}
      </TooltipContent>
    </Tooltip>
  )
}

function Metric({ label, children }: { label: string; children: ReactNode }) {
  return (
    <div className="min-w-0 px-3 first:pl-0 last:pr-0 lg:px-5">
      <dt className="text-xs text-muted-foreground">{label}</dt>
      <dd className="mt-0.5 text-2xl font-semibold tracking-tight tabular-nums">{children}</dd>
    </div>
  )
}

const ROLE_TONE = { ok: 'bg-ok', degraded: 'bg-warn', unavailable: 'bg-risk' } as const

function Signals({ item }: { item: QueueItemDetail }) {
  return (
    <ul className="flex flex-wrap gap-1.5">
      {Object.entries(item.role_status).map(([role, status]) => (
        <li key={role} className="inline-flex items-center gap-1.5 rounded-full border bg-card px-2 py-0.5 text-xs">
          <span className={cn('size-1.5 rounded-full', ROLE_TONE[status])} aria-hidden />
          {roleLabel(role)}
          {status !== 'ok' && <span className="text-muted-foreground">{humanise(status).toLowerCase()}</span>}
        </li>
      ))}
    </ul>
  )
}

function EvidenceTabs({ item }: { item: QueueItemDetail }) {
  const groups = reportGroups(item)
  const assets = useDmaContext(item.dma_id).data?.graph.nodes.length
  const count = (n: number | undefined) => (n === undefined ? '' : <span className="ml-1 text-muted-foreground tabular-nums">{n}</span>)
  return (
    <Tabs defaultValue={groups.length > 0 ? 'reports' : 'readings'}>
      <div className="-mx-1 overflow-x-auto px-1">
        <TabsList>
          <TabsTrigger value="reports">Reports{count(reportCount(groups))}</TabsTrigger>
          <TabsTrigger value="assets">Assets{count(assets)}</TabsTrigger>
          <TabsTrigger value="alternatives">Alternatives{count(item.alternatives_considered.length)}</TabsTrigger>
          <TabsTrigger value="readings">Readings{count(item.evidence.length)}</TabsTrigger>
        </TabsList>
      </div>
      <TabsContent value="reports" className="pt-3">
        <ReportGroups groups={groups} />
      </TabsContent>
      <TabsContent value="assets" className="pt-3">
        <AssetGraph dmaId={item.dma_id} />
      </TabsContent>
      <TabsContent value="alternatives" className="pt-3">
        <Alternatives item={item} />
      </TabsContent>
      <TabsContent value="readings" className="pt-3">
        <EvidenceTable item={item} />
      </TabsContent>
    </Tabs>
  )
}

function Loading() {
  return (
    <div className="space-y-4" aria-busy>
      <Skeleton className="h-32 w-full rounded-xl" />
      <div className="grid gap-4 lg:grid-cols-3">
        <Skeleton className="h-80 rounded-xl lg:col-span-2" />
        <Skeleton className="h-80 rounded-xl" />
      </div>
    </div>
  )
}

export function DmaPage() {
  const { dmaId = '' } = useParams()
  const queue = useQueue()
  const { data, isLoading, error, refetch } = useItem(dmaId)
  const { card, score } = useCardMotion<HTMLDivElement>(data?.item.dma_id, data?.item.priority_score)
  const ordered = useMemo(() => [...(queue.data?.items ?? [])].sort((a, b) => a.rank - b.rank), [queue.data])
  const at = ordered.findIndex((entry) => entry.dma_id === dmaId)
  const item = data?.item

  return (
    <div className="space-y-4">
      <div className="flex items-center justify-between gap-2">
        <Button asChild variant="ghost" className="-ml-2">
          <Link to={`/?dma=${dmaId}`}>
            <ArrowLeft aria-hidden /> Priority queue
          </Link>
        </Button>
        <div className="flex items-center gap-2">
          {at >= 0 && (
            <span className="text-sm text-muted-foreground tabular-nums">
              {at + 1} of {ordered.length}
            </span>
          )}
          <Step to={ordered[at - 1]} label="Higher priority">
            <ChevronLeft aria-hidden />
          </Step>
          <Step to={ordered[at + 1]} label="Lower priority">
            <ChevronRight aria-hidden />
          </Step>
        </div>
      </div>

      {isLoading ? (
        <Loading />
      ) : error || !item ? (
        <ErrorNote error={error} retry={refetch} />
      ) : (
        <div ref={card} className="space-y-4">
          <Card className="gap-4 p-4 md:p-5 lg:flex-row lg:items-center lg:justify-between">
            <div className="flex min-w-0 items-center gap-4">
              <ConfidenceRing band={item.confidence_band} value={item.confidence} size={80} />
              <div className="min-w-0 space-y-1.5">
                <p className="text-xs text-muted-foreground">
                  {item.dma_id} · zone {item.zone_code}
                </p>
                <h1 className="text-xl font-semibold tracking-tight md:text-2xl">{item.dma_name}</h1>
                <div className="flex flex-wrap items-center gap-1.5">
                  <span className="text-sm text-muted-foreground">{assessmentLabel(item.assessment)}</span>
                  <BandBadge band={item.confidence_band} />
                  {item.review_required && <ReviewBadge />}
                  {item.degraded && <DegradedBadge />}
                  {item.ranker === 'fallback' && <span className="rounded-full bg-warn-soft px-2 py-0.5 text-xs font-medium text-warn">Fallback ranking</span>}
                </div>
              </div>
            </div>
            <dl className="grid grid-cols-3 divide-x border-t pt-3 lg:shrink-0 lg:border-t-0 lg:pt-0">
              <Metric label="Priority">
                <span ref={score}>{item.priority_score.toFixed(1)}</span>
              </Metric>
              <Metric label="Risk">{item.risk.toFixed(2)}</Metric>
              <Metric label="Rank">
                #{item.rank}
                {ordered.length > 0 && <span className="ml-1 text-sm font-normal text-muted-foreground">of {ordered.length}</span>}
              </Metric>
            </dl>
          </Card>

          <Notices item={item} />
          <NextStep item={item} />

          <div className="grid gap-4 lg:grid-cols-3 lg:items-start">
            <div className="min-w-0 space-y-4 lg:order-2">
              <Section title="Case" icon={FolderOpen}>
                <CasePanel item={item} bare />
              </Section>
              <Section title="Key facts" icon={ClipboardList}>
                <Facts item={item} className="grid-cols-1 sm:grid-cols-3 lg:grid-cols-1" />
              </Section>
              {item.human_decisions.length > 0 && (
                <Section title="What a person decides" icon={UserCheck}>
                  <HumanDecisions item={item} />
                </Section>
              )}
            </div>

            <div className="min-w-0 space-y-4 lg:order-1 lg:col-span-2">
              <Section title="Night flow" icon={Activity}>
                <NightFlow dmaId={item.dma_id} />
                <Weather dmaId={item.dma_id} />
              </Section>
              <div className="grid gap-4 md:grid-cols-2">
                <Section title="Why this rank" icon={ListOrdered}>
                  <div className="space-y-1.5">
                    <RankFactors item={item} />
                  </div>
                  {item.patterns.some(patternLabel) && (
                    <ul className="flex flex-wrap gap-1.5">
                      {item.patterns.filter(patternLabel).map((code) => (
                        <li key={code} className="rounded-full border bg-card px-2 py-0.5 text-xs text-muted-foreground">
                          {patternLabel(code)}
                        </li>
                      ))}
                    </ul>
                  )}
                </Section>
                <Section title="Why this confidence" icon={ShieldCheck}>
                  <div>
                    <ConfidenceWhy item={item} />
                  </div>
                  <Signals item={item} />
                </Section>
              </div>
              <Section title="Evidence" icon={Gauge}>
                <EvidenceTabs item={item} />
              </Section>
              <Section title="Alert text" icon={Languages}>
                <AlertText item={item} />
              </Section>
            </div>
          </div>
        </div>
      )}
    </div>
  )
}
