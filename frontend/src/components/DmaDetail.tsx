import { lazy, Suspense, useState } from 'react'
import { Link } from 'react-router-dom'
import { Building2, Droplets, Maximize2, MessageSquare, Route, Users } from 'lucide-react'
import { useAuth } from '@/auth/AuthContext'
import { useCase, useDmaContext, useItem } from '@/api/hooks'
import { AssetGraph } from '@/components/AssetGraph'
import type { QueueItemDetail } from '@/api/types'
import { assessmentLabel, capLabel, caveatLabel, humanise, localTime, nextStepLabel, patternLabel, reviewLabel } from '@/lib/labels'
import { BandBadge, ConfidenceRing, DegradedBadge, Disclosure, Empty, ErrorNote, Field, Notice, ReviewBadge, Segmented, StatusBadge } from '@/components/bits'
import { CaseActions, OpenCaseButton } from '@/components/CaseActions'
import { Button } from '@/components/ui/button'
import { Skeleton } from '@/components/ui/skeleton'
import { Tooltip, TooltipContent, TooltipTrigger } from '@/components/ui/tooltip'
import { Tabs, TabsContent, TabsList, TabsTrigger } from '@/components/ui/tabs'
import { cn } from '@/lib/utils'
import { useCardMotion } from '@/lib/useCardMotion'

// The chart library is large; load it only when the Evidence tab is opened.
const NightFlowChart = lazy(() => import('@/components/NightFlowChart').then((m) => ({ default: m.NightFlowChart })))

export function Bar({ label, value, max, tone = 'bg-primary', signed }: { label: string; value: number; max: number; tone?: string; signed?: boolean }) {
  return (
    <div className="grid grid-cols-[minmax(0,8rem)_1fr_3rem] items-center gap-2 text-sm">
      <span className="truncate text-muted-foreground">{label}</span>
      <span className="h-1.5 rounded-full bg-muted" aria-hidden>
        <span
          className={cn('bar-grow block h-1.5 rounded-full transition-[width] duration-500 ease-enter', value < 0 ? 'bg-muted-foreground/50' : tone)}
          style={{ width: `${Math.min(100, (Math.abs(value) / max) * 100)}%` }}
        />
      </span>
      <span className="text-right tabular-nums">
        {signed && value > 0 ? '+' : ''}
        {value.toFixed(2)}
      </span>
    </div>
  )
}

function reportsText(item: QueueItemDetail) {
  const citizen = item.role_details.citizen as { raw_count?: number; distinct_signals?: number | null } | undefined
  if (!citizen?.raw_count) return 'None'
  return `${citizen.raw_count}${citizen.distinct_signals ? ` → ${citizen.distinct_signals} distinct` : ''}`
}

function sitesText(item: QueueItemDetail) {
  const sites = (item.role_details.impact?.sites as { type: string; distance_m: number }[] | undefined) ?? []
  return sites.length ? sites.map((site) => `${site.type} ${site.distance_m} m`).join(', ') : 'None'
}

export function RankFactors({ item }: { item: QueueItemDetail }) {
  const f = item.factor_breakdown
  if (f.fallback) {
    return (
      <>
        {Object.entries(f.fallback).map(([name, value]) => (
          <Bar key={name} label={humanise(name)} value={value} max={1} />
        ))}
      </>
    )
  }
  return (
    <>
      <Bar label="Flow readings" value={f.temporal ?? 0} max={3} signed />
      <Bar label="Pressure, work orders" value={f.hydraulic ?? 0} max={3} signed />
      <Bar label="Citizen reports" value={f.citizen ?? 0} max={3} signed />
      <Bar label="Impact" value={f.impact_score ?? 0} max={1} tone="bg-warn" />
    </>
  )
}

function Stat({ icon: Icon, label, value, unit }: { icon: typeof Droplets; label: string; value: string; unit?: string }) {
  return (
    <div className="min-w-0 rounded-xl border bg-card px-3 py-2.5">
      <dt className="flex items-center gap-1.5 text-xs text-muted-foreground">
        <Icon className="size-3.5 shrink-0" aria-hidden />
        <span className="truncate">{label}</span>
      </dt>
      <dd className="mt-1 text-sm font-semibold break-words">
        {value}
        {unit && <span className="ml-1 text-xs font-normal text-muted-foreground">{unit}</span>}
      </dd>
    </div>
  )
}

const QUALITY_ROWS = [
  ['temporal', 'Flow readings'],
  ['hydraulic', 'Pressure feed'],
  ['citizen', 'Citizen reports'],
] as const

export function CasePanel({ item, bare = false }: { item: QueueItemDetail; bare?: boolean }) {
  const { can } = useAuth()
  const full = useCase(item.case?.id)
  if (!item.case) {
    return (
      <div className={cn('flex items-center justify-between gap-2', !bare && 'rounded-md border px-3 py-2')}>
        <span className="text-sm text-muted-foreground">No open case</span>
        {can('coordinator') && <OpenCaseButton dmaId={item.dma_id} reviewRequired={item.review_required} />}
      </div>
    )
  }
  return (
    <div className={cn('space-y-3', !bare && 'rounded-md border px-3 py-3')}>
      <div className="flex flex-wrap items-center gap-2">
        <Link to={`/cases/${item.case.id}`} className="link-draw font-medium text-primary">
          {item.case.case_ref}
        </Link>
        <StatusBadge status={item.case.status} />
      </div>
      <dl className="grid grid-cols-3 gap-3">
        <Field label="Owner">{item.case.owner}</Field>
        <Field label="Sent to">{item.case.sent_to ? humanise(item.case.sent_to) : '—'}</Field>
        <Field label="Crew">{item.case.assigned_crew_id ?? '—'}</Field>
      </dl>
      {full.data && <CaseActions record={full.data} reviewRequired={item.review_required} />}
    </div>
  )
}

export function Notices({ item }: { item: QueueItemDetail }) {
  return (
    <>
      {item.review_required && (
        <Notice tone="risk">
          <span className="font-medium">Needs human review.</span> {item.review_reasons.map(reviewLabel).join(' · ')}
        </Notice>
      )}
      {item.conflicts.map((conflict) => (
        <Notice key={conflict.code} tone="warn">
          {conflict.summary}
        </Notice>
      ))}
      {item.degraded && item.caveats.length > 0 && (
        <Notice tone="warn">
          {item.caveats.map(caveatLabel).join(' · ')}
          {item.frozen_since && <> · scores held since {localTime(item.frozen_since)}</>}
        </Notice>
      )}
    </>
  )
}

export function NextStep({ item }: { item: QueueItemDetail }) {
  return (
    <div className="flex gap-3 rounded-xl border border-primary/25 bg-accent/40 px-4 py-3">
      <span className="grid size-9 shrink-0 place-items-center rounded-lg bg-primary text-primary-foreground">
        <Route className="size-4.5" aria-hidden />
      </span>
      <div className="min-w-0">
        <p className="text-xs font-medium tracking-wide text-muted-foreground uppercase">Next step</p>
        <p className="text-base font-medium">{nextStepLabel(item.next_step)}</p>
        {item.suggested_crew ? (
          <p className="mt-1.5 inline-flex flex-wrap items-center gap-1.5 rounded-full bg-card px-2.5 py-1 text-xs shadow-card">
            <Users className="size-3.5 text-primary" aria-hidden />
            <span className="font-medium">{item.suggested_crew.crew_name}</span>
            <span className="text-muted-foreground">slot {item.suggested_crew.slot} · suggestion</span>
          </p>
        ) : (
          item.crew_note && <p className="mt-0.5 text-sm text-muted-foreground">{item.crew_note}</p>
        )}
      </div>
    </div>
  )
}

export function Facts({ item, className = 'grid-cols-3' }: { item: QueueItemDetail; className?: string }) {
  const loss = item.loss_band_kl_day
  return (
    <dl className={cn('grid gap-2', className)}>
      <Stat icon={Droplets} label="Loss band" value={loss[1] > 0 ? `${loss[0]}–${loss[1]}` : '—'} unit={loss[1] > 0 ? 'kL/day' : undefined} />
      <Stat icon={MessageSquare} label="Reports (24 h)" value={reportsText(item)} />
      <Stat icon={Building2} label="Critical sites" value={sitesText(item)} />
    </dl>
  )
}

export function ConfidenceWhy({ item }: { item: QueueItemDetail }) {
  const notes = [...new Set([...item.caps_applied.map(capLabel), ...item.caveats.map(caveatLabel)])]
  return (
    <>
      <div className="space-y-1.5">
        {QUALITY_ROWS.filter(([role]) => role in item.confidence_breakdown).map(([role, label]) => (
          <Bar key={role} label={label} value={item.confidence_breakdown[role]} max={1} tone="bg-ok" />
        ))}
      </div>
      {notes.length > 0 && (
        <ul className="mt-2 list-disc pl-4 text-sm text-muted-foreground">
          {notes.map((note) => (
            <li key={note}>{note}</li>
          ))}
          {item.frozen_since && <li>Scores held since {localTime(item.frozen_since)}</li>}
        </ul>
      )}
    </>
  )
}

export function HumanDecisions({ item }: { item: QueueItemDetail }) {
  return (
    <ul className="list-disc space-y-1 pl-4 text-sm">
      {item.human_decisions.map((decision) => (
        <li key={decision}>{decision}</li>
      ))}
    </ul>
  )
}

function Decision({ item }: { item: QueueItemDetail }) {
  return (
    <div className="space-y-4">
      <Notices item={item} />
      <NextStep item={item} />
      <Facts item={item} />
      <div className="space-y-1.5">
        <p className="text-xs font-medium tracking-wide text-muted-foreground uppercase">Why this rank</p>
        <RankFactors item={item} />
      </div>
      <CasePanel item={item} />
      <Disclosure title="Why this confidence">
        <ConfidenceWhy item={item} />
      </Disclosure>
      {item.human_decisions.length > 0 && (
        <Disclosure title="What a person decides">
          <HumanDecisions item={item} />
        </Disclosure>
      )}
    </div>
  )
}

interface ReportGroup {
  symptom: string
  report_ids: string[]
  channels: string[]
  languages: string[]
}

export const reportGroups = (item: QueueItemDetail) => (item.role_details.citizen?.groups as ReportGroup[] | undefined) ?? []
export const reportCount = (groups: ReportGroup[]) => groups.reduce((n, g) => n + g.report_ids.length, 0)

export function Weather({ dmaId }: { dmaId: string }) {
  const weather = useDmaContext(dmaId).data?.weather
  if (!weather) return null
  return (
    <p className="rounded-lg bg-muted/60 px-3 py-2 text-sm">
      <span className="font-medium">Weather that day:</span> {weather.rain_mm ?? 0} mm rain ({weather.rain_3d_mm} mm over 3 days), max {weather.temp_max_c} °C
      <span className="block text-xs text-muted-foreground">Context only, not used in the rank · {weather.source}</span>
    </p>
  )
}

export function ReportGroups({ groups }: { groups: ReportGroup[] }) {
  if (groups.length === 0) return <Empty title="No citizen reports in the last 24 hours" />
  return (
    <ul className="space-y-2 text-sm">
      {groups.map((group) => (
        <li key={group.symptom + group.report_ids[0]} className="flex flex-wrap items-baseline justify-between gap-x-3">
          <span>
            <span className="font-medium">{humanise(group.symptom)}</span>
            <span className="text-muted-foreground"> · {group.report_ids.length} {group.report_ids.length === 1 ? 'report' : 'reports'}</span>
          </span>
          <span className="text-muted-foreground">
            {group.channels.map(humanise).join(', ')} · {group.languages.join(', ')}
          </span>
        </li>
      ))}
    </ul>
  )
}

export function Alternatives({ item }: { item: QueueItemDetail }) {
  if (item.alternatives_considered.length === 0) return <Empty title="No alternatives were weighed" />
  return (
    <ul className="space-y-2 text-sm">
      {item.alternatives_considered.map((alt) => (
        <li key={alt.hypothesis}>
          <span className="font-medium">{humanise(alt.hypothesis)}</span>
          <span className="text-muted-foreground"> · {humanise(alt.verdict).toLowerCase()}</span>
          <p className="text-muted-foreground">{alt.reason}</p>
        </li>
      ))}
    </ul>
  )
}

export function EvidenceTable({ item }: { item: QueueItemDetail }) {
  if (item.evidence.length === 0) return <Empty title="No evidence rows" />
  return (
    <div className="overflow-x-auto">
      <table className="w-full min-w-[28rem] text-sm">
        <tbody>
          {item.evidence.map((e, index) => (
            <tr key={index} className="border-t first:border-t-0">
              <td className="py-1.5 pr-3 text-muted-foreground">{e.ref ?? humanise(e.source)}</td>
              <td className="py-1.5 pr-3">{humanise(e.field)}</td>
              <td className="py-1.5 pr-3 tabular-nums">
                {e.value === null ? '—' : String(e.value)} {e.unit ?? ''}
              </td>
              <td className="py-1.5 whitespace-nowrap text-muted-foreground">{localTime(e.observed_at)}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}

export function NightFlow({ dmaId }: { dmaId: string }) {
  return (
    <Suspense fallback={<Skeleton className="h-52 w-full" />}>
      <NightFlowChart dmaId={dmaId} />
    </Suspense>
  )
}

function EvidenceTab({ item }: { item: QueueItemDetail }) {
  const groups = reportGroups(item)
  const context = useDmaContext(item.dma_id)
  return (
    <div className="space-y-4">
      <NightFlow dmaId={item.dma_id} />
      <Weather dmaId={item.dma_id} />
      <Disclosure title={`Connected assets${context.data ? ` (${context.data.graph.nodes.length})` : ''}`}>
        <AssetGraph dmaId={item.dma_id} />
      </Disclosure>
      {groups.length > 0 && (
        <Disclosure title={`Citizen reports (${reportCount(groups)} → ${groups.length} distinct)`}>
          <ReportGroups groups={groups} />
        </Disclosure>
      )}
      {item.alternatives_considered.length > 0 && (
        <Disclosure title="Alternatives considered">
          <Alternatives item={item} />
        </Disclosure>
      )}
      <Disclosure title={`Stored evidence (${item.evidence.length})`}>
        <EvidenceTable item={item} />
      </Disclosure>
    </div>
  )
}

const LANGUAGES = [
  { code: 'en', label: 'English', lang: 'en' },
  { code: 'bn', label: 'বাংলা', lang: 'bn' },
  { code: 'banglish', label: 'Banglish', lang: 'bn-Latn' },
] as const

export function AlertText({ item }: { item: QueueItemDetail }) {
  const [language, setLanguage] = useState<(typeof LANGUAGES)[number]['code']>('en')
  const current = LANGUAGES.find((l) => l.code === language)!
  return (
    <div className="space-y-3">
      <Segmented label="Language" value={language} onChange={setLanguage} options={LANGUAGES.map((l) => ({ value: l.code, label: l.label }))} />
      <p key={language} lang={current.lang} className="enter-fade rounded-lg border bg-muted/40 px-3 py-3 text-sm whitespace-pre-line">
        {item.explanation[language]}
      </p>
    </div>
  )
}

/** The decision card for one DMA, as shown in the queue's split pane. */
export function DmaDetail({ dmaId, inPane = false }: { dmaId: string; inPane?: boolean }) {
  const { data, isLoading, error, refetch } = useItem(dmaId)
  const { card, score } = useCardMotion<HTMLElement>(data?.item.dma_id, data?.item.priority_score)
  if (isLoading) {
    return (
      <div className="space-y-3">
        <Skeleton className="h-7 w-2/3" />
        <Skeleton className="h-4 w-1/2" />
        <Skeleton className="h-40 w-full" />
      </div>
    )
  }
  if (error || !data) return <ErrorNote error={error} retry={refetch} />
  const item = data.item
  return (
    <article ref={card} className="space-y-4">
      <header className="flex items-start gap-4">
        <ConfidenceRing band={item.confidence_band} value={item.confidence} />
        <div className="min-w-0 flex-1 space-y-1">
          <h2 className="text-lg font-semibold tracking-tight">
            <span className="text-muted-foreground">#{item.rank}</span> {item.dma_name}
          </h2>
          <p className="text-sm text-muted-foreground">
            {assessmentLabel(item.assessment)} · priority <span ref={score} className="tabular-nums">{item.priority_score.toFixed(1)}</span>
          </p>
          <div className="flex flex-wrap gap-1.5">
            <BandBadge band={item.confidence_band} />
            {item.review_required && <ReviewBadge />}
            {item.degraded && <DegradedBadge />}
            {item.patterns.filter(patternLabel).slice(0, 3).map((code) => (
              <span key={code} className="rounded-full border bg-card px-2 py-0.5 text-xs text-muted-foreground">
                {patternLabel(code)}
              </span>
            ))}
          </div>
        </div>
        {inPane && (
          <Tooltip>
            <TooltipTrigger asChild>
              <Button asChild variant="ghost" size="icon" className="shrink-0">
                <Link to={`/dma/${item.dma_id}`} aria-label="Open full page">
                  <Maximize2 aria-hidden />
                </Link>
              </Button>
            </TooltipTrigger>
            <TooltipContent>Open full page</TooltipContent>
          </Tooltip>
        )}
      </header>
      <Tabs defaultValue="decision">
        <TabsList>
          <TabsTrigger value="decision">Decision</TabsTrigger>
          <TabsTrigger value="evidence">Evidence</TabsTrigger>
          <TabsTrigger value="alert">Alert text</TabsTrigger>
        </TabsList>
        <TabsContent value="decision" className="pt-3">
          <Decision item={item} />
        </TabsContent>
        <TabsContent value="evidence" className="pt-3">
          <EvidenceTab item={item} />
        </TabsContent>
        <TabsContent value="alert" className="pt-3">
          <AlertText item={item} />
        </TabsContent>
      </Tabs>
    </article>
  )
}
