import { lazy, Suspense, useState } from 'react'
import { Link } from 'react-router-dom'
import { useAuth } from '@/auth/AuthContext'
import { useCase, useItem } from '@/api/hooks'
import type { QueueItemDetail } from '@/api/types'
import { assessmentLabel, capLabel, caveatLabel, humanise, localTime, nextStepLabel, reviewLabel } from '@/lib/labels'
import { BandBadge, DegradedBadge, Disclosure, Empty, ErrorNote, Field, Notice, ReviewBadge, StatusBadge } from '@/components/bits'
import { CaseActions, OpenCaseButton } from '@/components/CaseActions'
import { Skeleton } from '@/components/ui/skeleton'
import { Tabs, TabsContent, TabsList, TabsTrigger } from '@/components/ui/tabs'
import { cn } from '@/lib/utils'

// The chart library is large; load it only when the Evidence tab is opened.
const NightFlowChart = lazy(() => import('@/components/NightFlowChart').then((m) => ({ default: m.NightFlowChart })))

function Bar({ label, value, max, tone = 'bg-primary', signed }: { label: string; value: number; max: number; tone?: string; signed?: boolean }) {
  return (
    <div className="grid grid-cols-[minmax(0,8rem)_1fr_3rem] items-center gap-2 text-sm">
      <span className="truncate text-muted-foreground">{label}</span>
      <span className="h-1.5 rounded-full bg-muted" aria-hidden>
        <span
          className={cn('block h-1.5 rounded-full', value < 0 ? 'bg-muted-foreground/50' : tone)}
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

const QUALITY_ROWS = [
  ['temporal', 'Flow readings'],
  ['hydraulic', 'Pressure feed'],
  ['citizen', 'Citizen reports'],
] as const

function CasePanel({ item }: { item: QueueItemDetail }) {
  const { can } = useAuth()
  const full = useCase(item.case?.id)
  if (!item.case) {
    return (
      <div className="flex items-center justify-between gap-2 rounded-md border px-3 py-2">
        <span className="text-sm text-muted-foreground">No open case</span>
        {can('coordinator') && <OpenCaseButton dmaId={item.dma_id} reviewRequired={item.review_required} />}
      </div>
    )
  }
  return (
    <div className="space-y-3 rounded-md border px-3 py-3">
      <div className="flex flex-wrap items-center gap-2">
        <Link to={`/cases/${item.case.id}`} className="font-medium text-primary underline-offset-2 hover:underline">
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

function Decision({ item }: { item: QueueItemDetail }) {
  const notes = [...item.caps_applied.map(capLabel), ...item.caveats.map(caveatLabel)]
  return (
    <div className="space-y-4">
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

      <div>
        <p className="text-xs text-muted-foreground">Next step</p>
        <p className="text-base font-medium">{nextStepLabel(item.next_step)}</p>
        {item.suggested_crew && (
          <p className="mt-0.5 text-sm text-muted-foreground">
            Suggested: {item.suggested_crew.crew_name} · slot {item.suggested_crew.slot}
          </p>
        )}
      </div>

      <CasePanel item={item} />

      <Disclosure title="Why this confidence" aside={<BandBadge band={item.confidence_band} value={item.confidence} />}>
        <div className="space-y-1.5">
          {QUALITY_ROWS.filter(([role]) => role in item.confidence_breakdown).map(([role, label]) => (
            <Bar key={role} label={label} value={item.confidence_breakdown[role]} max={1} tone="bg-ok" />
          ))}
        </div>
        {notes.length > 0 && (
          <ul className="mt-2 list-disc pl-4 text-sm text-muted-foreground">
            {[...new Set(notes)].map((note) => (
              <li key={note}>{note}</li>
            ))}
            {item.frozen_since && <li>Scores held since {localTime(item.frozen_since)}</li>}
          </ul>
        )}
      </Disclosure>

      {item.human_decisions.length > 0 && (
        <Disclosure title="What a person decides">
          <ul className="list-disc space-y-1 pl-4 text-sm">
            {item.human_decisions.map((decision) => (
              <li key={decision}>{decision}</li>
            ))}
          </ul>
        </Disclosure>
      )}
    </div>
  )
}

function EvidenceTab({ item }: { item: QueueItemDetail }) {
  const f = item.factor_breakdown
  const citizen = item.role_details.citizen as { raw_count?: number; distinct_signals?: number | null } | undefined
  const sites = (item.role_details.impact?.sites as { type: string; distance_m: number }[] | undefined) ?? []
  return (
    <div className="space-y-4">
      <dl className="grid grid-cols-3 gap-3">
        <Field label="Loss band">
          {item.loss_band_kl_day[1] > 0 ? `${item.loss_band_kl_day[0]}–${item.loss_band_kl_day[1]} kL/day` : '—'}
        </Field>
        <Field label="Reports (24 h)">
          {citizen?.raw_count ? `${citizen.raw_count}${citizen.distinct_signals ? ` → ${citizen.distinct_signals} distinct` : ''}` : 'None'}
        </Field>
        <Field label="Critical sites">{sites.length ? sites.map((s) => s.type).join(', ') : 'None'}</Field>
      </dl>

      <div className="space-y-1.5">
        <p className="text-xs text-muted-foreground">What moved the rank</p>
        {f.fallback ? (
          Object.entries(f.fallback).map(([name, value]) => <Bar key={name} label={humanise(name)} value={value} max={1} />)
        ) : (
          <>
            <Bar label="Flow readings" value={f.temporal ?? 0} max={3} signed />
            <Bar label="Pressure, work orders" value={f.hydraulic ?? 0} max={3} signed />
            <Bar label="Citizen reports" value={f.citizen ?? 0} max={3} signed />
            <Bar label="Impact" value={f.impact_score ?? 0} max={1} tone="bg-warn" />
          </>
        )}
      </div>

      <Suspense fallback={<Skeleton className="h-52 w-full" />}>
        <NightFlowChart dmaId={item.dma_id} />
      </Suspense>

      {item.alternatives_considered.length > 0 && (
        <Disclosure title="Alternatives considered">
          <ul className="space-y-2 text-sm">
            {item.alternatives_considered.map((alt) => (
              <li key={alt.hypothesis}>
                <span className="font-medium">{humanise(alt.hypothesis)}</span>
                <span className="text-muted-foreground"> · {humanise(alt.verdict).toLowerCase()}</span>
                <p className="text-muted-foreground">{alt.reason}</p>
              </li>
            ))}
          </ul>
        </Disclosure>
      )}

      <Disclosure title={`Stored evidence (${item.evidence.length})`}>
        {item.evidence.length === 0 ? (
          <Empty title="No evidence rows" />
        ) : (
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
        )}
      </Disclosure>
    </div>
  )
}

const LANGUAGES = [
  { code: 'en', label: 'English', lang: 'en' },
  { code: 'bn', label: 'বাংলা', lang: 'bn' },
  { code: 'banglish', label: 'Banglish', lang: 'bn-Latn' },
] as const

function AlertText({ item }: { item: QueueItemDetail }) {
  const [language, setLanguage] = useState<(typeof LANGUAGES)[number]['code']>('en')
  const current = LANGUAGES.find((l) => l.code === language)!
  return (
    <div className="space-y-3">
      <div role="group" aria-label="Language" className="inline-flex rounded-md border p-0.5">
        {LANGUAGES.map((option) => (
          <button
            key={option.code}
            onClick={() => setLanguage(option.code)}
            aria-pressed={language === option.code}
            className={cn('rounded px-3 py-1.5 text-sm', language === option.code ? 'bg-accent font-medium text-accent-foreground' : 'text-muted-foreground')}
          >
            {option.label}
          </button>
        ))}
      </div>
      <p lang={current.lang} className="rounded-md border px-3 py-3 text-sm whitespace-pre-line">
        {item.explanation[language]}
      </p>
    </div>
  )
}

/** The decision card for one DMA. Used in the split pane and as a full page on phones. */
export function DmaDetail({ dmaId }: { dmaId: string }) {
  const { data, isLoading, error, refetch } = useItem(dmaId)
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
    <article className="space-y-4">
      <header className="space-y-1.5">
        <h2 className="text-lg font-semibold">
          <span className="text-muted-foreground">#{item.rank}</span> {item.dma_name}
        </h2>
        <p className="text-sm text-muted-foreground">
          {assessmentLabel(item.assessment)} · priority {item.priority_score.toFixed(1)}
        </p>
        <div className="flex flex-wrap gap-1.5">
          <BandBadge band={item.confidence_band} value={item.confidence} />
          {item.review_required && <ReviewBadge />}
          {item.degraded && <DegradedBadge />}
        </div>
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
