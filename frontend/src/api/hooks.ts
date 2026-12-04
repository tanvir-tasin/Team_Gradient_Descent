import { keepPreviousData, useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { toast } from 'sonner'
import { statusLabel } from '@/lib/labels'
import { get, post, upload } from './client'
import type {
  Band,
  Case, CrewPlan, Faults, Health, MapData, Queue, QueueItemDetail, Meta, Rejection,
  ReviewReport, Scenario, Timeseries, Batch,
} from './types'

const V1 = '/api/v1'
// The queue is re-read every few seconds so a replay, a case change or an outage shows up
// without a manual refresh.
const LIVE = 5000

export const useQueue = () =>
  useQuery({ queryKey: ['queue'], queryFn: () => get<Queue>(`${V1}/priorities`), refetchInterval: LIVE })

export const useItem = (dmaId: string | undefined) =>
  useQuery({
    queryKey: ['item', dmaId],
    queryFn: () => get<Meta & { item: QueueItemDetail }>(`${V1}/priorities/${dmaId}`),
    enabled: Boolean(dmaId),
    refetchInterval: LIVE,
    placeholderData: keepPreviousData,
  })

export const useTimeseries = (dmaId: string | undefined) =>
  useQuery({
    queryKey: ['timeseries', dmaId],
    queryFn: () => get<Timeseries>(`${V1}/dmas/${dmaId}/timeseries`),
    enabled: Boolean(dmaId),
  })

export const useMapData = (enabled: boolean) =>
  useQuery({ queryKey: ['map'], queryFn: () => get<MapData>(`${V1}/map`), enabled, refetchInterval: LIVE })

export const useCrewPlan = () =>
  useQuery({ queryKey: ['crews'], queryFn: () => get<CrewPlan>(`${V1}/crews/plan`) })

export const useCases = () =>
  useQuery({ queryKey: ['cases'], queryFn: () => get<Case[]>(`${V1}/cases`), refetchInterval: LIVE })

export const useCase = (id: string | number | undefined) =>
  useQuery({
    queryKey: ['case', String(id)],
    queryFn: () => get<Case>(`${V1}/cases/${id}`),
    enabled: id !== undefined && id !== null,
    refetchInterval: LIVE,
  })

export const useRejections = () =>
  useQuery({ queryKey: ['rejections'], queryFn: () => get<Rejection[]>(`${V1}/ingest/rejections?limit=200`) })

export const useBatches = () =>
  useQuery({ queryKey: ['batches'], queryFn: () => get<Batch[]>(`${V1}/ingest/batches?limit=100`) })

export const useReviewReports = () =>
  useQuery({
    queryKey: ['review-reports'],
    queryFn: () => get<{ reports: ReviewReport[] }>(`${V1}/reports/review`),
  })

export const useScenarios = () =>
  useQuery({ queryKey: ['scenarios'], queryFn: () => get<Scenario[]>(`${V1}/scenarios`) })

export const useFaults = () =>
  useQuery({ queryKey: ['faults'], queryFn: () => get<Faults>(`${V1}/admin/faults`) })

export const useHealth = () =>
  useQuery({ queryKey: ['health'], queryFn: () => get<Health>('/health'), refetchInterval: LIVE })

/** After any change, everything that reads the queue or cases is refreshed. */
function useRefreshAll() {
  const client = useQueryClient()
  return () => client.invalidateQueries()
}

const NEXT_STATUS: Record<string, string> = {
  assign: 'assigned',
  acknowledge: 'acknowledged',
  start: 'in_progress',
  resolve: 'resolved',
  close: 'closed',
  escalate: 'escalated',
  false_positive: 'closed_false_positive',
}

export function useCreateCase() {
  const refresh = useRefreshAll()
  return useMutation({
    mutationFn: (body: { dma_id: string; note?: string; crew_id?: string }) =>
      post<Case>(`${V1}/cases`, body),
    onSuccess: (created) => {
      toast.success(`${created.case_ref} opened`)
      return refresh()
    },
  })
}

type ActionBody = {
  action: string
  version: number
  note?: string
  crew_id?: string
  assignee_role?: string
  reason_code?: string
}

/** A case action shows its result at once, then confirms with the server. If the server
 * refuses, the screen goes back to what it was and says why. */
export function useCaseAction(caseId: number) {
  const client = useQueryClient()
  const key = ['case', String(caseId)]
  return useMutation({
    mutationFn: (body: ActionBody) => post<Case>(`${V1}/cases/${caseId}/transitions`, body),
    onMutate: async (body) => {
      await client.cancelQueries({ queryKey: key })
      const before = client.getQueryData<Case>(key)
      const beforeQueue = client.getQueryData<Queue>(['queue'])
      const status = NEXT_STATUS[body.action]
      if (before && status) {
        client.setQueryData<Case>(key, { ...before, status, available_actions: [] })
      }
      if (beforeQueue && status) {
        client.setQueryData<Queue>(['queue'], {
          ...beforeQueue,
          items: beforeQueue.items.map((item) => (item.case?.id === caseId ? { ...item, case: { ...item.case, status } } : item)),
        })
      }
      return { before, beforeQueue }
    },
    onError: (_error, _body, context) => {
      if (context?.before) client.setQueryData(key, context.before)
      if (context?.beforeQueue) client.setQueryData(['queue'], context.beforeQueue)
    },
    onSuccess: (updated) => {
      toast.success(`${updated.case_ref} · ${statusLabel(updated.status)}`)
    },
    onSettled: () => client.invalidateQueries(),
  })
}

export function useAddNote(caseId: number) {
  const refresh = useRefreshAll()
  return useMutation({
    mutationFn: (body: { note: string; kind: string }) => post<Case>(`${V1}/cases/${caseId}/notes`, body),
    onSuccess: () => {
      toast.success('Note added')
      return refresh()
    },
  })
}

export function useReplay() {
  const refresh = useRefreshAll()
  return useMutation({
    mutationFn: (ids: string[]) => post<ReplayResult>(`${V1}/scenarios/replay`, { ids, reset: true }),
    onSuccess: (_result, ids) => toast.success(`Replayed ${ids.join(' and ').toUpperCase()}`),
    onError: (error) => toast.error(error.message),
    onSettled: refresh,
  })
}

export function useReset() {
  const refresh = useRefreshAll()
  return useMutation({
    mutationFn: () => post<unknown>(`${V1}/scenarios/reset`),
    onSuccess: () => toast.success('Baseline restored'),
    onSettled: refresh,
  })
}

/** Switches flip at once and roll back if the server refuses. */
export function useSetFaults() {
  const client = useQueryClient()
  return useMutation({
    mutationFn: (faults: Faults) => post<Faults>(`${V1}/admin/faults`, faults),
    onMutate: async (faults) => {
      await client.cancelQueries({ queryKey: ['faults'] })
      const before = client.getQueryData<Faults>(['faults'])
      client.setQueryData(['faults'], faults)
      return { before }
    },
    onError: (error, _faults, context) => {
      if (context?.before) client.setQueryData(['faults'], context.before)
      toast.error(error.message)
    },
    onSettled: () => client.invalidateQueries(),
  })
}

export interface IngestResult {
  entity: string
  received: number
  accepted: number
  skipped_duplicate: number
  rejected: number
}

export function useRunInvalidIngest() {
  const client = useQueryClient()
  return useMutation({
    mutationFn: () => post<IngestResult>(`${V1}/admin/run-invalid-ingest`),
    onSuccess: (result) => toast.success(`${result.rejected} of ${result.received} rows rejected and logged`),
    onError: (error) => toast.error(error.message),
    onSettled: () => client.invalidateQueries(),
  })
}

export function useUpload() {
  const client = useQueryClient()
  return useMutation({
    mutationFn: ({ entity, file }: { entity: string; file: File }) => upload<IngestResult>(`${V1}/ingest/${entity}`, file),
    onSuccess: (result) =>
      toast.success(`${result.accepted} accepted · ${result.rejected} rejected · ${result.skipped_duplicate} already loaded`),
    onSettled: () => client.invalidateQueries(),
  })
}

export interface OverviewData {
  trend: {
    snapshot_id: number
    generated_at: string
    trigger: string
    ranker: string
    high: number
    medium: number
    low: number
    review: number
    degraded: number
    unusual: number
    top_priority: number
  }[]
  alerts: { available: boolean; items: { name: string; severity: string; state: string; summary: string; since: string | null }[] }
  cases: {
    by_status: Record<string, number>
    recent: { case_ref: string; dma_id: string; event_type: string; to_status: string | null; actor_role: string; recorded_at: string }[]
  }
  ingest: {
    recent: { batch_id: number; entity: string; source: string; accepted: number; rejected: number; skipped_duplicate: number; created_at: string }[]
    rejections_by_reason: { reason: string; count: number }[]
  }
  reports: { by_channel: Record<string, number>; by_dma: { dma_id: string; raw: number; distinct: number }[] }
  scoring_ms: Record<string, number>
}

export const useOverview = () =>
  useQuery({ queryKey: ['overview'], queryFn: () => get<OverviewData>(`${V1}/overview`), refetchInterval: LIVE, placeholderData: keepPreviousData })

export interface ReplayRow {
  rank: number
  dma_id: string
  priority_score: number
  assessment: string
  confidence: number
  confidence_band: Band
  review_required: boolean
  degraded: boolean
  next_step: string
}

export interface ReplayResult {
  scenarios: string[]
  as_of: string
  ranker: string
  global_ingest_status: string
  watch: ReplayRow[]
  top: ReplayRow[]
  steps: { scenario: string; file: string; accepted?: number; rejected?: number; case_closed?: string | null }[]
}

export interface DmaContext {
  graph: {
    center: { id: string; kind: string; label: string }
    nodes: { id: string; kind: string; label: string; status?: string; detail?: string }[]
    note: string
  }
  neighbour_hint: string | null
  weather: { date: string; rain_mm: number | null; rain_3d_mm: number; temp_max_c: number | null; source: string } | null
}

export const useDmaContext = (dmaId: string | undefined) =>
  useQuery({ queryKey: ['dma-context', dmaId], queryFn: () => get<DmaContext>(`${V1}/dmas/${dmaId}/context`), enabled: Boolean(dmaId) })
