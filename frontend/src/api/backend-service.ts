import { request } from './client'
import { moduleMeta } from '@/data/modules'
import type { ActionResult, EntryRow, OverviewResult, PageResult } from '@/data/types'

export { moduleMeta }

export async function listEntries(
  key: string,
  filters: Record<string, string> = {},
): Promise<PageResult> {
  const query = new URLSearchParams(filters).toString()
  const response = await request(`/api/${key}?${query}`)
  if (!response.ok) throw new Error('业务数据读取失败')
  return await response.json()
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
  values: Record<string, string> = {},
): Promise<ActionResult> {
  const response = await request(`/api/${key}/${id}/actions`, {
    method: 'POST',
    body: JSON.stringify({ action, values }),
  })
  return await response.json()
}

/** 读取可关联记录，用于登记表单里的真实批次选择。 */
export async function listOptions(
  key: string,
  statuses: string[] = [],
): Promise<EntryRow[]> {
  const items: EntryRow[] = []
  let page = 1
  while (true) {
    const query = new URLSearchParams({ page: String(page), size: '200' })
    // 状态过滤在后端完成，避免分页取不全。
    if (statuses.length === 1) query.set('status', statuses[0])
    const response = await request(`/api/${key}?${query.toString()}`)
    if (!response.ok) throw new Error('关联记录读取失败')
    const payload: PageResult = await response.json()
    const matched = payload.items.filter(
      (row) => !statuses.length || statuses.includes(String(row.status)),
    )
    items.push(...matched)
    if (!payload.items.length || page * payload.size >= payload.total) break
    page += 1
  }
  return items
}

export async function downloadEntries(
  key: string,
  filters: Record<string, string> = {},
): Promise<void> {
  const query = new URLSearchParams(filters).toString()
  const response = await request(`/api/${key}/export?${query}`)
  if (!response.ok) throw new Error('业务数据导出失败')
  const url = URL.createObjectURL(await response.blob())
  const anchor = document.createElement('a')
  anchor.href = url
  anchor.download = `${key}.csv`
  document.body.appendChild(anchor)
  anchor.click()
  document.body.removeChild(anchor)
  URL.revokeObjectURL(url)
}

export async function loadOverview(): Promise<OverviewResult> {
  const response = await request('/api/overview')
  if (!response.ok) throw new Error('运营概览读取失败')
  return await response.json()
}
