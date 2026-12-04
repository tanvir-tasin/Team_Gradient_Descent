import { useLayoutEffect, useMemo, useRef, useState } from 'react'
import type { Band, QueueItem } from '@/api/types'
import { assessmentLabel } from '@/lib/labels'
import { Tooltip, TooltipContent, TooltipTrigger } from '@/components/ui/tooltip'

const BAND_VAR: Record<Band, string> = { high: 'var(--ok)', medium: 'var(--warn)', low: 'var(--risk)' }
const R = 13 // dot radius
const SPACE = 2 * R + 5 // closest two dot centres may sit
const X_TICKS = [0, 0.25, 0.55, 0.8, 1]
const Y_TICKS = [0, 25, 50, 75, 100]

interface Box {
  left: number
  top: number
  width: number
  height: number
}

interface Dot {
  item: QueueItem
  /** Where the values really are. */
  tx: number
  ty: number
  /** Where the dot is drawn once it has been moved clear of its neighbours. */
  x: number
  y: number
}

/**
 * Quiet DMAs share almost the same score, so their dots would land on top of each other.
 * Each pair that collides is pushed apart until none do; a thin line then ties a moved dot
 * back to its exact position.
 */
function spread(items: QueueItem[], box: Box, sideways: number): Dot[] {
  const dots = items.map((item, index) => {
    const tx = box.left + item.confidence * box.width
    const ty = box.top + (1 - Math.min(100, item.priority_score) / 100) * box.height
    // A small fixed nudge gives identical points a direction to part in.
    const angle = index * 2.4
    return { item, tx, ty, x: tx + Math.cos(angle) * 0.5, y: ty + Math.sin(angle) * 0.5 }
  })
  const clamp = (dot: Dot) => {
    dot.x = Math.min(box.left + box.width - R, Math.max(box.left + R, dot.x))
    dot.y = Math.min(box.top + box.height - R, Math.max(box.top + R, dot.y))
  }
  dots.forEach(clamp)
  for (let pass = 0; pass < 260; pass++) {
    let moved = false
    // A gentle pull home keeps a crowd in a tight cluster instead of a long row; the last
    // passes drop it so nothing is left touching.
    if (pass < 220) {
      for (const dot of dots) {
        dot.x += (dot.tx - dot.x) * 0.06
        dot.y += (dot.ty - dot.y) * 0.06
      }
    }
    for (let a = 0; a < dots.length; a++) {
      for (let b = a + 1; b < dots.length; b++) {
        const dx = dots[b].x - dots[a].x
        const dy = dots[b].y - dots[a].y
        const distance = Math.hypot(dx, dy) || 0.01
        if (distance >= SPACE) continue
        const push = (SPACE - distance) / 2
        // On a wide chart there is more room across than up, so dots part sideways first.
        const ux = (dx / distance) * sideways
        const uy = dy / distance
        dots[a].x -= ux * push
        dots[a].y -= uy * push
        dots[b].x += ux * push
        dots[b].y += uy * push
        moved = true
      }
    }
    dots.forEach(clamp)
    if (!moved && pass >= 220) break
  }
  return dots
}

function useWidth() {
  const ref = useRef<HTMLDivElement>(null)
  const [width, setWidth] = useState(0)
  useLayoutEffect(() => {
    if (!ref.current) return
    const observer = new ResizeObserver(([entry]) => setWidth(Math.round(entry.contentRect.width)))
    observer.observe(ref.current)
    return () => observer.disconnect()
  }, [])
  return { ref, width }
}

/**
 * Priority against confidence: the trade-off the queue makes, in one picture.
 * Top right is "act"; top left is "important but verify first"; the bottom is quiet.
 */
export function MatrixView({ items, selected, onSelect }: { items: QueueItem[]; selected?: string; onSelect: (dmaId: string) => void }) {
  const { ref, width } = useWidth()
  const height = width < 520 ? 360 : 440
  const box = useMemo<Box>(() => ({ left: 44, top: 28, width: Math.max(0, width - 44 - 20), height: height - 28 - 44 }), [width, height])
  const dots = useMemo(() => (box.width > 0 ? spread(items, box, width < 520 ? 0.8 : 1.4) : []), [items, box, width])
  const x = (confidence: number) => box.left + confidence * box.width
  const y = (priority: number) => box.top + (1 - priority / 100) * box.height
  const bottom = box.top + box.height
  // The selected dot is drawn last so its ring is never covered.
  const ordered = [...dots].sort((a, b) => Number(a.item.dma_id === selected) - Number(b.item.dma_id === selected))
  return (
    <div className="surface overflow-hidden">
      <div ref={ref} className="w-full">
        {width > 0 && (
          <svg width={width} height={height} role="group" aria-label="Priority against confidence for each DMA" className="block select-none">
            <rect x={x(0)} y={y(100)} width={x(0.55) - x(0)} height={y(20) - y(100)} fill="var(--risk)" fillOpacity={0.06} />
            <rect x={x(0.8)} y={y(100)} width={x(1) - x(0.8)} height={y(20) - y(100)} fill="var(--ok)" fillOpacity={0.08} />
            <text x={x(0) + 8} y={y(100) + 16} fontSize={11} fontWeight={600} fill="var(--risk)">
              Verify first
            </text>
            <text x={x(1) - 8} y={y(100) + 16} fontSize={11} fontWeight={600} fill="var(--ok)" textAnchor="end">
              Act
            </text>
            {Y_TICKS.map((tick) => (
              <g key={tick}>
                <line x1={box.left} x2={box.left + box.width} y1={y(tick)} y2={y(tick)} stroke="var(--border)" strokeDasharray={tick === 0 ? undefined : '3 3'} />
                <text x={box.left - 8} y={y(tick) + 4} fontSize={11} textAnchor="end" fill="var(--muted-foreground)">
                  {tick}
                </text>
              </g>
            ))}
            {X_TICKS.map((tick) => (
              <g key={tick}>
                {(tick === 0.55 || tick === 0.8) && <line x1={x(tick)} x2={x(tick)} y1={box.top} y2={bottom} stroke="var(--input)" strokeDasharray="4 4" />}
                <text x={x(tick)} y={bottom + 16} fontSize={11} textAnchor="middle" fill="var(--muted-foreground)">
                  {tick}
                </text>
              </g>
            ))}
            <text x={box.left + box.width / 2} y={height - 8} fontSize={12} textAnchor="middle" fill="var(--muted-foreground)">
              Confidence
            </text>
            <text x={12} y={box.top + box.height / 2} fontSize={12} textAnchor="middle" fill="var(--muted-foreground)" transform={`rotate(-90 12 ${box.top + box.height / 2})`}>
              Priority
            </text>

            {dots.map((dot) =>
              Math.hypot(dot.x - dot.tx, dot.y - dot.ty) > 5 ? (
                <g key={dot.item.dma_id} aria-hidden>
                  <line x1={dot.tx} y1={dot.ty} x2={dot.x} y2={dot.y} stroke="var(--muted-foreground)" strokeOpacity={0.55} />
                  <circle cx={dot.tx} cy={dot.ty} r={2.5} fill="var(--muted-foreground)" />
                </g>
              ) : null,
            )}
            {ordered.map(({ item, x: cx, y: cy }) => {
              const fill = item.assessment === 'normal' ? 'var(--sky)' : BAND_VAR[item.confidence_band]
              const active = item.dma_id === selected
              return (
                <Tooltip key={item.dma_id}>
                  <TooltipTrigger asChild>
                    <g
                      role="button"
                      tabIndex={0}
                      data-matrix-dot={item.dma_id}
                      aria-pressed={active}
                      aria-label={`Rank ${item.rank}, ${item.dma_name}: priority ${item.priority_score.toFixed(1)}, confidence ${item.confidence.toFixed(2)}`}
                      onClick={() => onSelect(item.dma_id)}
                      onKeyDown={(event) => {
                        if (event.key === 'Enter' || event.key === ' ') {
                          event.preventDefault()
                          onSelect(item.dma_id)
                        }
                      }}
                      className="group cursor-pointer outline-none"
                      style={{ transform: `translate(${cx}px, ${cy}px)`, transition: 'transform 320ms var(--ease-enter)' }}
                    >
                      <circle r={R + 3} fill="transparent" />
                      {active && <circle r={R + 4} fill="none" stroke={fill} strokeOpacity={0.4} strokeWidth={3} />}
                      <circle r={R} fill={fill} stroke="#fff" strokeWidth={2} className="transition-transform duration-150 ease-ui group-hover:scale-110 group-focus-visible:scale-110" />
                      <circle r={R + 4} fill="none" stroke="var(--ring)" strokeWidth={2} className="opacity-0 group-focus-visible:opacity-100" />
                      <text y={4} textAnchor="middle" fontSize={11} fontWeight={700} fill="#fff" pointerEvents="none">
                        {item.rank}
                      </text>
                    </g>
                  </TooltipTrigger>
                  <TooltipContent>
                    <p className="font-medium">
                      #{item.rank} {item.dma_name}
                    </p>
                    <p className="opacity-80">{assessmentLabel(item.assessment)}</p>
                    <p className="tabular-nums">
                      Priority {item.priority_score.toFixed(1)} · confidence {item.confidence.toFixed(2)}
                    </p>
                  </TooltipContent>
                </Tooltip>
              )
            })}
          </svg>
        )}
      </div>
      <p className="border-t px-3 py-2 text-xs text-muted-foreground">Numbers are queue rank. A line ties a dot to its exact position when dots would overlap.</p>
    </div>
  )
}
