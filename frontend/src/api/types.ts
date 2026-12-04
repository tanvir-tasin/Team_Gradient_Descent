// Response shapes of the backend API. Kept by hand: the backend returns these as plain
// dictionaries, so its OpenAPI document does not describe their fields.

export type Band = 'high' | 'medium' | 'low'
export type Role = 'coordinator' | 'crew_lead' | 'analyst' | 'admin'

export interface User {
  username: string
  full_name: string
  role: Role
}

export interface Meta {
  as_of: string
  generated_at: string
  snapshot_id: number
  policy_version: string
  ranker: 'primary' | 'fallback'
  manual_review_required: boolean
  stale_snapshot: boolean
  read_only: boolean
  global_ingest_status: string
  disabled_roles: string[]
  banners: string[]
}

export interface CaseSummary {
  id: number
  case_ref: string
  status: string
  owner: string
  sent_to: string | null
  assigned_crew_id: string | null
  next_step: string
}

export interface CrewSuggestion {
  crew_id: string
  crew_name: string
  crew_type: string
  slot: string
  cross_zone: boolean
}

export interface QueueItem {
  rank: number
  dma_id: string
  dma_name: string
  zone_code: string
  priority_score: number
  assessment: string
  patterns: string[]
  risk: number
  confidence: number
  confidence_band: Band
  caps_applied: string[]
  review_required: boolean
  review_reasons: string[]
  degraded: boolean
  frozen_since: string | null
  conflicts: { code: string; summary: string }[]
  factor_breakdown: {
    prior?: number
    temporal?: number
    hydraulic?: number
    citizen?: number
    impact?: Record<string, number | null>
    impact_score?: number
    fallback?: Record<string, number>
  }
  loss_band_kl_day: [number, number]
  next_step: string
  suggested_crew: CrewSuggestion | null
  crew_note: string | null
  caveats: string[]
  role_status: Record<string, 'ok' | 'degraded' | 'unavailable'>
  ranker: 'primary' | 'fallback'
  case: CaseSummary | null
}

export interface Evidence {
  source: string
  ref: string | null
  field: string
  value: string | number | boolean | null
  unit: string | null
  observed_at: string | null
  is_generated: boolean
  note: string | null
}

export interface QueueItemDetail extends QueueItem {
  confidence_breakdown: Record<string, number>
  alternatives_considered: { hypothesis: string; verdict: string; reason: string }[]
  human_decisions: string[]
  evidence: Evidence[]
  role_details: Record<string, Record<string, unknown>>
  explanation: { en: string; bn: string; banglish: string }
}

export interface Queue extends Meta {
  items: QueueItem[]
}

export interface CaseEvent {
  seq: number
  event_type: string
  from_status: string | null
  to_status: string | null
  actor: string
  actor_role: string
  note: string | null
  details: Record<string, unknown>
  occurred_as_of: string | null
  recorded_at: string
  hash: string
}

export interface Case {
  id: number
  case_ref: string
  dma_id: string
  title: string
  status: string
  is_open: boolean
  owner: string
  sent_to: string | null
  assigned_crew_id: string | null
  next_step: string
  work_order_id: string | null
  closure_reason: string | null
  opened_context: Record<string, unknown>
  version: number
  opened_as_of: string | null
  created_at: string
  updated_at: string
  available_actions: string[]
  events?: CaseEvent[]
}

export interface CrewPlan {
  free_slots: number
  available_crews: { crew_id: string; crew_name: string; crew_type: string; max_jobs_per_shift: number }[]
  unavailable_crews: { crew_id: string; crew_name: string; reason: string }[]
  suggested: { crew_id: string; slot: number; dma_id: string }[]
  note: string
}

export interface MapData {
  note: string
  dmas: {
    dma_id: string
    name: string
    centroid: [number, number]
    geometry: { type: 'Polygon'; coordinates: number[][][] } | null
    approximate: boolean
    rank: number | null
    confidence_band: Band | null
    assessment: string | null
    priority_score: number | null
    review_required: boolean | null
  }[]
  sites: { site_id: string; name: string; site_type: string; dma_id: string; position: [number, number] }[]
}

export interface Timeseries {
  baseline: { night_flow_kl_h: number; days: number } | null
  points: {
    ts: string
    night_flow_kl_h: number
    apparent_loss_kl: number | null
    is_generated: boolean
  }[]
}

export interface Scenario {
  id: string
  title: string
  condition: string
  expected_behaviour: string
  watch: string[]
}

export interface Faults {
  disabled_roles: string[]
  force_fallback: boolean
}

export interface Rejection {
  batch_id: number
  entity: string
  row_number: number
  reasons: string[]
  row: Record<string, string | number | null>
  created_at: string
}

export interface Batch {
  batch_id: number
  entity: string
  source: string
  filename: string | null
  received: number
  accepted: number
  skipped_duplicate: number
  rejected: number
  created_at: string
}

export interface ReviewReport {
  report_id: string
  reason: string
  candidates: string[]
  ts: string
}

export interface Health {
  status: 'ok' | 'degraded' | 'down'
  policy_version: string
  version: string
  components: Record<string, { status: string; mode?: string }>
  ingest?: { status: string }
  roles?: Record<string, string>
  feeds?: { sensor_id: string; dma_id: string; feed_status: string; age_minutes: number | null }[]
  ranking?: { status: string; ranker?: string; degraded_dmas?: number; review_required?: number }
  fault_switches?: { disabled_roles: string[]; force_fallback: boolean }
}
