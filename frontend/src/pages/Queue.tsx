// Pattern 8, Split Pane: triage the ranked queue on the left, read the decision card on the
// right. List, Map and Matrix are three views of the same records. On a phone the list is
// full width and a tap opens the DMA's own page.

import { lazy, Suspense, useEffect, useMemo, useState, type KeyboardEvent } from 'react'
import { useNavigate, useSearchParams } from 'react-router-dom'
import { ArrowDown, ArrowUp, ChevronRight, List, Map as MapIcon, RefreshCw, ScatterChart as MatrixIcon, Search, TrendingDown, TrendingUp, Users } from 'lucide-react'
import { useCrewPlan, useQueue } from '@/api/hooks'
import type { QueueItem } from '@/api/types'
import { assessmentLabel, localTime } from '@/lib/labels'
import { useIsNarrow } from '@/lib/useIsNarrow'
import { useRankChanges, type Change } from '@/lib/useRankChanges'
import { DegradedBadge, Empty, ErrorNote, ReviewBadge, Segmented, StatusBadge } from '@/components/bits'
import { DmaDetail } from '@/components/DmaDetail'
import { Button } from '@/components/ui/button'
import { Card } from '@/components/ui/card'
import { Input } from '@/components/ui/input'
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/components/ui/select'
import { Skeleton } from '@/components/ui/skeleton'
import { Tooltip, TooltipContent, TooltipTrigger } from '@/components/ui/tooltip'
import { cn } from '@/lib/utils'

// Leaflet and the chart library are loaded only when their view is opened.
const MapView = lazy(() => import('@/components/MapView').then((m) => ({ default: m.MapView })))
const MatrixView = lazy(() => import('@/components/MatrixView').then((m) => ({ default: m.MatrixView })))

type View = 'list' | 'map' | 'matrix'
type Scope = 'all' | 'unusual' | 'review'
type Sort = 'rank' | 'confidence' | 'name'

// The four ranking factors, each against its own maximum, so the reason for a rank is
// visible without opening the card.
const FACTORS = [
  ['F', 'Flow readings', 'temporal', 3],
  ['P', 'Pressure and work orders', 'hydraulic', 1.5],
  ['R', 'Citizen reports', 'citizen', 1.5],
  ['I', 'Impact', 'impact_score', 1],
] as const

function Factors({ item }: { item: QueueItem }) {
  if (item.factor_breakdown.fallback) return null
  return (
    <span className="mt-2 flex gap-2.5">
      {FACTORS.map(([letter, name, key, max]) => {
        const raw = item.factor_breakdown[key] ?? 0
        return (
          <Tooltip key={key}>
            <TooltipTrigger asChild>
              <span className="flex flex-1 items-center gap-1">
                <span className="text-[11px] font-medium text-muted-foreground">{letter}</span>
                <span className="h-1 flex-1 overflow-hidden rounded-full bg-muted">
                  <span
                    className={cn('bar-grow block h-full rounded-full transition-[width] duration-500 ease-enter', raw < 0 ? 'bg-input' : 'bg-sky')}
                    style={{ width: `${Math.min(100, (Math.abs(raw) / max) * 100)}%` }}
                  />
                </span>
              </span>
            </TooltipTrigger>
            <TooltipContent>
              {name}: {raw > 0 ? '+' : ''}
              {raw.toFixed(2)}
              {raw < 0 ? ' (counts against a loss)' : ''}
            </TooltipContent>
          </Tooltip>
        )
      })}
    </span>
  )
}

const RANK_TONE = { high: 'bg-ok-soft text-ok', medium: 'bg-warn-soft text-warn', low: 'bg-risk-soft text-risk' } as const

/** What moved since the last ranking the operator saw. */
function Moved({ change }: { change: Change | undefined }) {
  if (!change) return null
  const Rank = change.rank > 0 ? ArrowUp : ArrowDown
  const Confidence = change.confidence > 0 ? TrendingUp : TrendingDown
  return (
    <span className="enter-fade flex items-center gap-1 text-[11px] font-medium">
      {change.isNew && <span className="rounded-full bg-accent px-1.5 py-0.5 text-accent-foreground">New</span>}
      {change.rank !== 0 && (
        <span className={cn('inline-flex items-center', change.rank > 0 ? 'text-risk' : 'text-muted-foreground')} title={`Moved ${change.rank > 0 ? 'up' : 'down'} ${Math.abs(change.rank)} since you last looked`}>
          <Rank className="size-3" aria-hidden />
          {Math.abs(change.rank)}
        </span>
      )}
      {change.confidence !== 0 && (
        <span className={cn('inline-flex items-center', change.confidence > 0 ? 'text-ok' : 'text-warn')} title={`Confidence ${change.confidence > 0 ? 'rose' : 'dropped'} since you last looked`}>
          <Confidence className="size-3.5" aria-hidden />
        </span>
      )}
    </span>
  )
}

function Row({ item, selected, change, onSelect }: { item: QueueItem; selected: boolean; change?: Change; onSelect: () => void }) {
  const quiet = item.assessment === 'normal'
  return (
    <button
      onClick={onSelect}
      aria-current={selected}
      data-dma={item.dma_id}
      className={cn(
        'group relative flex w-full items-center gap-3 border-b px-3 py-3 text-left transition-colors duration-150 last:border-b-0',
        // The selection marker slides in from the left edge.
        'before:absolute before:inset-y-2 before:left-0 before:w-[3px] before:origin-left before:rounded-r-full before:bg-primary before:transition-transform before:duration-200 before:ease-ui',
        selected ? 'bg-accent/60 before:scale-x-100' : 'before:scale-x-0 hover:bg-muted/70',
      )}
    >
      <span
        className={cn(
          'grid size-9 shrink-0 place-items-center rounded-xl text-sm font-semibold tabular-nums transition-transform duration-150 ease-ui group-hover:scale-105',
          quiet ? 'bg-mint/60 text-foreground' : RANK_TONE[item.confidence_band],
        )}
      >
        {item.rank}
      </span>
      <span className="min-w-0 flex-1">
        <span className="flex items-baseline justify-between gap-2">
          <span className="flex min-w-0 items-center gap-1.5">
            <span className="truncate font-medium">{item.dma_name}</span>
            <Moved change={change} />
          </span>
          <span className="shrink-0 text-base font-semibold tabular-nums">{item.priority_score.toFixed(1)}</span>
        </span>
        <span className="flex items-baseline justify-between gap-2 text-sm text-muted-foreground">
          <span className="truncate">{assessmentLabel(item.assessment)}</span>
          <span className="shrink-0 text-xs tabular-nums">conf. {item.confidence.toFixed(2)}</span>
        </span>
        <Factors item={item} />
        {(item.review_required || item.degraded || item.case || item.suggested_crew) && (
          <span className="mt-2 flex flex-wrap gap-1">
            {item.review_required ? <ReviewBadge /> : item.degraded ? <DegradedBadge /> : null}
            {item.case && <StatusBadge status={item.case.status} />}
            {item.suggested_crew && (
              <span className="inline-flex items-center gap-1 rounded-full bg-secondary px-2 py-0.5 text-xs font-medium text-secondary-foreground">
                <Users className="size-3" aria-hidden /> Slot {item.suggested_crew.slot}
              </span>
            )}
          </span>
        )}
      </span>
      <ChevronRight className="size-4 shrink-0 text-muted-foreground transition-transform duration-150 ease-ui group-hover:translate-x-[3px]" aria-hidden />
    </button>
  )
}

function CrewChip() {
  const { data } = useCrewPlan()
  if (!data) return null
  return (
    <Tooltip>
      <TooltipTrigger asChild>
        <span className="inline-flex min-h-9 items-center gap-1.5 rounded-full border bg-card px-3 text-sm shadow-card">
          <Users className="size-4 text-primary" aria-hidden />
          <span className="font-medium tabular-nums">{data.free_slots}</span>
          <span className="text-muted-foreground">crew {data.free_slots === 1 ? 'slot' : 'slots'}</span>
        </span>
      </TooltipTrigger>
      <TooltipContent>
        <p>On shift: {data.available_crews.map((c) => c.crew_name).join(', ') || 'none'}</p>
        {data.unavailable_crews.length > 0 && (
          <p className="opacity-80">Unavailable: {data.unavailable_crews.map((c) => `${c.crew_name} (${c.reason.replace('_', ' ')})`).join(', ')}</p>
        )}
      </TooltipContent>
    </Tooltip>
  )
}

export function Queue() {
  const { data, isLoading, isFetching, error, refetch } = useQueue()
  const [params, setParams] = useSearchParams()
  const [search, setSearch] = useState('')
  const [scope, setScope] = useState<Scope>('all')
  const [sort, setSort] = useState<Sort>('rank')
  const narrow = useIsNarrow()
  const navigate = useNavigate()
  const changes = useRankChanges(data)
  const viewParam = params.get('view')
  const view: View = viewParam === 'map' || viewParam === 'matrix' ? viewParam : 'list'

  const all = useMemo(() => data?.items ?? [], [data])
  const counts = { all: all.length, unusual: all.filter((i) => i.assessment !== 'normal').length, review: all.filter((i) => i.review_required).length }
  const items = useMemo(() => {
    const needle = search.trim().toLowerCase()
    const filtered = all.filter(
      (item) =>
        (scope === 'all' || (scope === 'review' ? item.review_required : item.assessment !== 'normal')) &&
        (!needle || `${item.dma_name} ${item.dma_id} ${assessmentLabel(item.assessment)}`.toLowerCase().includes(needle)),
    )
    if (sort === 'confidence') return [...filtered].sort((a, b) => a.confidence - b.confidence || a.rank - b.rank)
    if (sort === 'name') return [...filtered].sort((a, b) => a.dma_name.localeCompare(b.dma_name))
    return filtered
  }, [all, search, scope, sort])

  const selected = params.get('dma') ?? (narrow ? undefined : items[0]?.dma_id)
  const select = (dmaId: string) => {
    if (narrow) navigate(`/dma/${dmaId}`)
    else setParams({ ...(view !== 'list' ? { view } : {}), dma: dmaId }, { replace: true })
  }
  const setView = (next: View) =>
    setParams({ ...(next !== 'list' ? { view: next } : {}), ...(params.get('dma') ? { dma: params.get('dma')! } : {}) }, { replace: true })

  // "/" focuses search, as in any list.
  useEffect(() => {
    const onKey = (event: globalThis.KeyboardEvent) => {
      const target = event.target as HTMLElement
      if (event.key === '/' && !['INPUT', 'TEXTAREA'].includes(target.tagName)) {
        event.preventDefault()
        document.getElementById('queue-search')?.focus()
      }
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [])

  // Arrow keys move the selection; Enter moves focus into the card.
  const onListKey = (event: KeyboardEvent<HTMLDivElement>) => {
    if (!['ArrowDown', 'ArrowUp', 'Enter'].includes(event.key) || items.length === 0) return
    event.preventDefault()
    if (event.key === 'Enter') {
      document.getElementById('detail-pane')?.focus()
      return
    }
    const index = items.findIndex((item) => item.dma_id === selected)
    const next = items[Math.min(items.length - 1, Math.max(0, index + (event.key === 'ArrowDown' ? 1 : -1)))]
    select(next.dma_id)
    event.currentTarget.querySelector<HTMLElement>(`[data-dma="${next.dma_id}"]`)?.focus()
  }

  const wide = view !== 'list'
  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <h1 className="text-2xl font-semibold tracking-tight">Priority queue</h1>
          <p className="text-sm text-muted-foreground">
            What to investigate first{data ? ` · data as of ${localTime(data.as_of)}` : ''}
          </p>
        </div>
        <div className="flex items-center gap-2">
          <CrewChip />
          <Tooltip>
            <TooltipTrigger asChild>
              <Button variant="outline" size="icon" aria-label="Refresh the queue" onClick={() => refetch()}>
                <RefreshCw className={cn(isFetching && 'animate-spin')} aria-hidden />
              </Button>
            </TooltipTrigger>
            <TooltipContent>Refreshes by itself every 5 seconds</TooltipContent>
          </Tooltip>
        </div>
      </div>

      <div className="flex flex-wrap items-center gap-2">
        <label className="relative min-w-0 flex-1 basis-48 md:max-w-64">
          <Search className="pointer-events-none absolute top-1/2 left-2.5 size-4 -translate-y-1/2 text-muted-foreground" aria-hidden />
          <Input id="queue-search" value={search} onChange={(e) => setSearch(e.target.value)} placeholder="Search DMAs" className="pl-8" aria-label="Search DMAs" />
        </label>
        <Segmented
          label="Show"
          value={scope}
          onChange={setScope}
          options={[
            { value: 'all', label: `All ${counts.all}` },
            { value: 'unusual', label: `Unusual ${counts.unusual}` },
            { value: 'review', label: `Review ${counts.review}` },
          ]}
        />
        <Select value={sort} onValueChange={(value) => setSort(value as Sort)}>
          <SelectTrigger className="w-auto min-w-40 bg-card" aria-label="Sort by">
            <SelectValue />
          </SelectTrigger>
          <SelectContent>
            <SelectItem value="rank">Sort: priority</SelectItem>
            <SelectItem value="confidence">Sort: least confident</SelectItem>
            <SelectItem value="name">Sort: name</SelectItem>
          </SelectContent>
        </Select>
        <div className="ml-auto">
          <Segmented
            label="View"
            value={view}
            onChange={setView}
            options={[
              { value: 'list', label: (<><List className="size-4" aria-hidden /> List</>) },
              { value: 'map', label: (<><MapIcon className="size-4" aria-hidden /> Map</>) },
              { value: 'matrix', label: (<><MatrixIcon className="size-4" aria-hidden /> Matrix</>) },
            ]}
          />
        </div>
      </div>

      {error ? (
        <ErrorNote error={error} retry={refetch} />
      ) : (
        <div className="grid gap-4 md:grid-cols-[22rem_minmax(0,1fr)] lg:grid-cols-[25rem_minmax(0,1fr)]">
          <div className={cn('min-w-0', wide ? 'md:col-span-2' : 'md:sticky md:top-20 md:self-start')}>
            {view === 'map' && (
              <Suspense fallback={<Skeleton className="h-[28rem] w-full" />}>
                <MapView selected={selected} onSelect={select} />
              </Suspense>
            )}
            {view === 'matrix' && (
              <Suspense fallback={<Skeleton className="h-[26rem] w-full" />}>
                <MatrixView items={items} selected={selected} onSelect={select} />
              </Suspense>
            )}
            {view === 'list' && (
              <Card className="gap-0 overflow-hidden py-0">
                <p className="flex flex-wrap gap-x-3 border-b bg-muted/50 px-3 py-1.5 text-[11px] text-muted-foreground">
                  <span className="font-medium">Factors</span>
                  <span>F flow</span>
                  <span>P pressure</span>
                  <span>R reports</span>
                  <span>I impact</span>
                </p>
                <div onKeyDown={onListKey} aria-label="Ranked DMAs" role="group">
                  {isLoading && Array.from({ length: 5 }, (_, i) => <Skeleton key={i} className="m-3 h-16" />)}
                  {items.map((item) => (
                    <Row key={item.dma_id} item={item} selected={item.dma_id === selected} change={changes[item.dma_id]} onSelect={() => select(item.dma_id)} />
                  ))}
                  {!isLoading && items.length === 0 && <Empty title="No DMAs match">Clear the search or the filter.</Empty>}
                </div>
              </Card>
            )}
          </div>

          {/* On a phone the card lives on its own page, so it is not rendered here. */}
          {!narrow && (
            <Card id="detail-pane" tabIndex={-1} className={cn('min-w-0 gap-0 p-4 outline-none md:p-5', wide && 'md:col-span-2')}>
              {selected ? <DmaDetail dmaId={selected} inPane /> : <Empty title="Select a DMA" />}
            </Card>
          )}
        </div>
      )}
    </div>
  )
}
