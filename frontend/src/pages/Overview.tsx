// Pattern 4, Dashboard / Overview: how the system and the queue stand, at a glance.
// Built from shadcn/ui cards, tabs, charts, progress bars, badges, tooltips and scroll areas.

import { lazy, Suspense, useState, type ReactNode } from 'react'
import { Link } from 'react-router-dom'
import {
  Activity, AlertTriangle, ArrowUpRight, BellRing, CircleCheck, ClipboardList, Gauge, Radio, ScanSearch, Users,
} from 'lucide-react'
import { Area, AreaChart, Bar, BarChart, CartesianGrid, Cell, XAxis, YAxis } from 'recharts'
import { useCases, useCrewPlan, useHealth, useOverview, useQueue, type OverviewData } from '@/api/hooks'
import type { Band, QueueItem } from '@/api/types'
import { humanise, localTime, statusLabel } from '@/lib/labels'
import { ErrorNote } from '@/components/bits'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Card, CardAction, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import { ChartContainer, ChartLegend, ChartLegendContent, ChartTooltip, ChartTooltipContent, type ChartConfig } from '@/components/ui/chart'
import { Progress } from '@/components/ui/progress'
import { ScrollArea } from '@/components/ui/scroll-area'
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/components/ui/select'
import { Skeleton } from '@/components/ui/skeleton'
import { Tabs, TabsContent, TabsList, TabsTrigger } from '@/components/ui/tabs'
import { Tooltip, TooltipContent, TooltipTrigger } from '@/components/ui/tooltip'
import { cn } from '@/lib/utils'

const NightFlowChart = lazy(() => import('@/components/NightFlowChart').then((m) => ({ default: m.NightFlowChart })))

type Tone = 'ok' | 'warn' | 'risk' | 'plain'
const TONE_TEXT: Record<Tone, string> = { ok: 'text-ok', warn: 'text-warn', risk: 'text-risk', plain: 'text-foreground' }
const TONE_SOFT: Record<Tone, string> = { ok: 'bg-ok-soft text-ok', warn: 'bg-warn-soft text-warn', risk: 'bg-risk-soft text-risk', plain: 'bg-accent text-accent-foreground' }
const TONE_VAR: Record<Tone, string> = { ok: 'var(--ok)', warn: 'var(--warn)', risk: 'var(--risk)', plain: 'var(--deep)' }
const BAND_VAR: Record<Band, string> = { high: 'var(--ok)', medium: 'var(--warn)', low: 'var(--risk)' }

const toneOf = (status: string): Tone =>
  (({ ok: 'ok', live: 'ok', primary: 'ok', normal: 'ok', degraded: 'warn', stale: 'warn', pending: 'warn', warning: 'warn', fallback: 'risk', down: 'risk', offline: 'risk', unavailable: 'risk', critical: 'risk' }) as Record<string, Tone>)[status] ?? 'plain'

function StatusPill({ status }: { status: string }) {
  const tone = toneOf(status)
  return (
    <span className={cn('inline-flex items-center gap-1.5 rounded-full px-2 py-0.5 text-xs font-medium', TONE_SOFT[tone])}>
      <span className="size-1.5 rounded-full bg-current" aria-hidden />
      {humanise(status)}
    </span>
  )
}

/** A headline number with its icon, a line of context and the trend across recent rankings. */
function Kpi({
  icon: Icon, label, value, hint, tone, trend, to,
}: {
  icon: typeof Activity; label: string; value: ReactNode; hint: string; tone: Tone; trend?: number[]; to?: string
}) {
  const body = (
    <Card className={cn('h-full gap-0 py-4', to && 'lift')}>
      <CardContent className="flex items-start justify-between gap-3 px-4">
        <div className="min-w-0">
          <p className="text-xs font-medium text-muted-foreground">{label}</p>
          <p className={cn('mt-1 text-2xl font-semibold tracking-tight tabular-nums sm:text-3xl', TONE_TEXT[tone])}>{value}</p>
          <p className="mt-0.5 text-xs text-muted-foreground">{hint}</p>
        </div>
        <span className={cn('hidden size-9 shrink-0 place-items-center rounded-xl sm:grid', TONE_SOFT[tone])}>
          <Icon className="size-4.5" aria-hidden />
        </span>
      </CardContent>
      {trend && trend.length > 1 && (
        <div className="mt-2 h-9 px-1" aria-hidden>
          <ChartContainer config={{ v: { color: TONE_VAR[tone] } }} className="aspect-auto h-full w-full">
            <AreaChart data={trend.map((v, i) => ({ i, v }))} margin={{ top: 4, right: 0, bottom: 0, left: 0 }}>
              <Area dataKey="v" type="monotone" stroke="var(--color-v)" fill="var(--color-v)" fillOpacity={0.14} strokeWidth={2} isAnimationActive={false} />
            </AreaChart>
          </ChartContainer>
        </div>
      )}
    </Card>
  )
  return to ? <Link to={to} className="block rounded-xl">{body}</Link> : body
}

const shortName = (item: QueueItem) => item.dma_id.replace('DMA-', '')

function PriorityChart({ items }: { items: QueueItem[] }) {
  const data = items.map((item) => ({
    name: shortName(item),
    full: item.dma_name,
    priority: item.priority_score,
    fill: item.assessment === 'normal' ? 'var(--sky)' : BAND_VAR[item.confidence_band],
  }))
  return (
    <ChartContainer config={{ priority: { label: 'Priority', color: 'var(--deep)' } }} className="aspect-auto h-72 w-full">
      <BarChart data={data} layout="vertical" margin={{ left: 4, right: 16 }}>
        <CartesianGrid horizontal={false} />
        <XAxis type="number" domain={[0, 100]} tickLine={false} axisLine={false} />
        <YAxis type="category" dataKey="name" width={64} tickLine={false} axisLine={false} />
        <ChartTooltip cursor={false} content={<ChartTooltipContent labelFormatter={(_, rows) => rows?.[0]?.payload?.full} />} />
        <Bar dataKey="priority" radius={6} barSize={18}>
          {data.map((row) => (
            <Cell key={row.name} fill={row.fill} />
          ))}
        </Bar>
      </BarChart>
    </ChartContainer>
  )
}

const TREND_CONFIG = {
  high: { label: 'High', color: 'var(--ok)' },
  medium: { label: 'Medium', color: 'var(--warn)' },
  low: { label: 'Low', color: 'var(--risk)' },
} satisfies ChartConfig

function ConfidenceTrend({ trend }: { trend: OverviewData['trend'] }) {
  if (trend.length < 2) {
    return <p className="grid h-72 place-items-center text-sm text-muted-foreground">The trend appears after the queue has been re-scored at least once.</p>
  }
  const data = trend.map((t) => ({ ...t, label: `#${t.snapshot_id}` }))
  return (
    <ChartContainer config={TREND_CONFIG} className="aspect-auto h-72 w-full">
      <AreaChart data={data} margin={{ left: -16, right: 8 }}>
        <CartesianGrid vertical={false} />
        <XAxis dataKey="label" tickLine={false} axisLine={false} />
        <YAxis allowDecimals={false} tickLine={false} axisLine={false} />
        <ChartTooltip content={<ChartTooltipContent labelFormatter={(_, rows) => `Ranking ${rows?.[0]?.payload?.label} · ${humanise(String(rows?.[0]?.payload?.trigger ?? '')).toLowerCase()}`} />} />
        <ChartLegend content={<ChartLegendContent />} />
        {(['low', 'medium', 'high'] as const).map((band) => (
          <Area key={band} dataKey={band} stackId="bands" type="monotone" stroke={`var(--color-${band})`} fill={`var(--color-${band})`} fillOpacity={0.35} isAnimationActive={false} />
        ))}
      </AreaChart>
    </ChartContainer>
  )
}

const REPORT_CONFIG = {
  raw: { label: 'Received', color: 'var(--sky)' },
  distinct: { label: 'Distinct signals', color: 'var(--deep)' },
} satisfies ChartConfig

function ReportsChart({ reports }: { reports: OverviewData['reports'] }) {
  if (reports.by_dma.length === 0) {
    return <p className="grid h-72 place-items-center text-sm text-muted-foreground">No citizen reports in the last 24 hours.</p>
  }
  return (
    <div className="space-y-3">
      <ChartContainer config={REPORT_CONFIG} className="aspect-auto h-60 w-full">
        <BarChart data={reports.by_dma.map((r) => ({ ...r, name: r.dma_id.replace('DMA-', '') }))} margin={{ left: -16, right: 8 }}>
          <CartesianGrid vertical={false} />
          <XAxis dataKey="name" tickLine={false} axisLine={false} />
          <YAxis allowDecimals={false} tickLine={false} axisLine={false} />
          <ChartTooltip content={<ChartTooltipContent />} />
          <ChartLegend content={<ChartLegendContent />} />
          <Bar dataKey="raw" fill="var(--color-raw)" radius={6} />
          <Bar dataKey="distinct" fill="var(--color-distinct)" radius={6} />
        </BarChart>
      </ChartContainer>
      <div className="flex flex-wrap gap-1.5">
        {Object.entries(reports.by_channel).map(([channel, count]) => (
          <Badge key={channel} variant="secondary">
            {humanise(channel)} · {count}
          </Badge>
        ))}
      </div>
    </div>
  )
}

const SEVERITY_ICON = { critical: AlertTriangle, warning: AlertTriangle, info: BellRing } as const

function Alerts({ alerts }: { alerts: OverviewData['alerts'] }) {
  if (!alerts.available) {
    return <p className="px-4 py-8 text-center text-sm text-muted-foreground">Alert service unreachable. Check Prometheus.</p>
  }
  if (alerts.items.length === 0) {
    return (
      <div className="flex flex-col items-center gap-2 px-4 py-10 text-center">
        <CircleCheck className="size-8 text-ok" aria-hidden />
        <p className="text-sm font-medium">No alerts firing</p>
      </div>
    )
  }
  return (
    <ScrollArea className="max-h-80">
      <ul className="divide-y">
        {alerts.items.map((alert) => {
          const Icon = SEVERITY_ICON[alert.severity as keyof typeof SEVERITY_ICON] ?? BellRing
          const tone = toneOf(alert.severity)
          return (
            <li key={alert.name + alert.summary} className="enter-fade flex gap-3 px-4 py-3">
              <span className={cn('grid size-8 shrink-0 place-items-center rounded-lg', TONE_SOFT[tone])}>
                <Icon className="size-4" aria-hidden />
              </span>
              <div className="min-w-0">
                <p className="flex flex-wrap items-center gap-x-2 text-sm font-medium">
                  {alert.name.replace(/([a-z])([A-Z])/g, '$1 $2')}
                  {alert.state === 'pending' && <Badge variant="outline">Pending</Badge>}
                </p>
                <p className="text-sm text-muted-foreground">{alert.summary}</p>
              </div>
            </li>
          )
        })}
      </ul>
    </ScrollArea>
  )
}

function Row({ name, status, note, help }: { name: string; status: string; note?: string; help?: string }) {
  const line = (
    <li className="flex min-h-11 items-center justify-between gap-3 px-4 py-2 text-sm transition-colors duration-150 hover:bg-muted/60">
      <span className="min-w-0 truncate">{name}</span>
      <span className="flex shrink-0 items-center gap-2 text-xs text-muted-foreground">
        {note}
        <StatusPill status={status} />
      </span>
    </li>
  )
  if (!help) return line
  return (
    <Tooltip>
      <TooltipTrigger asChild>{line}</TooltipTrigger>
      <TooltipContent side="left">{help}</TooltipContent>
    </Tooltip>
  )
}

const ROLES: [string, string, string][] = [
  ['temporal', 'Flow readings role', 'Compares each DMA with its own baseline'],
  ['hydraulic', 'Pressure and work-order role', 'Pressure events, work-order age, feed freshness'],
  ['citizen', 'Citizen reports role', 'Places and deduplicates reports'],
  ['impact', 'Impact role', 'Loss size, critical sites, population, SLA'],
]

export function Overview() {
  const health = useHealth()
  const queue = useQueue()
  const overview = useOverview()
  const cases = useCases()
  const crews = useCrewPlan()
  const [flowDma, setFlowDma] = useState<string | undefined>()

  if (health.error || overview.error) return <ErrorNote error={health.error ?? overview.error} retry={() => { health.refetch(); overview.refetch() }} />
  if (!health.data || !queue.data || !overview.data) {
    return (
      <div className="space-y-4">
        <Skeleton className="h-10 w-48" />
        <div className="grid grid-cols-2 gap-3 lg:grid-cols-5">{Array.from({ length: 5 }, (_, i) => <Skeleton key={i} className="h-28" />)}</div>
        <Skeleton className="h-80 w-full" />
      </div>
    )
  }

  const h = health.data
  const o = overview.data
  const items = queue.data.items
  const review = items.filter((i) => i.review_required).length
  const degraded = items.filter((i) => i.degraded).length
  const unusual = items.filter((i) => i.assessment !== 'normal').length
  const openCases = (cases.data ?? []).filter((c) => c.is_open)
  const components = [h.components.database?.status, h.components.intelligence?.status, h.ingest?.status, ...Object.values(h.roles ?? {})]
  const healthy = components.filter((s) => s === 'ok').length
  const series = (key: 'unusual' | 'review' | 'degraded') => o.trend.map((t) => t[key])
  const selectedFlow = flowDma ?? items[0]?.dma_id
  const totalSlots = (crews.data?.available_crews ?? []).reduce((n, c) => n + c.max_jobs_per_shift, 0)
  const usedSlots = crews.data?.suggested.length ?? 0
  const host = window.location.hostname
  const caseTotal = Object.values(o.cases.by_status).reduce((a, b) => a + b, 0)

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <h1 className="text-2xl font-semibold tracking-tight">Overview</h1>
          <p className="text-sm text-muted-foreground">Data as of {localTime(queue.data.as_of)}</p>
        </div>
        <div className="flex flex-wrap gap-2">
          <Button asChild variant="outline" size="sm">
            <a href={`http://${host}:3001`} target="_blank" rel="noreferrer">
              <Gauge aria-hidden /> Open Grafana <ArrowUpRight aria-hidden />
            </a>
          </Button>
          <Button asChild variant="outline" size="sm">
            <a href={`http://${host}:9090/alerts`} target="_blank" rel="noreferrer">
              <BellRing aria-hidden /> Alert rules <ArrowUpRight aria-hidden />
            </a>
          </Button>
        </div>
      </div>

      <div className="grid grid-cols-2 gap-3 lg:grid-cols-5">
        <Kpi icon={Activity} label="System" value={humanise(h.status === 'ok' ? 'normal' : h.status)} hint={`${healthy} of ${components.length} components ok`} tone={toneOf(h.status)} />
        <Kpi icon={ScanSearch} label="Unusual patterns" value={unusual} hint={`of ${items.length} DMAs`} tone={unusual ? 'warn' : 'ok'} trend={series('unusual')} to="/" />
        <Kpi icon={AlertTriangle} label="Need review" value={review} hint={queue.data.ranker === 'fallback' ? 'fallback ranker in use' : 'human decision first'} tone={review ? 'risk' : 'ok'} trend={series('review')} to="/" />
        <Kpi icon={Radio} label="On degraded data" value={degraded} hint="stale, flagged or missing" tone={degraded ? 'warn' : 'ok'} trend={series('degraded')} />
        <div className="col-span-2 lg:col-span-1">
          <Kpi icon={ClipboardList} label="Open cases" value={openCases.length} hint={`${caseTotal} in total`} tone="plain" to="/cases" />
        </div>
      </div>

      <div className="grid gap-4 lg:grid-cols-3">
        <Card className="lg:col-span-2">
          <Tabs defaultValue="priority" className="gap-0">
            <CardHeader className="flex flex-col gap-3 pb-3 md:flex-row md:items-center md:justify-between">
              <CardTitle>Queue and signals</CardTitle>
              <div className="max-w-full overflow-x-auto">
                <TabsList>
                  <TabsTrigger value="priority">Priority</TabsTrigger>
                  <TabsTrigger value="confidence">Confidence</TabsTrigger>
                  <TabsTrigger value="flow">Night flow</TabsTrigger>
                  <TabsTrigger value="reports">Reports</TabsTrigger>
                </TabsList>
              </div>
            </CardHeader>
            <CardContent>
              <TabsContent value="priority">
                <PriorityChart items={items} />
              </TabsContent>
              <TabsContent value="confidence">
                <ConfidenceTrend trend={o.trend} />
              </TabsContent>
              <TabsContent value="flow" className="space-y-3">
                <Select value={selectedFlow} onValueChange={setFlowDma}>
                  <SelectTrigger className="w-full sm:w-72" aria-label="DMA">
                    <SelectValue />
                  </SelectTrigger>
                  <SelectContent>
                    {items.map((item) => (
                      <SelectItem key={item.dma_id} value={item.dma_id}>
                        #{item.rank} {item.dma_name}
                      </SelectItem>
                    ))}
                  </SelectContent>
                </Select>
                <Suspense fallback={<Skeleton className="h-52 w-full" />}>{selectedFlow && <NightFlowChart dmaId={selectedFlow} />}</Suspense>
              </TabsContent>
              <TabsContent value="reports">
                <ReportsChart reports={o.reports} />
              </TabsContent>
            </CardContent>
          </Tabs>
        </Card>

        <Card className="gap-0 pb-0">
          <CardHeader className="pb-3">
            <CardTitle>Active alerts</CardTitle>
            <CardDescription>From Prometheus</CardDescription>
            {o.alerts.items.length > 0 && (
              <CardAction>
                <Badge variant="destructive">{o.alerts.items.length}</Badge>
              </CardAction>
            )}
          </CardHeader>
          <CardContent className="border-t px-0">
            <Alerts alerts={o.alerts} />
          </CardContent>
        </Card>
      </div>

      <div className="grid gap-4 lg:grid-cols-3">
        <Card className="gap-0 pb-0">
          <CardHeader className="pb-3">
            <CardTitle>Services and roles</CardTitle>
            <CardAction>
              <Badge variant="outline">Policy v{h.policy_version}</Badge>
            </CardAction>
          </CardHeader>
          <CardContent className="border-t px-0">
            <ul className="divide-y">
              <Row name="Database" status={h.components.database?.status ?? 'unknown'} />
              <Row name="Intelligence service" status={h.components.intelligence?.status ?? 'unknown'} help={o.scoring_ms.total ? `Last scoring run took ${Math.round(o.scoring_ms.total)} ms` : undefined} />
              <Row name="Data ingest" status={h.ingest?.status ?? 'unknown'} />
              {ROLES.map(([role, name, help]) => (
                <Row key={role} name={name} status={h.roles?.[role] ?? 'unknown'} help={help} />
              ))}
            </ul>
          </CardContent>
        </Card>

        <Card className="gap-0 pb-0">
          <CardHeader className="pb-3">
            <CardTitle>Sensors and crews</CardTitle>
            <CardDescription>
              {h.feeds?.length ?? 0} of {items.length} DMAs have a pressure sensor
            </CardDescription>
          </CardHeader>
          <CardContent className="border-t px-0">
            <ul className="divide-y">
              {(h.feeds ?? []).map((feed) => (
                <Row
                  key={feed.sensor_id}
                  name={feed.dma_id}
                  status={feed.feed_status}
                  note={feed.feed_status !== 'live' && feed.age_minutes !== null ? `${feed.age_minutes} min` : undefined}
                  help={feed.sensor_id}
                />
              ))}
            </ul>
            <div className="space-y-2 border-t px-4 py-3">
              <p className="flex items-center justify-between text-sm">
                <span className="flex items-center gap-2">
                  <Users className="size-4 text-primary" aria-hidden /> Crew slots suggested
                </span>
                <span className="font-medium tabular-nums">
                  {usedSlots} of {totalSlots}
                </span>
              </p>
              <Progress value={totalSlots ? (usedSlots / totalSlots) * 100 : 0} aria-label="Crew slots suggested" />
              <p className="text-xs text-muted-foreground">
                {(crews.data?.available_crews ?? []).map((c) => c.crew_name).join(', ') || 'No crew on shift'}
                {crews.data && crews.data.unavailable_crews.length > 0 && ` · ${crews.data.unavailable_crews.length} unavailable`}
              </p>
            </div>
          </CardContent>
        </Card>

        <Card className="gap-0 pb-0">
          <Tabs defaultValue="cases" className="gap-0">
            <CardHeader className="pb-3">
              <CardTitle>Recent activity</CardTitle>
              <CardAction>
                <TabsList>
                  <TabsTrigger value="cases">Cases</TabsTrigger>
                  <TabsTrigger value="ingest">Ingest</TabsTrigger>
                </TabsList>
              </CardAction>
            </CardHeader>
            <CardContent className="border-t px-0">
              <TabsContent value="cases">
                <ScrollArea className="max-h-64">
                  {caseTotal > 0 && (
                    <div className="flex flex-wrap gap-1.5 border-b px-4 py-3">
                      {Object.entries(o.cases.by_status).map(([status, count]) => (
                        <Badge key={status} variant="secondary">
                          {statusLabel(status)} · {count}
                        </Badge>
                      ))}
                    </div>
                  )}
                  <ul className="divide-y">
                    {o.cases.recent.map((event, index) => (
                      <li key={index} className="px-4 py-2.5 text-sm">
                        <span className="font-medium">{event.case_ref}</span>{' '}
                        <span className="text-muted-foreground">
                          {humanise(event.event_type).toLowerCase()} · {humanise(event.actor_role).toLowerCase()}
                        </span>
                        <span className="block text-xs text-muted-foreground">{event.dma_id}</span>
                      </li>
                    ))}
                    {o.cases.recent.length === 0 && <li className="px-4 py-8 text-center text-sm text-muted-foreground">No case activity yet</li>}
                  </ul>
                </ScrollArea>
              </TabsContent>
              <TabsContent value="ingest">
                <ScrollArea className="max-h-64">
                  <ul className="divide-y">
                    {o.ingest.recent.map((batch) => (
                      <li key={batch.batch_id} className="flex items-center justify-between gap-3 px-4 py-2.5 text-sm">
                        <span className="min-w-0 truncate">
                          {humanise(batch.entity)}
                          <span className="block text-xs text-muted-foreground">{humanise(batch.source)}</span>
                        </span>
                        <span className="flex shrink-0 gap-1.5">
                          <Badge variant="secondary">{batch.accepted} in</Badge>
                          {batch.rejected > 0 && <Badge variant="destructive">{batch.rejected} rejected</Badge>}
                        </span>
                      </li>
                    ))}
                    {o.ingest.recent.length === 0 && <li className="px-4 py-8 text-center text-sm text-muted-foreground">Nothing ingested yet</li>}
                  </ul>
                </ScrollArea>
              </TabsContent>
            </CardContent>
          </Tabs>
        </Card>
      </div>
    </div>
  )
}
