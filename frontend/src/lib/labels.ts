// Plain words for the codes the API returns. Wording stays at "suspected" and "needs
// verification"; nothing here accuses anyone.

import type { Band } from '@/api/types'

const ASSESSMENT: Record<string, string> = {
  suspected_physical_loss: 'Suspected physical loss',
  loss_plus_demand: 'Suspected loss on top of higher demand',
  emerging_drift: 'Emerging night-flow drift',
  report_driven_suspicion: 'Report-driven suspicion',
  hydraulic_stress_unconfirmed: 'Hydraulic stress, unconfirmed',
  billing_artifact: 'Likely billing artifact, not a leak',
  demand_surge: 'Demand surge',
  recovering: 'Recovering after repair',
  unusual_pattern_unclassified: 'Unusual pattern, not recognised',
  insufficient_data: 'Insufficient data',
  fallback_ranked: 'Ranked by fallback rules',
  normal: 'No unusual pattern',
}

const PATTERN: Record<string, string> = {
  night_flow_drift: 'Night-flow drift',
  night_flow_step: 'Night-flow step',
  apparent_loss_widening: 'Apparent loss widening',
  pressure_stress: 'Pressure event',
  aged_work_order: 'Long-open work order',
  report_cluster: 'Report cluster',
  amplified_report_burst: 'Amplified reports',
}
export const patternLabel = (code: string) => PATTERN[code]

const NEXT_STEP: Record<string, string> = {
  acoustic_survey: 'Acoustic survey, verify before any excavation',
  field_verification: 'Verify on site first; no excavation',
  meter_billing_audit: 'Meter and billing audit; no field crew',
  dma_review: 'DMA review by the analyst',
  monitor: 'Monitor; no field action',
  monitor_recovery: 'Monitor recovery',
  restore_data_feed: 'Restore the data feed first',
  manual_review: 'Manual review before any action',
  none: 'No action needed',
}

const CAVEAT: Record<string, string> = {
  pressure_feed_stale: 'Pressure feed is stale',
  pressure_feed_offline: 'Pressure sensor is offline',
  readings_stale: 'Flow readings flagged stale',
  readings_estimated: 'Flow readings flagged estimated',
  readings_estimated_stale: 'Flow readings flagged stale and estimated',
  thin_real_history: 'Few real days of history; baseline mostly generated',
  inflow_missing: 'Inflow not reported; apparent loss unknown',
  no_pressure_sensor: 'No pressure sensor in this DMA',
  intelligence_unavailable: 'Intelligence service unavailable',
  ingest_degraded: 'Data ingest is degraded',
  ingest_down: 'Data ingest is down',
}

const REVIEW: Record<string, string> = {
  low_confidence: 'Confidence is low',
  C1_reports_vs_flat_metrics: 'Reports and flow readings disagree',
  C2_artifact_vs_night_flow: 'Billing flag and night flow disagree',
  C3_pressure_vs_flat_flow: 'Pressure event and flow readings disagree',
  C4_closed_but_still_high: 'Work order closed but the pattern persists',
  report_locations_unresolved: 'Report locations are unresolved',
  pattern_not_recognised: 'Pattern not recognised',
  fallback_ranker: 'Ranked without the intelligence service',
}

const CAP: Record<string, string> = {
  generated_baseline: 'Baseline is mostly generated data',
  stale_readings: 'Stale flow readings',
  stale_pressure_feed: 'Stale pressure feed',
  thin_history: 'Thin real history',
  role_unavailable: 'A role is unavailable',
  unresolved_conflict: 'Sources disagree',
  pressure_sensor_offline: 'Pressure sensor offline',
  ingest_down: 'Ingest is down',
  fallback_ranker: 'Fallback ranker',
}

const STATUS: Record<string, string> = {
  new: 'New',
  assigned: 'Assigned',
  acknowledged: 'Acknowledged',
  in_progress: 'In progress',
  escalated: 'Escalated',
  resolved: 'Resolved',
  closed: 'Closed',
  closed_false_positive: 'Closed as false positive',
}

export const ACTION: Record<string, { label: string; needsNote?: boolean; needsCrew?: boolean; needsReason?: boolean; danger?: boolean }> = {
  assign: { label: 'Assign crew', needsCrew: true },
  acknowledge: { label: 'Acknowledge' },
  start: { label: 'Start work' },
  resolve: { label: 'Resolve', needsNote: true },
  close: { label: 'Close case', needsNote: true },
  escalate: { label: 'Escalate', needsNote: true },
  false_positive: { label: 'Mark false positive', needsNote: true, needsReason: true, danger: true },
}

export const FALSE_POSITIVE_REASONS: Record<string, string> = {
  billing_artifact: 'Billing artifact',
  demand_surge: 'Demand surge',
  duplicate_reports: 'Duplicate or amplified reports',
  sensor_fault: 'Sensor fault',
  other: 'Other',
}

const words = (code: string) => code.replace(/^role_unavailable[:_]/, '').replaceAll('_', ' ')
const ACRONYMS: Record<string, string> = { dma: 'DMA', sla: 'SLA', nrw: 'NRW', id: 'ID', csv: 'CSV', json: 'JSON' }
const sentence = (code: string) => {
  const text = words(code)
  const cased = text.charAt(0).toUpperCase() + text.slice(1)
  return cased.replace(/\b[a-z]+\b/gi, (word) => ACRONYMS[word.toLowerCase()] ?? word)
}

const REASON: Record<string, (field: string) => string> = {
  required: (f) => `Missing ${f}`,
  not_a_number: (f) => `${f} is not a number`,
  enum: (f) => `Unknown value in ${f}`,
  not_in_master: (f) => `${f} not in the master list`,
  format: (f) => `Invalid format in ${f}`,
  minimum: (f) => `${f} below the minimum`,
  out_of_range: (f) => `${f} out of range`,
  type: (f) => `Wrong type in ${f}`,
}
const FIELD: Record<string, string> = {
  dma_id: 'DMA id', ts: 'timestamp', metered_consumption_kl: 'consumption', night_flow_kl_h: 'night flow',
  inflow_kl: 'inflow', data_quality_flags: 'quality flag', lat: 'latitude', lon: 'longitude',
}
/** "format:ts" becomes "Invalid format in timestamp". */
export const reasonLabel = (code: string) => {
  const [rule, field = ''] = code.split(':')
  const name = FIELD[field] ?? words(field)
  const text = REASON[rule]?.(name) ?? `${words(rule)} in ${name}`
  return text.charAt(0).toUpperCase() + text.slice(1)
}

export const assessmentLabel = (code: string) => ASSESSMENT[code] ?? sentence(code)
export const nextStepLabel = (code: string) => NEXT_STEP[code] ?? sentence(code)
export const statusLabel = (code: string) => STATUS[code] ?? sentence(code)
export const capLabel = (code: string) => CAP[code] ?? sentence(code)
export const caveatLabel = (code: string) =>
  code.startsWith('role_unavailable') ? `${sentence(code)} analysis unavailable` : (CAVEAT[code] ?? sentence(code))
export const reviewLabel = (code: string) =>
  code.startsWith('role_unavailable') ? `${sentence(code)} role unavailable` : (REVIEW[code] ?? sentence(code))
export const roleLabel = (role: string) =>
  ({ coordinator: 'Coordinator', crew_lead: 'Crew lead', analyst: 'NRW analyst', admin: 'Admin' })[role] ?? sentence(role)
export const bandLabel = (band: Band) => ({ high: 'High', medium: 'Medium', low: 'Low' })[band]
export const humanise = sentence

const dhaka = new Intl.DateTimeFormat('en-GB', {
  timeZone: 'Asia/Dhaka', day: '2-digit', month: 'short', hour: '2-digit', minute: '2-digit', hour12: false,
})
/** Timestamps are stored in UTC and shown in Bangladesh time (UTC+6). */
export const localTime = (iso: string | null | undefined) => (iso ? `${dhaka.format(new Date(iso))} BST` : '—')
