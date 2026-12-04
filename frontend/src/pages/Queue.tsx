// Pattern 8, Split Pane: triage the ranked queue on the left, read the decision card on the
// right. List and Map are two views of the same records. On a phone the list is full width
// and a tap opens the DMA's own page.

import { lazy, Suspense, useEffect, useMemo, useState, type KeyboardEvent } from 'react'
import { Link, useNavigate, useSearchParams } from 'react-router-dom'
import { ChevronRight, List, Map as MapIcon, Search, Users } from 'lucide-react'
import { useCrewPlan, useQueue } from '@/api/hooks'
import type { QueueItem } from '@/api/types'
import { assessmentLabel } from '@/lib/labels'
import { useIsNarrow } from '@/lib/useIsNarrow'
import { DegradedBadge, Empty, ErrorNote, ReviewBadge, Segmented, StatusBadge } from '@/components/bits'
import { DmaDetail } from '@/components/DmaDetail'
import { Input } from '@/components/ui/input'
import { Skeleton } from '@/components/ui/skeleton'
import { Switch } from '@/components/ui/switch'
import { cn } from '@/lib/utils'

// Leaflet is loaded only when the Map view is opened.
const MapView = lazy(() => import('@/components/MapView').then((m) => ({ default: m.MapView })))

// The four ranking factors, each against its own maximum. Shown on every row so the reason
// for a rank is visible without opening the card.
const FACTORS = [
  ['F', 'Flow readings', 'temporal', 3],
  ['P', 'Pressure and work orders', 'hydraulic', 1.5],
  ['R', 'Citizen reports', 'citizen', 1.5],
  ['I', 'Impact', 'impact_score', 1],
] as const

function Factors({ item }: { item: QueueItem }) {
  if (item.factor_breakdown.fallback) return null
  return (
    <span className="mt-1.5 flex gap-2.5" aria-label="Ranking factors">
      {FACTORS.map(([letter, name, key, max]) => {
        const value = Math.max(0, item.factor_breakdown[key] ?? 0)
        return (
          <span key={key} className="flex flex-1 items-center gap-1" title={`${name}: ${(item.factor_breakdown[key] ?? 0).toFixed(2)}`}>
            <span className="text-[11px] font-medium text-muted-foreground">{letter}</span>
            <span className="h-1 flex-1 overflow-hidden rounded-full bg-muted">
              <span className="bar-grow block h-full rounded-full bg-sky transition-[width] duration-500 ease-enter" style={{ width: `${Math.min(100, (value / max) * 100)}%` }} />
            </span>
          </span>
        )
      })}
    </span>
  )
}

function CrewChip() {
  const { data } = useCrewPlan()
  if (!data) return null
  const names = data.available_crews.map((c) => c.crew_name).join(', ') || 'none'
  const away = data.unavailable_crews.map((c) => `${c.crew_name} (${c.reason.replace('_', ' ')})`).join(', ')
  return (
    <span
      className="inline-flex min-h-9 items-center gap-1.5 rounded-full border bg-card px-3 text-sm shadow-card"
      title={`On shift: ${names}. Unavailable: ${away || 'none'}.`}
    >
      <Users className="size-4 text-primary" aria-hidden />
      <span className="font-medium tabular-nums">{data.free_slots}</span>
      <span className="text-muted-foreground">crew {data.free_slots === 1 ? 'slot' : 'slots'} free</span>
    </span>
  )
}

const RANK_TONE = { high: 'bg-ok-soft text-ok', medium: 'bg-warn-soft text-warn', low: 'bg-risk-soft text-risk' } as const

function Row({ item, selected, onSelect }: { item: QueueItem; selected: boolean; onSelect: () => void }) {
  const quiet = item.assessment === 'normal'
  return (
    <button
      onClick={onSelect}
      aria-current={selected}
      data-dma={item.dma_id}
      className={cn(
        'group relative flex min-h-16 w-full items-center gap-3 border-b px-3 py-3 text-left transition-colors duration-150 last:border-b-0',
        // The selection marker slides in from the left edge.
        'before:absolute before:inset-y-2 before:left-0 before:w-[3px] before:origin-left before:rounded-r-full before:bg-primary before:transition-transform before:duration-200 before:ease-ui',
        selected ? 'bg-accent/70 before:scale-x-100' : 'before:scale-x-0 hover:bg-muted/70',
      )}
    >
      <span
        className={cn(
          'grid size-8 shrink-0 place-items-center rounded-lg text-sm font-semibold tabular-nums transition-transform duration-150 ease-ui group-hover:scale-105',
          quiet ? 'bg-mint/60 text-foreground' : RANK_TONE[item.confidence_band],
        )}
      >
        {item.rank}
      </span>
      <span className="min-w-0 flex-1">
        <span className="flex items-baseline justify-between gap-2">
          <span className="truncate font-medium">{item.dma_name}</span>
          <span className="shrink-0 text-sm tabular-nums text-muted-foreground">{item.priority_score.toFixed(1)}</span>
        </span>
        <span className="block truncate text-sm text-muted-foreground">{assessmentLabel(item.assessment)}</span>
        <Factors item={item} />
        {(item.review_required || item.degraded || item.case) && (
          <span className="mt-1.5 flex flex-wrap gap-1">
            {item.review_required ? <ReviewBadge /> : item.degraded ? <DegradedBadge /> : null}
            {item.case && <StatusBadge status={item.case.status} />}
          </span>
        )}
      </span>
      <ChevronRight className="size-4 shrink-0 text-muted-foreground transition-transform duration-150 ease-ui group-hover:translate-x-[3px]" aria-hidden />
    </button>
  )
}

export function Queue() {
  const { data, isLoading, error, refetch } = useQueue()
  const [params, setParams] = useSearchParams()
  const [search, setSearch] = useState('')
  const [reviewOnly, setReviewOnly] = useState(false)
  const narrow = useIsNarrow()
  const navigate = useNavigate()
  const view = params.get('view') === 'map' ? 'map' : 'list'

  const items = useMemo(() => {
    const needle = search.trim().toLowerCase()
    return (data?.items ?? []).filter(
      (item) =>
        (!reviewOnly || item.review_required) &&
        (!needle || `${item.dma_name} ${item.dma_id} ${assessmentLabel(item.assessment)}`.toLowerCase().includes(needle)),
    )
  }, [data, search, reviewOnly])

  const selected = params.get('dma') ?? (narrow ? undefined : items[0]?.dma_id)
  const select = (dmaId: string) => {
    if (narrow) navigate(`/dma/${dmaId}`)
    else setParams({ ...(view === 'map' ? { view } : {}), dma: dmaId }, { replace: true })
  }
  const setView = (next: 'list' | 'map') =>
    setParams({ ...(next === 'map' ? { view: next } : {}), ...(params.get('dma') ? { dma: params.get('dma')! } : {}) }, { replace: true })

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

  return (
    <div className="space-y-4">
      <div>
        <h1 className="text-2xl font-semibold tracking-tight">Priority queue</h1>
        <p className="text-sm text-muted-foreground">What to investigate first. The system recommends; people decide.</p>
      </div>

      <div className="flex flex-wrap items-center gap-3">
        <label className="relative min-w-0 flex-1 basis-56 md:max-w-xs">
          <span className="sr-only md:not-sr-only md:mb-1 md:block md:text-xs md:text-muted-foreground">Search DMAs</span>
          <Search className="pointer-events-none absolute bottom-2.5 left-2.5 size-4 text-muted-foreground" aria-hidden />
          <Input id="queue-search" value={search} onChange={(e) => setSearch(e.target.value)} placeholder="Name or id" className="pl-8" aria-label="Search DMAs" />
        </label>
        <label className="flex min-h-11 items-center gap-2 text-sm">
          <Switch checked={reviewOnly} onCheckedChange={setReviewOnly} /> Review only
        </label>
        <div className="ml-auto flex flex-wrap items-center gap-2">
          <CrewChip />
          <Segmented
            label="View"
            value={view}
            onChange={setView}
            options={[
              { value: 'list', label: (<><List className="size-4" aria-hidden /> List</>) },
              { value: 'map', label: (<><MapIcon className="size-4" aria-hidden /> Map</>) },
            ]}
          />
        </div>
      </div>

      {error ? (
        <ErrorNote error={error} retry={refetch} />
      ) : (
        <div className="grid gap-4 md:grid-cols-[22rem_minmax(0,1fr)] lg:grid-cols-[24rem_minmax(0,1fr)]">
          <div className={cn('min-w-0', view === 'map' ? 'md:col-span-2' : 'md:sticky md:top-20 md:self-start')}>
            {view === 'map' ? (
              <Suspense fallback={<Skeleton className="h-[28rem] w-full" />}>
                <MapView selected={selected} onSelect={select} />
              </Suspense>
            ) : (
              <div onKeyDown={onListKey} aria-label="Ranked DMAs" role="group" className="surface overflow-hidden">
                <p className="flex flex-wrap gap-x-3 border-b bg-muted/50 px-3 py-1.5 text-[11px] text-muted-foreground">
                  <span className="font-medium">Factors</span>
                  <span>F flow</span>
                  <span>P pressure</span>
                  <span>R reports</span>
                  <span>I impact</span>
                </p>
                {isLoading && Array.from({ length: 5 }, (_, i) => <Skeleton key={i} className="m-3 h-12" />)}
                {items.map((item) => (
                  <Row key={item.dma_id} item={item} selected={item.dma_id === selected} onSelect={() => select(item.dma_id)} />
                ))}
                {!isLoading && items.length === 0 && (
                  <Empty title="No DMAs match">Clear the search or the filter.</Empty>
                )}
              </div>
            )}
          </div>

          {/* On a phone the card lives on its own page, so it is not rendered here. */}
          {!narrow && (
            <div id="detail-pane" tabIndex={-1} className={cn('surface min-w-0 p-4 outline-none md:p-5', view === 'map' && 'md:col-span-2')}>
              {selected ? (
                <>
                  <DmaDetail dmaId={selected} />
                  <p className="mt-4 text-sm">
                    <Link to={`/dma/${selected}`} className="link-draw text-primary">
                      Open full page
                    </Link>
                  </p>
                </>
              ) : (
                <Empty title="Select a DMA" />
              )}
            </div>
          )}
        </div>
      )}
    </div>
  )
}
