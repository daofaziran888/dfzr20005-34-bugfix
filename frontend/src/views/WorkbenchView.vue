<template>
  <section class="page" :data-module="meta.key">
    <header class="page-head">
      <div>
        <h2>{{ meta.name }}</h2>
        <p class="page-desc">{{ meta.desc }}</p>
      </div>
      <div class="page-actions">
        <button class="btn primary" data-testid="open-create" type="button" @click="openCreate">
          登记{{ meta.entity }}
        </button>
        <button class="btn" data-testid="export" type="button" @click="exportRows">
          导出{{ meta.name }}清单
        </button>
      </div>
    </header>

    <div class="stat-row">
      <article v-for="item in stats" :key="item.label" class="stat-card">
        <span class="stat-label">{{ item.label }}</span>
        <strong class="stat-value">{{ item.value }}</strong>
      </article>
    </div>

    <p class="status-legend">
      <span v-for="item in statusSummary" :key="item.status" class="legend-item">
        {{ item.status }}：{{ item.count }}
      </span>
    </p>

    <form class="filter-bar" @submit.prevent="reload">
      <label v-for="field in filterFields" :key="field" class="filter-item">
        <span>{{ field }}</span>
        <input v-model="filters[field]" :data-testid="`filter-${field}`" :placeholder="`按${field}检索`" />
      </label>
      <button class="btn" data-testid="query" type="submit">查询</button>
      <button class="btn ghost" data-testid="reset" type="button" @click="resetFilters">重置条件</button>
    </form>

    <table class="data-table">
      <thead>
        <tr>
          <th v-for="column in tableColumns" :key="column">{{ column }}</th>
          <th>当前状态</th>
          <th>可执行动作</th>
        </tr>
      </thead>
      <tbody>
        <tr v-for="row in rows" :key="String(row.id)" :data-testid="`row-${row.id}`" :data-status="String(row.status)">
          <td v-for="column in tableColumns" :key="column" :class="{ 'link-broken': isBroken(row, column) }">
            {{ cellText(row, column) }}
          </td>
          <td>{{ row.status }}</td>
          <td class="row-actions">
            <button
              v-for="action in meta.actions"
              :key="action"
              class="link"
              type="button"
              :data-testid="`action-${row.id}-${action}`"
              @click="runAction(action, row)"
            >
              {{ action }}
            </button>
            <button
              v-if="canRebind(row)"
              class="link"
              type="button"
              :data-testid="`action-${row.id}-重新关联`"
              @click="openRebind(row)"
            >
              重新关联
            </button>
          </td>
        </tr>
        <tr v-if="!rows.length">
          <td :colspan="tableColumns.length + 2" class="empty-state">
            暂无{{ meta.name }}数据，可先登记{{ meta.entity }}
          </td>
        </tr>
      </tbody>
    </table>

    <div v-if="showCreate" class="modal-backdrop" data-testid="create-modal">
      <form class="modal" @submit.prevent="submitCreate">
        <h3>登记{{ meta.entity }}</h3>
        <label v-for="field in createFields" :key="field" class="create-field">
          <span>{{ field }}</span>
          <select
            v-if="meta.links?.[field]"
            v-model="createValues[field]"
            :data-testid="`create-${field}`"
            required
          >
            <option value="">请选择{{ field }}</option>
            <option v-for="option in linkOptions[field] || []" :key="String(option.id)" :value="String(option.id)">
              {{ optionLabel(field, option) }}
            </option>
          </select>
          <input v-else v-model="createValues[field]" :data-testid="`create-${field}`" required />
        </label>
        <p v-if="linkLoading" class="hint-text">正在读取可关联的{{ linkSummary }}…</p>
        <p v-else-if="linkError" class="error-text">{{ linkError }}</p>
        <p v-if="createError" class="error-text" data-testid="create-error">{{ createError }}</p>
        <div class="page-actions">
          <button class="btn" type="button" @click="closeCreate">取消</button>
          <button class="btn primary" data-testid="submit-create" type="submit" :disabled="creating">
            {{ creating ? '提交中…' : '确认登记' }}
          </button>
        </div>
      </form>
    </div>

    <div v-if="rebindRow" class="modal-backdrop" data-testid="rebind-modal">
      <form class="modal" @submit.prevent="submitRebind">
        <h3>重新关联采收批次</h3>
        <p class="hint-text">
          过滤记录 {{ rebindRow.id }} 原关联采收批次 {{ rebindRow['关联采收批次'] }}。
          替换只能由操作者确认，选错或撤回都不会自动改挂别的批次；滤网目数、过滤温度等登记参数保持不变。
        </p>
        <label class="create-field">
          <span>新的关联采收批次</span>
          <select v-model="rebindValue" data-testid="rebind-extract" required>
            <option value="">请选择有效采收批次</option>
            <option v-for="option in linkOptions['关联采收批次'] || []" :key="String(option.id)" :value="String(option.id)">
              {{ optionLabel('关联采收批次', option) }}
            </option>
          </select>
        </label>
        <p v-if="rebindError" class="error-text">{{ rebindError }}</p>
        <div class="page-actions">
          <button class="btn" type="button" @click="rebindRow = null">取消</button>
          <button class="btn primary" data-testid="submit-rebind" type="submit">确认替换</button>
        </div>
      </form>
    </div>

    <footer class="page-foot">
      <span>共 {{ total }} 条{{ meta.name }}记录</span>
      <span v-if="errorMessage" class="error-text" data-testid="page-error">{{ errorMessage }}</span>
    </footer>
  </section>
</template>

<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'

import {
  createEntry,
  downloadEntries,
  listEntries,
  listOptions,
  moduleMeta,
  runAction as applyAction,
} from '@/api/backend-service'
import type { EntryRow } from '@/data/types'

const props = defineProps<{ moduleKey: string }>()
const meta = moduleMeta(props.moduleKey)
const rows = ref<EntryRow[]>([])
const total = ref(0)
const errorMessage = ref('')
const filters = ref<Record<string, string>>({})
const filterFields = meta.searchFields ?? meta.fields.slice(0, 3)
const showCreate = ref(false)
const creating = ref(false)
const createValues = ref<Record<string, string>>({})
const createError = ref('')
const linkOptions = ref<Record<string, EntryRow[]>>({})
const linkLoading = ref(false)
const linkError = ref('')
const rebindRow = ref<EntryRow | null>(null)
const rebindValue = ref('')
const rebindError = ref('')

const tableColumns = computed(() => [...meta.fields, ...(meta.readonlyFields ?? [])])
const createFields = computed(() => meta.fields)
const linkSummary = computed(() =>
  Object.values(meta.links ?? {}).map((link) => link.module).join('、'),
)
const stats = computed(() => [
  { label: meta.metrics[0], value: total.value },
  { label: meta.metrics[1], value: rows.value.filter((row) => row.status === meta.statuses[1]).length },
  {
    label: meta.metrics[2],
    value: rows.value.filter((row) => row.status === meta.statuses[meta.statuses.length - 1]).length,
  },
])
const statusSummary = computed(() =>
  meta.statuses.map((status) => ({
    status,
    count: rows.value.filter((row) => String(row.status) === status).length,
  })),
)

function cellText(row: EntryRow, column: string): string {
  const value = row[column]
  return value === undefined || value === null || value === '' ? '—' : String(value)
}

function isBroken(row: EntryRow, column: string): boolean {
  return column === '关联采收有效性' && String(row[column] ?? '').startsWith('失效')
}

function optionLabel(field: string, option: EntryRow): string {
  const link = meta.links?.[field]
  const labelFields = link?.labelFields ?? ['id']
  const parts = labelFields
    .map((key) => option[key])
    .filter((value) => value !== undefined && value !== null && value !== '')
    .map(String)
  const head = parts.length ? parts.join(' · ') : `#${option.id}`
  return `${head}（#${option.id}）`
}

function canRebind(row: EntryRow): boolean {
  return (
    props.moduleKey === 'filter_station' &&
    String(row['关联采收有效性'] ?? '').startsWith('失效') &&
    ['草稿', '待确认'].includes(String(row.status))
  )
}

function resetFilters() {
  filters.value = {}
  void reload()
}

async function exportRows() {
  errorMessage.value = ''
  try {
    await downloadEntries(meta.key, filters.value)
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '导出失败'
  }
}

async function loadLinkOptions() {
  if (!meta.links) return
  linkLoading.value = true
  linkError.value = ''
  try {
    const next: Record<string, EntryRow[]> = {}
    for (const [field, link] of Object.entries(meta.links)) {
      next[field] = await listOptions(link.module, link.statuses ?? [])
    }
    linkOptions.value = { ...linkOptions.value, ...next }
  } catch (error) {
    linkError.value = error instanceof Error ? error.message : '关联记录读取失败'
  } finally {
    linkLoading.value = false
  }
}

function openCreate() {
  // 表单值整份保留，登记被拒时不丢已填内容，方便按提示补办。
  if (!Object.keys(createValues.value).length) {
    createValues.value = Object.fromEntries(meta.fields.map((field) => [field, '']))
  }
  createError.value = ''
  errorMessage.value = ''
  showCreate.value = true
  void loadLinkOptions()
}

function closeCreate() {
  showCreate.value = false
}

async function submitCreate() {
  creating.value = true
  createError.value = ''
  errorMessage.value = ''
  try {
    const result = await createEntry(meta.key, createValues.value)
    if (!result.ok) throw new Error(result.message)
    showCreate.value = false
    createValues.value = {}
    await reload()
  } catch (error) {
    // 保留 createValues 与弹窗，参数不丢。
    createError.value = error instanceof Error ? error.message : '登记失败'
  } finally {
    creating.value = false
  }
}

function openRebind(row: EntryRow) {
  rebindRow.value = row
  rebindValue.value = ''
  rebindError.value = ''
  errorMessage.value = ''
  void loadLinkOptions()
}

async function submitRebind() {
  if (!rebindRow.value) return
  rebindError.value = ''
  try {
    const result = await applyAction(meta.key, Number(rebindRow.value.id), '重新关联', {
      关联采收批次: rebindValue.value,
    })
    if (!result.ok) throw new Error(result.message)
    rebindRow.value = null
    await reload()
  } catch (error) {
    rebindError.value = error instanceof Error ? error.message : '重新关联失败'
  }
}

async function runAction(action: string, row: EntryRow) {
  errorMessage.value = ''
  try {
    const result = await applyAction(meta.key, Number(row.id), action)
    if (!result.ok) throw new Error(result.message)
    await reload()
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '操作失败'
  }
}

async function reload() {
  errorMessage.value = ''
  try {
    const payload = await listEntries(meta.key, filters.value)
    rows.value = payload.items
    total.value = payload.total
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '业务列表读取失败'
  }
}

onMounted(reload)
</script>
