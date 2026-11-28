/** 跨模块会展引擎 API：执行历史、配额视图、进度推进等。 */
import { request } from './client'
import type {
  ExhibitionHistory,
  QuotaSummary,
  DAGStatus,
  HandoverResult,
  BatchCloseResult,
  BoothControl,
  IncidentClosure,
  RecheckPermit,
  SubmitReportResult,
} from '@/data/exhibition-types'

const EXHIBITION_BASE = '/api/exhibition'

export async function fetchBoothHistory(boothNo: string): Promise<ExhibitionHistory> {
  const response = await request(`${EXHIBITION_BASE}/${boothNo}/history`)
  if (!response.ok) throw new Error('执行历史查询失败')
  return await response.json()
}

export async function advanceConstructionNode(nodeId: number): Promise<{ ok: boolean; reason: string }> {
  const response = await request(`${EXHIBITION_BASE}/advance/${nodeId}`, { method: 'POST' })
  return await response.json()
}

export async function fetchQuotaSummary(): Promise<QuotaSummary> {
  const response = await request(`${EXHIBITION_BASE}/quota`)
  if (!response.ok) throw new Error('配额数据读取失败')
  return await response.json()
}

export async function signoffChecklist(checklistId: number): Promise<{ ok: boolean; reason: string }> {
  const response = await request(`${EXHIBITION_BASE}/checklist/${checklistId}/signoff`, { method: 'POST' })
  return await response.json()
}

export async function confirmHandover(handoverId: number): Promise<HandoverResult> {
  const response = await request(`${EXHIBITION_BASE}/handover/${handoverId}/confirm`, { method: 'POST' })
  return await response.json()
}

export async function issueChangeOrder(changeId: number): Promise<{ ok: boolean; reason: string }> {
  const response = await request(`${EXHIBITION_BASE}/change/${changeId}/issue`, { method: 'POST' })
  return await response.json()
}

export async function fetchSafetyStatus(boothNo: string): Promise<{ ok: boolean; reason: string }> {
  const response = await request(`${EXHIBITION_BASE}/safety/${boothNo}`)
  return await response.json()
}

export async function fetchDAGStatus(): Promise<DAGStatus> {
  const response = await request(`${EXHIBITION_BASE}/dag/validate`)
  return await response.json()
}

export async function fetchScheduleConflicts(): Promise<{ conflicts: Record<string, unknown>[]; count: number }> {
  const response = await request(`${EXHIBITION_BASE}/conflicts`)
  return await response.json()
}

/* ---------- 突发事件封闭与复查 ---------- */

const CONTROL_BASE = '/api/incident-control'

async function parseResult<T>(response: Response, fallback: string): Promise<T> {
  const payload = await response.json()
  if (!response.ok) {
    throw new Error(payload?.detail || fallback)
  }
  return payload as T
}

export async function batchCloseIncidents(
  incidentIds: number[],
  options: { booths?: string[]; operator?: string; remark?: string } = {},
): Promise<BatchCloseResult> {
  const response = await request(`${CONTROL_BASE}/batch-close`, {
    method: 'POST',
    body: JSON.stringify({
      incident_ids: incidentIds,
      booths: options.booths,
      operator: options.operator ?? '',
      remark: options.remark ?? '',
    }),
  })
  return parseResult<BatchCloseResult>(response, '批量封闭失败')
}

export async function fetchBoothControl(boothNo: string): Promise<BoothControl> {
  const response = await request(`${CONTROL_BASE}/booth/${encodeURIComponent(boothNo)}`)
  return parseResult<BoothControl>(response, '展位封闭状态查询失败')
}

export async function fetchClosures(params: Record<string, string> = {}): Promise<IncidentClosure[]> {
  const query = new URLSearchParams(params).toString()
  const response = await request(`${CONTROL_BASE}/closures?${query}`)
  const payload = await parseResult<{ items: IncidentClosure[] }>(response, '封闭记录读取失败')
  return payload.items
}

export async function fetchPermits(params: Record<string, string> = {}): Promise<RecheckPermit[]> {
  const query = new URLSearchParams(params).toString()
  const response = await request(`${CONTROL_BASE}/permits?${query}`)
  const payload = await parseResult<{ items: RecheckPermit[] }>(response, '复查许可读取失败')
  return payload.items
}

export async function submitRecheckReport(
  permitId: number,
  payload: { team: string; conclusion: string; summary: string; report_no?: string },
): Promise<SubmitReportResult> {
  const response = await request(`${CONTROL_BASE}/permits/${permitId}/report`, {
    method: 'POST',
    body: JSON.stringify(payload),
  })
  return parseResult<SubmitReportResult>(response, '复查报告提交失败')
}