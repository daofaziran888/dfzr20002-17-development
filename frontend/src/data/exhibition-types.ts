/** 会展引擎专用类型 */

export interface EventRecord {
  id: number
  timestamp: number
  module: string
  entry_id: number
  action: string
  before: Record<string, unknown> | null
  after: Record<string, unknown> | null
  extra: Record<string, unknown>
}

export interface SafetyStatus {
  ok: boolean
  reason: string
  total_inspections: number
  failed_inspections: Record<string, unknown>[]
}

export interface ElectricalQuota {
  booth_no: string
  design_load: number
  total_circuit_power: number
  over_draw: number
  circuits: Record<string, unknown>[]
}

export interface ExhibitionHistory {
  booth_no: string
  booth: Record<string, unknown> | null
  design: Record<string, unknown> | null
  events: EventRecord[]
  event_count: number
  current_safety: SafetyStatus
  current_electrical: { ok: boolean; reason: string; quota: ElectricalQuota }
  schedule_conflicts: Record<string, unknown>[]
}

export interface QuotaItem {
  venue: string
  venue_id: number
  ok: boolean
  reason: string
  quota: Record<string, unknown>
}

export interface PowerQuotaItem {
  ok: boolean
  reason: string
  quota: ElectricalQuota
}

export interface ScheduleConflict {
  transport_id: number
  exhibit: string
  arrival: string
  schedule_id: number
  event: string
  setup_start: string
  conflict: string
}

export interface QuotaSummary {
  area_quotas: QuotaItem[]
  power_quotas: PowerQuotaItem[]
  schedule_conflicts: ScheduleConflict[]
  schedule_conflict_count: number
  dag_cycle: string[] | null
  dag_ok: boolean
  overall_ok: boolean
}

export interface DAGStatus {
  cycle: string[] | null
  has_cycle: boolean
  topological_order: string[]
  node_count: number
}

export interface HandoverResult {
  ok: boolean
  reason: string
  handover?: Record<string, unknown>
  validation?: Record<string, unknown>
}

/* ---------- 突发事件封闭与复查 ---------- */

export interface RecheckPermit {
  id: number
  permit_no: string
  closure_id: number
  incident_id: number
  booth_no: string
  incident_type: string
  team: string
  round: number
  status: string
  report: RecheckReport | null
  can_submit_report: boolean
}

export interface RecheckReport {
  id: number
  report_no: string
  permit_id: number
  closure_id: number
  incident_id: number
  booth_no: string
  incident_type: string
  team: string
  conclusion: string
  summary: string
  lifted_closure?: boolean
}

export interface IncidentClosure {
  id: number
  incident_id: number
  booth_no: string
  scope: string
  incident_type: string
  team: string
  status: string
  batch_id: string
  permit_id: number | null
  permits: RecheckPermit[]
  open_permits: number[]
  reports: RecheckReport[]
  has_pending_permit: boolean
}

export interface ClosureSummary {
  closure_id: number
  incident_id: number
  booth_no: string
  incident_type: string
  team: string
  status: string
  permit_ids: number[]
  pending_permit_ids: number[]
  reports: { report_no: string; conclusion: string }[]
}

export interface BatchCloseResult {
  ok: boolean
  reason: string
  batch_id: string
  opened: {
    closure_id: number
    incident_id: number
    booth_no: string
    incident_type: string
    team: string
    status: string
    permit_id: number
    permit_status: string
  }[]
  already_closed: { incident_id: number; booth_no: string; closure_id: number; status: string }[]
  already_lifted: { incident_id: number; booth_no: string; closure_id: number; status: string }[]
  unknown_incident_ids: number[]
  affected_booths: string[]
}

export interface RecheckRestriction {
  closure_id: number
  incident_id: number
  incident_type: string
  team: string
  batch_id: string
  permit_id: number | null
  report_conclusions: string[]
  can_recheck: boolean
}

export interface BoothRecheckAction {
  action: string
  permit_id: number | null
  permit_no?: string
  closure_id: number
  incident_id: number
  incident_type: string
  booth_no: string
  team?: string
  round?: number
  allowed: boolean
  reason: string
}

export interface BoothControl {
  ok: boolean
  booth_no: string
  booth: Record<string, unknown>
  restrictions: RecheckRestriction[]
  active_closure_count: number
  active_incident_ids: number[]
  recheck_actions: BoothRecheckAction[]
  entry: {
    action: string
    allowed: boolean
    reason: string
    blocking_closures: {
      closure_id: number
      incident_id: number
      incident_type: string
      pending_permit_ids: number[]
    }[]
  }
  closures: ClosureSummary[]
}

export interface SubmitReportResult {
  ok: boolean
  reason: string
  duplicate?: boolean
  report: RecheckReport
  permit: RecheckPermit
  closure: IncidentClosure
  lifted: boolean
  follow_up_permit: RecheckPermit | null
  remaining_closures: ClosureSummary[]
  booth: BoothControl
}