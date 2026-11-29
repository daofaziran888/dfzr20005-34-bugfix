/** 纯前端数据层的公共类型：与全栈版后端返回的结构保持一致，换回后端时页面不用改。 */

export type EntryRow = {
  id: number
  status: string
  pending: boolean
  abnormal: boolean
  [field: string]: string | number | boolean
}

export type LinkMeta = {
  /** 被引用的业务模块 key */
  module: string
  /** 选项文本里展示的字段 */
  labelFields: string[]
  /** 只列出这些状态的记录 */
  statuses?: string[]
}

export type ModuleMeta = {
  key: string
  name: string
  entity: string
  desc: string
  fields: string[]
  /** 只读派生列：参与展示与检索，但不在登记表单里填写 */
  readonlyFields?: string[]
  /** 检索栏展示的字段；缺省取 fields 前三个 */
  searchFields?: string[]
  /** 关联字段：登记时从对应模块的真实记录中选取 */
  links?: Record<string, LinkMeta>
  statuses: string[]
  actions: string[]
  actionTargets: Record<string, string>
  metrics: string[]
}

export type PageResult = {
  items: EntryRow[]
  total: number
  page: number
  size: number
}

export type ActionResult = {
  ok: boolean
  message: string
}

export type OverviewResult = {
  cards: { label: string; value: number }[]
  modules: { name: string; created: number; pending: number; abnormal: number }[]
}
