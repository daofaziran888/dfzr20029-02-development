import { request, toQuery } from './client'
import { moduleMeta } from '@/data/modules'
import type { ActionResult, EntryRow, OverviewResult, PageResult } from '@/data/types'

export { moduleMeta }

/** 已生效的筛选条件快照：列表分页与导出都引用同一份，点击导出后翻页不影响导出范围。 */
export type QueryParams = Record<string, string>

export async function fetchListPage(
  key: string,
  params: QueryParams,
  page: number,
  size: number,
  signal?: AbortSignal,
): Promise<PageResult> {
  const query = toQuery({ ...params, page, size })
  const response = await request(`/api/${key}${query}`, { signal })
  if (!response.ok) throw new Error('业务数据读取失败')
  return (await response.json()) as PageResult
}

export async function createEntry(
  key: string,
  values: Record<string, string>,
): Promise<ActionResult> {
  const response = await request(`/api/${key}`, {
    method: 'POST',
    body: JSON.stringify({ values }),
  })
  return await response.json()
}

export async function runAction(
  key: string,
  id: number,
  action: string,
): Promise<ActionResult> {
  const response = await request(`/api/${key}/${id}/actions`, {
    method: 'POST',
    body: JSON.stringify({ action }),
  })
  return await response.json()
}

/** 按点击时刻的筛选快照下载整份 CSV；编号由后端按 id 升序输出，每个恰好一次。 */
export async function downloadEntries(
  key: string,
  params: QueryParams = {},
  filename?: string,
): Promise<void> {
  const response = await request(`/api/${key}/export${toQuery(params)}`)
  if (!response.ok) throw new Error('业务数据导出失败')
  const url = URL.createObjectURL(await response.blob())
  const anchor = document.createElement('a')
  anchor.href = url
  anchor.download = filename ?? `${key}.csv`
  document.body.appendChild(anchor)
  anchor.click()
  document.body.removeChild(anchor)
  URL.revokeObjectURL(url)
}

export async function loadOverview(): Promise<OverviewResult> {
  const response = await request('/api/overview')
  if (!response.ok) throw new Error('运营概览读取失败')
  return (await response.json()) as OverviewResult
}

export type { EntryRow }
