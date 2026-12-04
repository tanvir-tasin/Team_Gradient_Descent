import { keepPreviousData, useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { get, post } from './client'
import type {
  Case, CrewPlan, Faults, Health, MapData, Queue, QueueItemDetail, Meta, Rejection,
  ReviewReport, Scenario, Timeseries,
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

export function useCreateCase() {
  const refresh = useRefreshAll()
  return useMutation({
    mutationFn: (body: { dma_id: string; note?: string; crew_id?: string }) =>
      post<Case>(`${V1}/cases`, body),
    onSuccess: refresh,
  })
}

export function useCaseAction(caseId: number) {
  const refresh = useRefreshAll()
  return useMutation({
    mutationFn: (body: {
      action: string
      version: number
      note?: string
      crew_id?: string
      assignee_role?: string
      reason_code?: string
    }) => post<Case>(`${V1}/cases/${caseId}/transitions`, body),
    onSettled: refresh,
  })
}

export function useAddNote(caseId: number) {
  const refresh = useRefreshAll()
  return useMutation({
    mutationFn: (body: { note: string; kind: string }) => post<Case>(`${V1}/cases/${caseId}/notes`, body),
    onSuccess: refresh,
  })
}

export function useReplay() {
  const refresh = useRefreshAll()
  return useMutation({
    mutationFn: (ids: string[]) => post<unknown>(`${V1}/scenarios/replay`, { ids, reset: true }),
    onSettled: refresh,
  })
}

export function useReset() {
  const refresh = useRefreshAll()
  return useMutation({ mutationFn: () => post<unknown>(`${V1}/scenarios/reset`), onSettled: refresh })
}

export function useSetFaults() {
  const refresh = useRefreshAll()
  return useMutation({
    mutationFn: (faults: Faults) => post<Faults>(`${V1}/admin/faults`, faults),
    onSettled: refresh,
  })
}
