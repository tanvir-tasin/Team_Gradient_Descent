import { CartesianGrid, Line, LineChart, ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import { useTimeseries } from '@/api/hooks'
import { Empty, ErrorNote } from '@/components/bits'
import { Skeleton } from '@/components/ui/skeleton'

const day = (iso: string) => new Date(iso).toLocaleDateString('en-GB', { day: '2-digit', month: 'short', timeZone: 'UTC' })

export function NightFlowChart({ dmaId }: { dmaId: string }) {
  const { data, isLoading, error, refetch } = useTimeseries(dmaId)
  if (isLoading) return <Skeleton className="h-52 w-full" />
  if (error) return <ErrorNote error={error} retry={refetch} />
  if (!data || data.points.length === 0) return <Empty title="No readings yet" />

  // Generated and real readings are drawn as separate lines so the difference is visible.
  const firstReal = data.points.findIndex((p) => !p.is_generated)
  const rows = data.points.map((p, index) => ({
    date: day(p.ts),
    generated: p.is_generated || index === firstReal ? p.night_flow_kl_h : null,
    real: p.is_generated ? null : p.night_flow_kl_h,
  }))
  return (
    <figure>
      <div className="h-52 w-full">
        <ResponsiveContainer width="100%" height="100%">
          <LineChart data={rows} margin={{ top: 8, right: 8, bottom: 0, left: 0 }}>
            <CartesianGrid stroke="var(--border)" strokeDasharray="3 3" vertical={false} />
            <XAxis dataKey="date" tick={{ fontSize: 12 }} interval="preserveStartEnd" minTickGap={32} />
            <YAxis tick={{ fontSize: 12 }} domain={['auto', 'auto']} width={44} tickFormatter={(value: number) => String(Number(value.toFixed(2)))} />
            <Tooltip contentStyle={{ fontSize: 12, borderRadius: 8 }} />
            {data.baseline && (
              <ReferenceLine
                y={data.baseline.night_flow_kl_h}
                stroke="var(--muted-foreground)"
                strokeDasharray="4 4"
                label={{ value: 'baseline', fontSize: 12, position: 'insideTopLeft' }}
              />
            )}
            <Line name="Generated baseline" dataKey="generated" stroke="var(--muted-foreground)" dot={false} strokeWidth={1.5} isAnimationActive={false} />
            <Line name="Real reading" dataKey="real" stroke="var(--primary)" strokeWidth={2.5} dot={{ r: 3 }} isAnimationActive={false} />
          </LineChart>
        </ResponsiveContainer>
      </div>
      <figcaption className="mt-1 text-xs text-muted-foreground">
        Night flow, kL/h · grey generated baseline · blue real readings
      </figcaption>
    </figure>
  )
}
