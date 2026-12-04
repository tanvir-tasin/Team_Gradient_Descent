import { useEffect, useState } from 'react'
import type { Band, Queue } from '@/api/types'

const KEY = 'nrw.queue.seen'
const ORDER: Record<Band, number> = { low: 0, medium: 1, high: 2 }

export interface Change {
  rank: number // positive: moved up this many places
  confidence: -1 | 0 | 1
  isNew: boolean
}

interface Seen {
  snapshot: string
  items: Record<string, { rank: number; band: Band }>
  changes: Record<string, Change>
}

/**
 * What moved since the ranking the operator last saw. Kept for the browser session, so the
 * markers survive going to the Demo page to replay a scenario and coming back.
 */
export function useRankChanges(queue: Queue | undefined): Record<string, Change> {
  const [changes, setChanges] = useState<Record<string, Change>>({})
  useEffect(() => {
    if (!queue) return
    // A reset restarts snapshot numbers, so the time it was made is part of its identity.
    const id = `${queue.snapshot_id}:${queue.generated_at}`
    let seen: Seen | null = null
    try {
      seen = JSON.parse(sessionStorage.getItem(KEY) ?? 'null')
    } catch {
      seen = null
    }
    if (seen && seen.snapshot === id) {
      setChanges(seen.changes)
      return
    }
    const next: Record<string, Change> = {}
    const items: Seen['items'] = {}
    for (const item of queue.items) {
      items[item.dma_id] = { rank: item.rank, band: item.confidence_band }
      const before = seen?.items[item.dma_id]
      if (!seen) continue
      const rank = before ? before.rank - item.rank : 0
      const confidence = before ? (Math.sign(ORDER[item.confidence_band] - ORDER[before.band]) as -1 | 0 | 1) : 0
      if (rank !== 0 || confidence !== 0 || !before) next[item.dma_id] = { rank, confidence, isNew: !before }
    }
    sessionStorage.setItem(KEY, JSON.stringify({ snapshot: id, items, changes: next } satisfies Seen))
    setChanges(next)
  }, [queue])
  return changes
}
