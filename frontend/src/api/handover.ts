/** 交接名单协议的前端封装：领取快照、分段取数、完成旧版、撤销重确认、CSV 复核。 */
import { request } from './client'
import type { QueryParams } from './backend-service'

export type HandoverSpec = {
  filters?: Record<string, string>
  keyword?: string | null
  status?: string | null
}

export type ReconcileItem = {
  id: number
  change: 'retained' | 'removed' | 'added'
  downstream: 'prior_check_valid' | 'prior_check_invalidated' | 'pending_check'
  old_status?: string
  new_status?: string
  name?: string
}

export type Reconciliation = {
  handover_no: string
  from_rev: number
  to_rev: number
  old_total: number
  new_total: number
  retained_ids: number[]
  removed_ids: number[]
  added_ids: number[]
  items: ReconcileItem[]
  downstream: {
    current_rev: number
    valid_ids: number[]
    invalidated_ids: number[]
    new_pending_ids: number[]
    notice: string
    rule: string
  }
}

export type RevisionSummary = {
  handover_no: string
  rev: number
  parent_rev: number | null
  module: string
  state: 'claimed' | 'completed' | 'superseded' | string
  claimer?: string | null
  note?: string | null
  created_at: string
  completed_at?: string | null
  superseded_at?: string | null
  total: number
  ids: number[]
  columns: string[]
  fingerprint: string
  content_hash: string
  segment_size: number
  segment_count: number
  reconciliation?: Reconciliation | null
}

export type Drift = {
  conflict: boolean
  frozen_total?: number
  live_total: number
  added_ids: number[]
  removed_ids: number[]
  added_items?: { id: number; name: string; status: string }[]
  removed_items?: { id: number; name: string; status: string }[]
}

export type HandoverView = {
  handover_no: string
  module: string
  state: string
  current_rev: number
  revisions: RevisionSummary[]
  current: RevisionSummary
  drift: Drift | null
  reconciliation: Reconciliation | null
}

export type Segment = {
  handover_no: string
  rev: number
  seq: number
  size: number
  segment_count: number
  columns: string[]
  total: number
  start_id: number | null
  end_id: number | null
  next_seq: number | null
  rows: Record<string, string | number | boolean>[]
  content_hash: string
}

export type VerifyResult = {
  ok: boolean
  handover_no: string
  rev: number
  expected_columns: string[]
  actual_header: string[]
  header_order_ok: boolean
  expected_total: number
  actual_rows: number
  id_sequence_ok: boolean
  duplicate_ids: number[]
  missing_ids: number[]
  extra_ids: number[]
  cell_mismatch_count: number
  message: string
}

async function jsonPost<T>(path: string, body: unknown): Promise<T> {
  const response = await request(path, { method: 'POST', body: JSON.stringify(body ?? {}) })
  if (!response.ok) {
    let detail = `交接操作失败（${response.status}）`
    try {
      const data = await response.json()
      if (typeof data?.detail === 'string') detail = data.detail
    } catch {
      /* 保留默认错误信息 */
    }
    throw new Error(detail)
  }
  return (await response.json()) as T
}

export function claimHandover(module: string, params: QueryParams, claimer?: string): Promise<HandoverView> {
  const spec: HandoverSpec = { filters: { ...params } }
  return jsonPost(`/api/${module}/handover/claims`, { spec, claimer: claimer || '值班员' })
}

export function getHandover(module: string, handoverNo: string): Promise<HandoverView> {
  return request(`/api/${module}/handover/${encodeURIComponent(handoverNo)}`).then(async (r) => {
    if (!r.ok) throw new Error('交接名单读取失败')
    return (await r.json()) as HandoverView
  })
}

export function completeHandover(module: string, handoverNo: string, note?: string): Promise<HandoverView> {
  return jsonPost(`/api/${module}/handover/${encodeURIComponent(handoverNo)}/complete`, { note })
}

export function revokeHandover(
  module: string,
  handoverNo: string,
  params?: QueryParams,
  note?: string,
): Promise<HandoverView> {
  return jsonPost(`/api/${module}/handover/${encodeURIComponent(handoverNo)}/revoke`, {
    note,
    spec: params ? { filters: { ...params } } : undefined,
  })
}

export function fetchSegment(
  module: string,
  handoverNo: string,
  rev: number,
  seq: number,
  size = 100,
): Promise<Segment> {
  return request(
    `/api/${module}/handover/${encodeURIComponent(handoverNo)}/revisions/${rev}/segments/${seq}?size=${size}`,
  ).then(async (r) => {
    if (!r.ok) throw new Error('名单分段读取失败')
    return (await r.json()) as Segment
  })
}

export async function downloadRevisionCsv(
  module: string,
  handoverNo: string,
  rev: number,
): Promise<void> {
  const response = await request(
    `/api/${module}/handover/${encodeURIComponent(handoverNo)}/revisions/${rev}/csv`,
  )
  if (!response.ok) throw new Error('交接名单 CSV 下载失败')
  const url = URL.createObjectURL(await response.blob())
  const anchor = document.createElement('a')
  anchor.href = url
  anchor.download = `${module}-${handoverNo}-r${rev}.csv`
  document.body.appendChild(anchor)
  anchor.click()
  document.body.removeChild(anchor)
  URL.revokeObjectURL(url)
}

export function verifyCsv(module: string, handoverNo: string, rev: number, csvText: string): Promise<VerifyResult> {
  return jsonPost(`/api/${module}/handover/${encodeURIComponent(handoverNo)}/revisions/${rev}/verify`, {
    csv: csvText,
  })
}

/** 与后端 csv_support 一致的公式防护与最小 CSV 转义。 */
function csvCell(value: unknown): string {
  const text = value === null || value === undefined ? '' : String(value)
  return /^[=+\-@]/.test(text) ? `'${text}` : text
}

function csvEscape(value: string): string {
  return /[",\n\r]/.test(value) ? `"${value.replace(/"/g, '""')}"` : value
}

/**
 * 分段领取并在浏览器内拼装 CSV：表头只写一次，列序取自服务端 manifest，
 * 行按段顺序与编号升序追加；单段失败可重试，已完成段不重复请求。
 */
export async function assembleRevisionCsv(
  module: string,
  view: HandoverView,
  rev: number,
  onProgress?: (done: number, total: number) => void,
  signal?: AbortSignal,
): Promise<string> {
  const meta = view.revisions.find((item) => item.rev === rev) ?? view.current
  const size = meta.segment_size ?? 100
  const segmentCount = meta.segment_count ?? 1
  const columns = meta.columns
  // 开头的 U+FEFF 是 UTF-8 BOM，与后端导出保持一致。
  const lines: string[] = ['\uFEFF' + columns.map(csvEscape).join(',')]
  for (let seq = 0; seq < segmentCount; seq += 1) {
    if (signal?.aborted) throw new DOMException('已取消', 'AbortError')
    let segment: Segment | null = null
    for (let attempt = 0; attempt < 3; attempt += 1) {
      try {
        segment = await fetchSegment(module, view.handover_no, rev, seq, size)
        break
      } catch (error) {
        if (attempt === 2) throw error
        await new Promise((resolve) => setTimeout(resolve, 200 * (attempt + 1)))
      }
    }
    if (!segment) throw new Error(`第 ${seq + 1} 段领取失败`)
    for (const row of segment.rows) {
      lines.push(columns.map((column) => csvEscape(csvCell(row[column]))).join(','))
    }
    onProgress?.(seq + 1, segmentCount)
  }
  return lines.join('\n') + '\n'
}

/** 触发浏览器下载一段已拼装好的 CSV 文本。 */
export function downloadCsvText(filename: string, csvText: string): void {
  const blob = new Blob([csvText], { type: 'text/csv;charset=utf-8' })
  const url = URL.createObjectURL(blob)
  const anchor = document.createElement('a')
  anchor.href = url
  anchor.download = filename
  document.body.appendChild(anchor)
  anchor.click()
  document.body.removeChild(anchor)
  URL.revokeObjectURL(url)
}
