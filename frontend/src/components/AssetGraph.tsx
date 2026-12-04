import { useDmaContext, type DmaContext } from '@/api/hooks'
import { humanise } from '@/lib/labels'
import { Skeleton } from '@/components/ui/skeleton'

const KIND: Record<string, { label: string; colour: string }> = {
  sensor: { label: 'Sensor', colour: '#3368a0' },
  work_order: { label: 'Work order', colour: '#9a6a00' },
  pressure_event: { label: 'Pressure event', colour: '#b3261e' },
  site: { label: 'Critical site', colour: '#1f7a4d' },
  crew: { label: 'Crew in zone', colour: '#66a3bf' },
  landmark: { label: 'Landmark', colour: '#4b6785' },
  neighbour: { label: 'Same-zone DMA', colour: '#1d3b5c' },
}

/** The DMA in the middle, everything attached to it around the edge. */
function Radial({ graph }: { graph: DmaContext['graph'] }) {
  const size = 280
  const centre = size / 2
  const radius = 104
  return (
    <svg viewBox={`0 0 ${size} ${size}`} className="mx-auto w-full max-w-xs" role="img" aria-label={`${graph.nodes.length} assets connected to ${graph.center.label}`}>
      {graph.nodes.map((node, index) => {
        const angle = (index / graph.nodes.length) * 2 * Math.PI - Math.PI / 2
        const x = centre + radius * Math.cos(angle)
        const y = centre + radius * Math.sin(angle)
        return (
          <g key={node.id}>
            <line x1={centre} y1={centre} x2={x} y2={y} stroke="var(--border)" strokeWidth="1.5" />
            <circle cx={x} cy={y} r="9" fill={KIND[node.kind]?.colour ?? '#4b6785'} stroke="#fff" strokeWidth="2">
              <title>{`${KIND[node.kind]?.label ?? node.kind}: ${node.label}${node.status ? ` (${humanise(node.status).toLowerCase()})` : ''}`}</title>
            </circle>
          </g>
        )
      })}
      <circle cx={centre} cy={centre} r="24" fill="var(--deep)" />
      <text x={centre} y={centre + 4} textAnchor="middle" fontSize="10" fontWeight="600" fill="#fff">
        DMA
      </text>
    </svg>
  )
}

export function AssetGraph({ dmaId }: { dmaId: string }) {
  const { data, isLoading } = useDmaContext(dmaId)
  if (isLoading || !data) return <Skeleton className="h-56 w-full" />
  const groups = Object.entries(KIND)
    .map(([kind, meta]) => ({ ...meta, kind, nodes: data.graph.nodes.filter((n) => n.kind === kind) }))
    .filter((group) => group.nodes.length > 0)
  return (
    <div className="grid gap-4 sm:grid-cols-[minmax(0,14rem)_minmax(0,1fr)] sm:items-center">
      <Radial graph={data.graph} />
      <ul className="space-y-2 text-sm">
        {groups.map((group) => (
          <li key={group.kind} className="flex gap-2">
            <span className="mt-1.5 size-2.5 shrink-0 rounded-full" style={{ background: group.colour }} aria-hidden />
            <span className="min-w-0">
              <span className="font-medium">{group.label}</span>
              <span className="block text-muted-foreground">
                {group.nodes.map((n) => `${n.label}${n.status ? ` (${humanise(n.status).toLowerCase()})` : ''}`).join(', ')}
              </span>
            </span>
          </li>
        ))}
        {data.neighbour_hint && <li className="rounded-lg bg-warn-soft px-3 py-2 text-warn">{data.neighbour_hint}</li>}
      </ul>
    </div>
  )
}
