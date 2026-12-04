import { CartesianGrid, ReferenceArea, ReferenceLine, Scatter, ScatterChart, XAxis, YAxis, ZAxis } from 'recharts'
import type { Band, QueueItem } from '@/api/types'
import { assessmentLabel } from '@/lib/labels'
import { ChartContainer, ChartTooltip } from '@/components/ui/chart'

const BAND_VAR: Record<Band, string> = { high: 'var(--ok)', medium: 'var(--warn)', low: 'var(--risk)' }

interface Point {
  dma_id: string
  name: string
  rank: number
  confidence: number
  priority: number
  impact: number
  assessment: string
  fill: string
  selected: boolean
}

/** A dot with the rank written on it. */
function Dot({ cx = 0, cy = 0, payload }: { cx?: number; cy?: number; payload?: Point }) {
  if (!payload) return null
  const r = payload.selected ? 15 : 12
  return (
    <g style={{ cursor: 'pointer' }}>
      {payload.selected && <circle cx={cx} cy={cy} r={r + 5} fill="none" stroke={payload.fill} strokeOpacity={0.35} strokeWidth={3} />}
      <circle cx={cx} cy={cy} r={r} fill={payload.fill} stroke="#fff" strokeWidth={2} />
      <text x={cx} y={cy + 4} textAnchor="middle" fontSize={11} fontWeight={700} fill="#fff">
        {payload.rank}
      </text>
    </g>
  )
}

/**
 * Priority against confidence: the trade-off the queue makes, in one picture.
 * Top right is "act"; top left is "important but verify first"; the bottom is quiet.
 */
export function MatrixView({ items, selected, onSelect }: { items: QueueItem[]; selected?: string; onSelect: (dmaId: string) => void }) {
  const data: Point[] = items.map((item) => ({
    dma_id: item.dma_id,
    name: item.dma_name,
    rank: item.rank,
    confidence: item.confidence,
    priority: item.priority_score,
    impact: item.factor_breakdown.impact_score ?? 0,
    assessment: item.assessment,
    fill: item.assessment === 'normal' ? 'var(--sky)' : BAND_VAR[item.confidence_band],
    selected: item.dma_id === selected,
  }))
  return (
    <div className="surface overflow-hidden">
      <ChartContainer config={{ priority: { label: 'Priority' } }} className="aspect-auto h-[26rem] w-full p-2">
        <ScatterChart margin={{ top: 20, right: 24, bottom: 28, left: 4 }}>
          <CartesianGrid />
          {/* Shaded: high priority resting on low confidence. Verify before acting. */}
          <ReferenceArea x1={0} x2={0.55} y1={20} y2={100} fill="var(--risk)" fillOpacity={0.06} />
          <ReferenceArea x1={0.8} x2={1} y1={20} y2={100} fill="var(--ok)" fillOpacity={0.07} />
          <ReferenceLine x={0.55} stroke="var(--input)" strokeDasharray="4 4" />
          <ReferenceLine x={0.8} stroke="var(--input)" strokeDasharray="4 4" />
          <XAxis type="number" dataKey="confidence" domain={[0, 1]} ticks={[0, 0.25, 0.55, 0.8, 1]} tickLine={false} label={{ value: 'Confidence', position: 'bottom', offset: 8, fontSize: 12 }} />
          <YAxis type="number" dataKey="priority" domain={[0, 100]} tickLine={false} axisLine={false} label={{ value: 'Priority', angle: -90, position: 'insideLeft', fontSize: 12 }} />
          <ZAxis range={[400, 400]} />
          <ChartTooltip
            cursor={false}
            content={({ payload }) => {
              const point = payload?.[0]?.payload as Point | undefined
              if (!point) return null
              return (
                <div className="rounded-lg border bg-card px-3 py-2 text-xs shadow-lift">
                  <p className="text-sm font-medium">
                    #{point.rank} {point.name}
                  </p>
                  <p className="text-muted-foreground">{assessmentLabel(point.assessment)}</p>
                  <p className="mt-1 tabular-nums">
                    Priority {point.priority.toFixed(1)} · confidence {point.confidence.toFixed(2)}
                  </p>
                </div>
              )
            }}
          />
          <Scatter data={data} shape={<Dot />} onClick={(point: unknown) => onSelect((point as { dma_id: string }).dma_id)} isAnimationActive={false} />
        </ScatterChart>
      </ChartContainer>
      <ul className="flex flex-wrap gap-x-4 gap-y-1 border-t px-3 py-2 text-xs text-muted-foreground">
        <li className="flex items-center gap-1.5">
          <span className="size-2.5 rounded-sm bg-ok/30" aria-hidden /> Act: high priority, high confidence
        </li>
        <li className="flex items-center gap-1.5">
          <span className="size-2.5 rounded-sm bg-risk/30" aria-hidden /> Verify first: high priority, low confidence
        </li>
        <li>Numbers are queue rank</li>
      </ul>
    </div>
  )
}
