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
        <button class="btn" data-testid="handover-open" type="button" @click="handoverOpen = true">
          交接清单
        </button>
        <button class="btn" data-testid="export" type="button" :disabled="exporting" @click="exportRows">
          {{ exporting ? '导出中…' : `导出${meta.name}清单` }}
        </button>
      </div>
    </header>

    <div class="stat-row">
      <article v-for="item in stats" :key="item.label" class="stat-card">
        <span class="stat-label">{{ item.label }}</span>
        <strong class="stat-value" data-testid="stat-value">{{ item.value }}</strong>
      </article>
    </div>

    <p class="status-legend">
      <span v-for="item in statusSummary" :key="item.status" class="legend-item">
        {{ item.status }}：<span data-testid="status-count">{{ item.count }}</span>
      </span>
    </p>

    <form class="filter-bar" @submit.prevent="submitQuery">
      <label v-for="field in filterFields" :key="field" class="filter-item">
        <span>{{ field }}</span>
        <input v-model="filters[field]" :data-testid="`filter-${field}`" :placeholder="`按${field}检索`" />
      </label>
      <button class="btn primary" data-testid="query" type="submit">查询</button>
      <button class="btn ghost" data-testid="reset" type="button" @click="resetFilters">重置条件</button>
      <span class="filter-hint">查询条件在点击「查询」后生效；导出始终使用当前已生效的筛选范围，翻页不改变它。</span>
    </form>

    <div class="table-scroll" :aria-busy="loading">
      <table class="data-table">
        <thead>
          <tr>
            <th v-for="column in meta.fields" :key="column">{{ column }}</th>
            <th>当前状态</th>
            <th>可执行动作</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="row in rows" :key="String(row.id)" :data-testid="`row-${row.id}`" :data-status="String(row.status)">
            <td v-for="column in meta.fields" :key="column">{{ row[column] ?? '—' }}</td>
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
            </td>
          </tr>
          <tr v-if="!rows.length && !loading">
            <td :colspan="meta.fields.length + 2" class="empty-state">
              暂无{{ meta.name }}数据，可先登记{{ meta.entity }}
            </td>
          </tr>
        </tbody>
      </table>
    </div>

    <nav class="pagination" data-testid="pagination" aria-label="列表分页">
      <span class="pagination-info" data-testid="pagination-info">
        <template v-if="loading">加载中…</template>
        <template v-else>第 {{ page }} / {{ totalPages }} 页 · 共 {{ total }} 条</template>
      </span>
      <div class="pagination-buttons">
        <button class="btn page-btn" data-testid="page-first" type="button" aria-label="第一页" :disabled="page <= 1 || loading" @click="goPage(1)">首页</button>
        <button class="btn page-btn" data-testid="page-prev" type="button" aria-label="上一页" :disabled="page <= 1 || loading" @click="goPage(page - 1)">上一页</button>
        <template v-for="(item, index) in pageItems" :key="`${item}-${index}`">
          <span v-if="item === 'ellipsis'" class="page-ellipsis" aria-hidden="true">…</span>
          <button
            v-else
            class="btn page-btn page-num"
            :class="{ active: item === page }"
            type="button"
            :data-testid="`page-number-${item}`"
            :aria-label="`第 ${item} 页`"
            :aria-current="item === page ? 'page' : undefined"
            :disabled="loading"
            @click="goPage(item)"
          >
            {{ item }}
          </button>
        </template>
        <button class="btn page-btn" data-testid="page-next" type="button" aria-label="下一页" :disabled="page >= totalPages || loading" @click="goPage(page + 1)">下一页</button>
        <button class="btn page-btn" data-testid="page-last" type="button" aria-label="跳转到最后一页" :disabled="page >= totalPages || loading" @click="goPage(totalPages)">末页</button>
      </div>
      <label class="pagination-jump">
        跳至
        <input v-model="jumpPage" data-testid="page-jump" type="number" min="1" :max="totalPages" aria-label="跳转页码" @keydown.enter.prevent="jumpToPage" />
        页
        <button class="btn page-btn" data-testid="page-jump-btn" type="button" @click="jumpToPage">确定</button>
      </label>
      <label class="pagination-size">
        每页
        <select v-model.number="pageSize" data-testid="page-size" aria-label="每页条数" @change="changeSize">
          <option :value="20">20</option>
          <option :value="50">50</option>
          <option :value="100">100</option>
        </select>
        条
      </label>
    </nav>

    <div v-if="showCreate" class="modal-backdrop" data-testid="create-modal" @click.self="showCreate = false">
      <form class="modal" @submit.prevent="submitCreate">
        <h3>登记{{ meta.entity }}</h3>
        <label v-for="field in meta.fields" :key="field" class="create-field">
          <span>{{ field }}</span>
          <input v-model="createValues[field]" :data-testid="`create-${field}`" :required="meta.fields.slice(0, 3).includes(field)" />
        </label>
        <div class="page-actions">
          <button class="btn" type="button" @click="showCreate = false">取消</button>
          <button class="btn primary" data-testid="submit-create" type="submit" :disabled="creating">
            {{ creating ? '提交中…' : '确认登记' }}
          </button>
        </div>
      </form>
    </div>

    <HandoverDialog
      v-if="handoverOpen"
      :module-key="meta.key"
      :meta="meta"
      :params="appliedParams"
      :total="total"
      @close="handoverOpen = false"
    />

    <footer class="page-foot">
      <span data-testid="list-total">共 {{ total }} 条{{ meta.name }}记录</span>
      <span v-if="errorMessage" class="error-text" data-testid="list-error">{{ errorMessage }}</span>
    </footer>
  </section>
</template>

<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'

import {
  createEntry,
  downloadEntries,
  fetchListPage,
  moduleMeta,
  runAction as applyAction,
  type QueryParams,
} from '@/api/backend-service'
import type { EntryRow } from '@/data/types'
import HandoverDialog from '@/components/HandoverDialog.vue'

const props = defineProps<{ moduleKey: string }>()
const meta = moduleMeta(props.moduleKey)
const rows = ref<EntryRow[]>([])
const total = ref(0)
const serverSummary = ref<Record<string, number>>({})
const errorMessage = ref('')
const filters = ref<Record<string, string>>({})
// 已生效筛选的不可变快照：查询提交时更新；分页、导出、交接都引用它。
const appliedParams = ref<QueryParams>({})
const filterFields = meta.fields.slice(0, 3)
const showCreate = ref(false)
const creating = ref(false)
const createValues = ref<Record<string, string>>({})
const exporting = ref(false)
const handoverOpen = ref(false)

// ---- 真正的服务端分页：首屏只请求第 1 页，绝不预取余页、不做定时翻页 ----
const page = ref(1)
const pageSize = ref(20)
const jumpPage = ref('')
const loading = ref(false)
const totalPages = computed(() => Math.max(1, Math.ceil(total.value / pageSize.value)))

const pageItems = computed<(number | 'ellipsis')[]>(() => {
  const last = totalPages.value
  const current = page.value
  if (last <= 7) return Array.from({ length: last }, (_, index) => index + 1)
  const items: (number | 'ellipsis')[] = [1]
  const start = Math.max(2, current - 1)
  const end = Math.min(last - 1, current + 1)
  if (start > 2) items.push('ellipsis')
  for (let p = start; p <= end; p += 1) items.push(p)
  if (end < last - 1) items.push('ellipsis')
  items.push(last)
  return items
})

const confirmedStatus = meta.statuses.includes('已确认') ? '已确认' : meta.statuses[meta.statuses.length - 1]
const stats = computed(() => [
  { label: meta.metrics[0], value: total.value },
  {
    label: meta.metrics[1],
    value: serverSummary.value[meta.statuses[1]] ?? rows.value.filter((row) => row.status === meta.statuses[1]).length,
  },
  {
    label: meta.metrics[2],
    value: serverSummary.value[confirmedStatus] ?? rows.value.filter((row) => String(row.status) === confirmedStatus).length,
  },
])
const statusSummary = computed(() =>
  meta.statuses.map((status) => ({
    status,
    count: serverSummary.value[status] ?? rows.value.filter((row) => String(row.status) === status).length,
  })),
)

function draftParams(): QueryParams {
  return Object.fromEntries(
    Object.entries(filters.value)
      .map(([key, value]) => [key, String(value ?? '').trim()])
      .filter(([, value]) => value !== ''),
  )
}

let listGeneration = 0
let listAbort: AbortController | null = null

async function loadPage(targetPage?: number): Promise<void> {
  const wanted = Math.min(Math.max(1, targetPage ?? page.value), totalPages.value || Number.MAX_SAFE_INTEGER)
  const generation = ++listGeneration
  listAbort?.abort()
  const controller = new AbortController()
  listAbort = controller
  loading.value = true
  errorMessage.value = ''
  try {
    const payload = await fetchListPage(meta.key, appliedParams.value, wanted, pageSize.value, controller.signal)
    // 并发改条件/快速翻页时，旧请求哪怕晚到也不能覆盖新条件的计数与列表。
    if (generation !== listGeneration) return
    rows.value = payload.items
    total.value = payload.total
    page.value = payload.page
    serverSummary.value = payload.summary ?? {}
    jumpPage.value = ''
  } catch (error) {
    if (generation !== listGeneration) return
    if (error instanceof DOMException && error.name === 'AbortError') return
    errorMessage.value = error instanceof Error ? error.message : '业务列表读取失败'
  } finally {
    if (generation === listGeneration) loading.value = false
  }
}

function submitQuery(): void {
  appliedParams.value = draftParams()
  page.value = 1
  void loadPage(1)
}

function resetFilters(): void {
  filters.value = {}
  appliedParams.value = {}
  page.value = 1
  void loadPage(1)
}

function goPage(target: number): void {
  if (loading.value) return
  const targetPage = Math.min(Math.max(1, target), totalPages.value)
  if (targetPage === page.value) return
  page.value = targetPage
  void loadPage(targetPage)
}

function jumpToPage(): void {
  const value = Number.parseInt(jumpPage.value, 10)
  if (Number.isFinite(value)) goPage(value)
}

function changeSize(): void {
  page.value = 1
  void loadPage(1)
}

async function exportRows(): Promise<void> {
  if (exporting.value) return
  exporting.value = true
  errorMessage.value = ''
  try {
    // 快照在点击这一刻固定：之后继续翻页只发分页请求，导出范围始终是点击时的筛选。
    await downloadEntries(meta.key, appliedParams.value, `${meta.key}.csv`)
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '导出失败'
  } finally {
    exporting.value = false
  }
}

function openCreate(): void {
  createValues.value = Object.fromEntries(meta.fields.map((field) => [field, '']))
  errorMessage.value = ''
  showCreate.value = true
}

async function submitCreate(): Promise<void> {
  creating.value = true
  errorMessage.value = ''
  try {
    const result = await createEntry(meta.key, createValues.value)
    if (!result.ok) throw new Error(result.message)
    showCreate.value = false
    await loadPage()
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '登记失败'
  } finally {
    creating.value = false
  }
}

async function runAction(action: string, row: EntryRow): Promise<void> {
  errorMessage.value = ''
  try {
    const result = await applyAction(meta.key, Number(row.id), action)
    if (!result.ok) throw new Error(result.message)
    await loadPage()
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '操作失败'
  }
}

onMounted(() => {
  // 冷启动只发一次列表分页请求（第 1 页）；没有任何定时器或余页预取。
  void loadPage(1)
})
</script>

<style scoped>
.pagination {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 10px 14px;
  margin: 12px 0 4px;
  padding: 10px 12px;
  background: #fff;
  border: 1px solid var(--border);
  border-radius: 10px;
}
.pagination-info { font-size: 13px; color: var(--muted); white-space: nowrap; }
.pagination-buttons { display: flex; flex-wrap: wrap; align-items: center; gap: 6px; }
.page-btn { min-height: 32px; padding: 4px 10px; font-size: 13px; }
.page-num { min-width: 34px; padding: 4px 8px; font-family: 'IBM Plex Mono', monospace; }
.page-num.active { background: var(--brand); border-color: var(--brand); color: #fff; font-weight: 700; }
.page-ellipsis { color: var(--muted); padding: 0 2px; }
.pagination-jump, .pagination-size { display: flex; align-items: center; gap: 6px; font-size: 13px; color: var(--muted); }
.pagination-jump input { width: 64px; border: 1px solid #9eafa4; border-radius: 6px; padding: 5px 8px; font: inherit; }
.pagination-size select { border: 1px solid #9eafa4; border-radius: 6px; padding: 5px 6px; font: inherit; background: #fff; }
.filter-hint { flex-basis: 100%; font-size: 12px; color: var(--muted); }
</style>
