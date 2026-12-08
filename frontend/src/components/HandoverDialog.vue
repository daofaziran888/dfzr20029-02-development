<template>
  <div class="modal-backdrop handover-backdrop" data-testid="handover-panel" role="dialog" aria-modal="true" aria-label="交接名单">
    <div class="modal handover-modal" @click.stop>
      <header class="handover-head">
        <div>
          <h3>交接名单 · {{ meta.name }}</h3>
          <p class="handover-sub">同一交接号对应一次真实、可复核的名单；数据变化后可完成旧版，或撤销领取并重新确认新版。</p>
        </div>
        <button class="btn ghost" type="button" data-testid="handover-close" aria-label="关闭交接面板" @click="emit('close')">
          关闭
        </button>
      </header>

      <div class="handover-scope" data-testid="handover-scope">
        <span>当前筛选范围：<strong>{{ scopeText }}</strong></span>
        <span class="handover-total">列表匹配 {{ total }} 条</span>
        <label class="claimer">交接人
          <input v-model="claimer" data-testid="handover-claimer" maxlength="20" />
        </label>
      </div>

      <div class="handover-actions-row">
        <button
          class="btn primary"
          type="button"
          data-testid="handover-claim"
          :disabled="busy !== '' || !!view"
          @click="claim"
        >
          {{ view ? '已领取交接名单' : '领取交接名单（冻结当前范围）' }}
        </button>
        <button class="btn" type="button" data-testid="handover-refresh" :disabled="!view || busy !== ''" @click="refresh">
          刷新范围比对
        </button>
      </div>

      <p v-if="error" class="error-text" data-testid="handover-error">{{ error }}</p>
      <p v-if="message" class="handover-ok" data-testid="handover-message">{{ message }}</p>

      <template v-if="view">
        <section class="handover-cert" data-testid="handover-cert">
          <div class="cert-row">
            <span>交接号</span>
            <strong class="handover-no" data-testid="handover-no">{{ view.handover_no }}</strong>
            <span class="rev-badge" :data-state="view.state" data-testid="handover-state">{{ stateLabel }}</span>
          </div>
          <div class="cert-grid">
            <div><span>当前版本</span><strong data-testid="handover-rev">第 {{ view.current_rev }} 版</strong></div>
            <div><span>名单编号数</span><strong data-testid="handover-count">{{ view.current.total }}</strong></div>
            <div><span>列序</span><strong>{{ view.current.columns.join(' / ') }}</strong></div>
            <div class="cert-hash"><span>名单指纹（SHA-256）</span><code :title="view.current.content_hash">{{ view.current.content_hash }}</code></div>
          </div>
          <p class="first-segment" data-testid="handover-first-segment">
            首段已取走：第 1 段 {{ firstSegmentText }}（共 {{ view.current.segment_count }} 段，每段 {{ view.current.segment_size }} 条）。
          </p>
          <div class="handover-downloads">
            <button class="btn" type="button" data-testid="handover-download-current" :disabled="busy !== ''" @click="downloadCurrent">
              下载当前版本 CSV（服务端快照）
            </button>
            <button class="btn" type="button" data-testid="handover-segment-download" :disabled="busy !== ''" @click="segmentedDownload">
              分段领取并拼装 CSV
            </button>
          </div>
          <div v-if="progress" class="segment-progress" data-testid="handover-progress">
            <div class="progress-bar"><span :style="{ width: `${(progress.done / progress.total) * 100}%` }"></span></div>
            <span>分段领取 {{ progress.done }}/{{ progress.total }}</span>
          </div>
        </section>

        <section v-if="view.drift && view.drift.conflict" class="conflict-box" data-testid="handover-conflict">
          <h4>范围冲突：领取后数据已变化</h4>
          <p>
            领取时冻结 {{ view.drift.frozen_total }} 个编号；按同一筛选条件重查当前有效名单为
            {{ view.drift.live_total }} 条。
            已撤回/移出 <strong data-testid="conflict-removed-count">{{ view.drift.removed_ids.length }}</strong> 条，
            新进入 <strong data-testid="conflict-added-count">{{ view.drift.added_ids.length }}</strong> 条。
          </p>
          <ul class="diff-list">
            <li v-for="item in view.drift.removed_items ?? []" :key="`r-${item.id}`" :data-testid="`conflict-removed-${item.id}`">
              移出：编号 {{ item.id }}「{{ item.name }}」（{{ item.status }}）
            </li>
            <li v-for="item in view.drift.added_items ?? []" :key="`a-${item.id}`" :data-testid="`conflict-added-${item.id}`">
              新增：编号 {{ item.id }}「{{ item.name }}」（{{ item.status }}）
            </li>
          </ul>
          <div v-if="view.state === 'claimed' && view.current_rev === 1" class="resolve-row">
            <button class="btn primary" type="button" data-testid="handover-complete-old" :disabled="busy !== ''" @click="completeOld">
              完成已领取的旧名单（按冻结快照交付）
            </button>
            <button class="btn warn" type="button" data-testid="handover-reconfirm" :disabled="busy !== ''" @click="reconfirm">
              撤销领取，同一交接号重新确认完整名单
            </button>
          </div>
        </section>

        <section v-if="view.reconciliation" class="reconcile-box" data-testid="handover-reconcile">
          <h4>向下游交代：新旧名单核对有效性（第 {{ view.reconciliation.from_rev }} → 第 {{ view.reconciliation.to_rev }} 版）</h4>
          <p class="reconcile-notice" data-testid="handover-reconcile-notice">{{ view.reconciliation.downstream.notice }}</p>
          <div class="reconcile-counts">
            <span data-testid="reconcile-retained">仍有效 {{ view.reconciliation.retained_ids.length }} 个编号，此前核对继续有效</span>
            <span class="invalid" data-testid="reconcile-invalidated">已失效 {{ view.reconciliation.removed_ids.length }} 个：{{ view.reconciliation.removed_ids.join('、') || '无' }}</span>
            <span class="added" data-testid="reconcile-new">待核对新增 {{ view.reconciliation.added_ids.length }} 个：{{ view.reconciliation.added_ids.join('、') || '无' }}</span>
          </div>
          <table class="reconcile-table">
            <thead><tr><th>编号</th><th>变化</th><th>下游核对状态</th><th>名称/状态</th></tr></thead>
            <tbody>
              <tr
                v-for="item in changedItems"
                :key="`rec-${item.id}-${item.change}`"
                :data-testid="`reconcile-row-${item.id}`"
                :data-change="item.change"
              >
                <td>{{ item.id }}</td>
                <td>{{ changeLabel(item.change) }}</td>
                <td>{{ downstreamLabel(item.downstream) }}</td>
                <td>{{ item.name || '—' }} {{ item.old_status ? `（旧状态：${item.old_status}）` : '' }}{{ item.new_status ? `（新状态：${item.new_status}）` : '' }}</td>
              </tr>
            </tbody>
          </table>
          <div class="handover-downloads">
            <button class="btn primary" type="button" data-testid="handover-download-new" :disabled="busy !== ''" @click="downloadCurrent">
              下载第 {{ view.current_rev }} 版完整 CSV
            </button>
            <button class="btn" type="button" data-testid="handover-complete-current" :disabled="busy !== '' || view.state !== 'claimed'" @click="completeCurrent">
              完成当前第 {{ view.current_rev }} 版交付
            </button>
          </div>
        </section>

        <section class="verify-box" data-testid="handover-verify-box">
          <h4>复核 CSV 是否对应本交接名单</h4>
          <p class="verify-hint">选择已下载的 CSV（列序须为 {{ view.current.columns.join('、') }}），服务端按表头列序、编号序列与单元格逐行比对。</p>
          <input type="file" accept=".csv,text/csv" data-testid="handover-verify-file" @change="onVerifyFile" />
          <div v-if="verifyResult" class="verify-result" :class="{ ok: verifyResult.ok, bad: !verifyResult.ok }" data-testid="handover-verify-result">
            <strong>{{ verifyResult.ok ? '复核通过：' : '复核未通过：' }}</strong>{{ verifyResult.message }}
            <span v-if="!verifyResult.ok">
              表头一致={{ verifyResult.header_order_ok }}；编号序列一致={{ verifyResult.id_sequence_ok }}；
              期望 {{ verifyResult.expected_total }} 行 / 实际 {{ verifyResult.actual_rows }} 行；
              重复 {{ verifyResult.duplicate_ids.join('、') || '无' }}；
              缺失 {{ verifyResult.missing_ids.join('、') || '无' }}；
              多余 {{ verifyResult.extra_ids.join('、') || '无' }}。
            </span>
          </div>
        </section>
      </template>
    </div>
  </div>
</template>

<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref } from 'vue'

import type { ModuleMeta } from '@/data/types'
import type { QueryParams } from '@/api/backend-service'
import {
  assembleRevisionCsv,
  claimHandover,
  completeHandover,
  downloadCsvText,
  downloadRevisionCsv,
  getHandover,
  revokeHandover,
  verifyCsv,
  type HandoverView,
  type ReconcileItem,
  type VerifyResult,
} from '@/api/handover'

const props = defineProps<{
  moduleKey: string
  meta: ModuleMeta
  params: QueryParams
  total: number
}>()
const emit = defineEmits<{ close: [] }>()

const view = ref<HandoverView | null>(null)
const busy = ref('')
const error = ref('')
const message = ref('')
const claimer = ref('值班员')
const progress = ref<{ done: number; total: number } | null>(null)
const verifyResult = ref<VerifyResult | null>(null)
let segmentAbort: AbortController | null = null

const scopeText = computed(() => {
  const entries = Object.entries(props.params).filter(([, value]) => String(value).trim() !== '')
  if (!entries.length) return '默认筛选（全部 ' + props.total + ' 条）'
  return entries.map(([key, value]) => `${key}=${value}`).join('，') + `（列表 ${props.total} 条）`
})

const stateLabel = computed(() => {
  const state = view.value?.state ?? ''
  if (state === 'claimed') return '已领取'
  if (state === 'completed') return '已完成交付'
  if (state === 'superseded') return '已撤销/被新版取代'
  return state
})

const firstSegmentText = computed(() => {
  const current = view.value?.current
  if (!current || !current.ids.length) return '无记录'
  const size = current.segment_size ?? 100
  const first = current.ids.slice(0, size)
  return `编号 ${first[0]}–${first[first.length - 1]}（${first.length} 条）`
})

const changedItems = computed<ReconcileItem[]>(() => {
  const rec = view.value?.reconciliation
  if (!rec) return []
  return rec.items.filter((item) => item.change !== 'retained')
})

function changeLabel(change: ReconcileItem['change']): string {
  return change === 'removed' ? '移出名单' : change === 'added' ? '新增进入' : '保留'
}

function downstreamLabel(state: ReconcileItem['downstream']): string {
  if (state === 'prior_check_valid') return '此前核对继续有效'
  if (state === 'prior_check_invalidated') return '此前核对失效，须移除'
  return '新增，待核对'
}

async function run(action: string, fn: () => Promise<void>): Promise<void> {
  if (busy.value) return
  busy.value = action
  error.value = ''
  message.value = ''
  try {
    await fn()
  } catch (err) {
    error.value = err instanceof Error ? err.message : '交接操作失败'
  } finally {
    busy.value = ''
  }
}

async function claim(): Promise<void> {
  await run('claim', async () => {
    view.value = await claimHandover(props.moduleKey, { ...props.params }, claimer.value || '值班员')
    message.value = `已领取交接号 ${view.value.handover_no} 的第 1 版名单（${view.value.current.total} 个编号），首段已可取。`
  })
}

async function refresh(): Promise<void> {
  if (!view.value) return
  const no = view.value.handover_no
  await run('refresh', async () => {
    view.value = await getHandover(props.moduleKey, no)
    message.value = '已按当前数据重新比对同一交接号的范围。'
  })
}

async function downloadCurrent(): Promise<void> {
  if (!view.value) return
  const target = view.value.current
  await run('download', async () => {
    await downloadRevisionCsv(props.moduleKey, view.value!.handover_no, target.rev)
    message.value = `已下载交接号 ${view.value!.handover_no} 第 ${target.rev} 版 CSV（${target.total} 个编号，列序与领取时一致）。`
  })
}

async function segmentedDownload(): Promise<void> {
  if (!view.value) return
  const snapshot = view.value
  segmentAbort = new AbortController()
  progress.value = { done: 0, total: snapshot.current.segment_count }
  await run('segment', async () => {
    try {
      const csvText = await assembleRevisionCsv(
        props.moduleKey,
        snapshot,
        snapshot.current.rev,
        (done, total) => {
          progress.value = { done, total }
        },
        segmentAbort?.signal,
      )
      downloadCsvText(`${props.moduleKey}-${snapshot.handover_no}-r${snapshot.current.rev}-segments.csv`, csvText)
      message.value = '分段领取完成并已拼装下载：表头只写一次，编号按序且每个恰好一次。'
    } finally {
      progress.value = null
      segmentAbort = null
    }
  })
}

async function completeOld(): Promise<void> {
  if (!view.value) return
  const no = view.value.handover_no
  await run('complete-old', async () => {
    view.value = await completeHandover(props.moduleKey, no, '按领取时冻结的旧名单完成交付')
    await downloadRevisionCsv(props.moduleKey, no, 1)
    message.value = `旧名单（第 1 版，${view.value.current.total} 个编号）已完成交付，CSV 来自领取时的冻结快照，未受后续变更影响。`
  })
}

async function reconfirm(): Promise<void> {
  if (!view.value) return
  const no = view.value.handover_no
  await run('reconfirm', async () => {
    view.value = await revokeHandover(props.moduleKey, no, { ...props.params }, '范围冲突，撤销领取并重新确认')
    const rec = view.value.reconciliation
    await downloadRevisionCsv(props.moduleKey, no, view.value.current.rev)
    message.value = rec
      ? `已撤销第 ${rec.from_rev} 版领取并确认第 ${rec.to_rev} 版完整名单：移出 ${rec.removed_ids.length} 个、新增 ${rec.added_ids.length} 个；下游核对有效性见下方交代。`
      : '已在同一交接号下重新确认名单。'
  })
}

async function completeCurrent(): Promise<void> {
  if (!view.value) return
  const no = view.value.handover_no
  const rev = view.value.current.rev
  await run('complete-current', async () => {
    view.value = await completeHandover(props.moduleKey, no, `完成第 ${rev} 版交付`)
    message.value = `第 ${rev} 版名单已完成交付。`
  })
}

async function onVerifyFile(event: Event): Promise<void> {
  const input = event.target as HTMLInputElement
  const file = input.files?.[0]
  if (!file || !view.value) return
  error.value = ''
  try {
    const csvText = await file.text()
    verifyResult.value = await verifyCsv(
      props.moduleKey,
      view.value.handover_no,
      view.value.current.rev,
      csvText,
    )
  } catch (err) {
    error.value = err instanceof Error ? err.message : 'CSV 复核失败'
  }
}

function onKeydown(event: KeyboardEvent): void {
  if (event.key === 'Escape') emit('close')
}

onMounted(() => window.addEventListener('keydown', onKeydown))
onBeforeUnmount(() => {
  window.removeEventListener('keydown', onKeydown)
  segmentAbort?.abort()
})
</script>

<style scoped>
.handover-backdrop { z-index: 40; }
.handover-modal { width: min(860px, 100%); }
.handover-head { display: flex; justify-content: space-between; align-items: flex-start; gap: 12px; }
.handover-head h3 { margin: 0 0 4px; font-size: 18px; }
.handover-sub { margin: 0; color: var(--muted); font-size: 12px; line-height: 1.6; }
.handover-scope { display: flex; flex-wrap: wrap; gap: 8px 16px; align-items: center; margin: 14px 0; padding: 10px 12px; background: #f4f7f5; border: 1px solid var(--border); border-radius: 8px; font-size: 13px; }
.handover-total { color: var(--brand); font-weight: 700; }
.claimer { margin-left: auto; display: flex; align-items: center; gap: 6px; font-size: 12px; color: var(--muted); }
.claimer input { width: 110px; border: 1px solid #9eafa4; border-radius: 6px; padding: 6px 8px; font: inherit; }
.handover-actions-row { display: flex; flex-wrap: wrap; gap: 10px; margin-bottom: 8px; }
.handover-ok { color: #166534; background: #ecfdf3; border: 1px solid #b7e4c7; border-radius: 8px; padding: 8px 10px; font-size: 13px; }
.handover-cert, .conflict-box, .reconcile-box, .verify-box { border: 1px solid var(--border); border-radius: 10px; padding: 12px 14px; margin-top: 12px; background: #fff; }
.handover-cert { background: #fbfdfc; }
.cert-row { display: flex; align-items: center; gap: 10px; flex-wrap: wrap; }
.handover-no { font-family: 'IBM Plex Mono', monospace; font-size: 17px; letter-spacing: 0.02em; color: #14532d; }
.rev-badge { font-size: 12px; padding: 2px 10px; border-radius: 999px; border: 1px solid var(--border); background: #eef2f0; color: #344e40; }
.rev-badge[data-state='claimed'] { background: #fff7ed; border-color: #fdba74; color: #9a3412; }
.rev-badge[data-state='completed'] { background: #ecfdf3; border-color: #86efac; color: #166534; }
.rev-badge[data-state='superseded'] { background: #fef2f2; border-color: #fca5a5; color: #991b1b; }
.cert-grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(180px, 1fr)); gap: 8px 16px; margin: 10px 0; font-size: 12px; color: var(--muted); }
.cert-grid strong { display: block; color: #192e27; font-size: 13px; margin-top: 2px; word-break: break-all; }
.cert-hash code { font-size: 11px; color: #50665e; }
.first-segment { font-size: 12px; color: var(--muted); margin: 6px 0 10px; }
.handover-downloads, .resolve-row { display: flex; flex-wrap: wrap; gap: 10px; margin-top: 10px; }
.btn.warn { background: #b42318; border-color: #b42318; color: #fff; }
.segment-progress { display: flex; align-items: center; gap: 10px; margin-top: 10px; font-size: 12px; color: var(--muted); }
.progress-bar { flex: 1; height: 8px; background: #e6ede7; border-radius: 999px; overflow: hidden; }
.progress-bar span { display: block; height: 100%; background: var(--brand); transition: width 0.2s; }
.conflict-box { border-color: #f0c0b8; background: #fff8f6; }
.conflict-box h4, .reconcile-box h4, .verify-box h4 { margin: 0 0 8px; font-size: 15px; }
.diff-list { margin: 8px 0 0; padding-left: 18px; font-size: 13px; line-height: 1.8; }
.reconcile-notice { background: #f0f7f2; border-left: 4px solid var(--brand); padding: 10px 12px; border-radius: 0 8px 8px 0; font-size: 13px; line-height: 1.7; margin: 0 0 10px; }
.reconcile-counts { display: flex; flex-direction: column; gap: 4px; font-size: 13px; margin-bottom: 10px; }
.reconcile-counts .invalid { color: #b42318; }
.reconcile-counts .added { color: #9a3412; }
.reconcile-table { width: 100%; border-collapse: collapse; font-size: 12px; max-height: 220px; display: block; overflow-y: auto; }
.reconcile-table thead, .reconcile-table tbody { display: table; width: 100%; table-layout: fixed; }
.reconcile-table th, .reconcile-table td { border-bottom: 1px solid var(--border); padding: 6px 8px; text-align: left; word-break: break-all; }
.verify-hint { font-size: 12px; color: var(--muted); line-height: 1.6; }
.verify-result { margin-top: 10px; padding: 10px 12px; border-radius: 8px; font-size: 13px; line-height: 1.7; }
.verify-result.ok { background: #ecfdf3; border: 1px solid #86efac; color: #166534; }
.verify-result.bad { background: #fef2f2; border: 1px solid #fca5a5; color: #991b1b; }
@media (max-width: 720px) {
  .claimer { margin-left: 0; width: 100%; }
  .handover-modal { padding: 16px; }
}
</style>
