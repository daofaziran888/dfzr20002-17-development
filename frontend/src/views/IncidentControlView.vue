<template>
  <section class="page">
    <header class="page-head">
      <div>
        <h2>事件封闭与复查</h2>
        <p class="page-desc">
          批量封闭突发事件影响的展位、按事件开具复查许可，按展位查看还能办哪些复查和进场操作。
        </p>
      </div>
      <div class="page-actions">
        <button class="btn" data-testid="close-refresh" type="button" @click="reloadAll">刷新</button>
      </div>
    </header>

    <p v-if="errorMessage" class="error-text" data-testid="close-error">{{ errorMessage }}</p>
    <p v-if="noticeMessage" class="notice-text" data-testid="close-notice">{{ noticeMessage }}</p>

    <div class="control-grid">
      <!-- 批量封闭 -->
      <section class="control-card">
        <h4>批量封闭</h4>
        <p class="hint">勾选事件后一次性封闭它影响的全部展位；重复提交不会重复封闭。</p>
        <table class="data-table">
          <thead>
            <tr>
              <th><input v-model="selectAll" type="checkbox" data-testid="select-all" @change="toggleAll" /></th>
              <th>事件</th>
              <th>类型</th>
              <th>发生位置</th>
              <th>处置班组</th>
              <th>状态</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="row in incidents" :key="String(row.id)" :data-testid="`incident-${row.id}`">
              <td>
                <input v-model="selectedIncidentIds" type="checkbox" :value="Number(row.id)" />
              </td>
              <td>#{{ row.id }}</td>
              <td>{{ row['事件类型'] }}</td>
              <td>{{ row['发生位置'] }}</td>
              <td>{{ row['处置班组'] }}</td>
              <td>{{ row.status }}</td>
            </tr>
            <tr v-if="!incidents.length">
              <td colspan="6" class="empty-state">暂无突发事件</td>
            </tr>
          </tbody>
        </table>
        <div class="page-actions action-row">
          <button
            class="btn primary"
            data-testid="batch-close"
            type="button"
            :disabled="submitting || !selectedIncidentIds.length"
            @click="runBatchClose"
          >
            {{ submitting ? '封闭中…' : `封闭选中事件（${selectedIncidentIds.length}）` }}
          </button>
        </div>
        <ul v-if="lastBatch?.length" class="result-list" data-testid="batch-result">
          <li v-for="line in lastBatch" :key="line">{{ line }}</li>
        </ul>
      </section>

      <!-- 按展位查看 -->
      <section class="control-card">
        <h4>按展位查看</h4>
        <form class="filter-bar" @submit.prevent="loadBooth">
          <label class="filter-item">
            <span>展位编号</span>
            <input v-model="boothNo" data-testid="booth-control-input" placeholder="如 BOOT-A02" />
          </label>
          <button class="btn primary" data-testid="booth-control-query" type="submit">查看</button>
        </form>

        <div v-if="booth" class="booth-panel" data-testid="booth-control-panel">
          <p class="booth-summary">
            <strong>{{ booth.booth_no }}</strong>
            有效封闭 {{ booth.active_closure_count }} 笔
            <span :class="booth.entry.allowed ? 'text-success' : 'text-danger'">
              · {{ booth.entry.allowed ? '可以进场' : '暂不能进场' }}
            </span>
          </p>
          <p class="hint">{{ booth.entry.reason }}</p>

          <div v-for="restriction in booth.restrictions" :key="restriction.closure_id" class="restriction">
            <div class="restriction-head">
              <span class="tag">{{ restriction.incident_type }}</span>
              <span>事件 #{{ restriction.incident_id }}</span>
              <span class="hint">复查班组：{{ restriction.team }}</span>
            </div>
            <p class="hint">
              复查结论：{{ restriction.report_conclusions.length ? restriction.report_conclusions.join('、') : '暂无' }}
            </p>
            <div v-if="restriction.can_recheck" class="report-form">
              <label class="create-field">
                <span>复查班组</span>
                <input v-model="reportTeam[restriction.closure_id]" data-testid="report-team" />
              </label>
              <label class="create-field">
                <span>复查结论</span>
                <select v-model="reportConclusion[restriction.closure_id]" data-testid="report-conclusion">
                  <option value="合格">合格</option>
                  <option value="不合格">不合格</option>
                </select>
              </label>
              <label class="create-field">
                <span>复查报告说明</span>
                <input v-model="reportSummary[restriction.closure_id]" data-testid="report-summary" />
              </label>
              <button
                class="btn primary"
                type="button"
                data-testid="submit-report"
                :disabled="submitting"
                @click="submitReport(restriction)"
              >
                提交复查报告
              </button>
            </div>
            <p v-else class="hint">本笔事件没有待办复查许可</p>
          </div>
          <p v-if="!booth.restrictions.length" class="empty-state">该展位没有未解除的封闭</p>
        </div>
      </section>
    </div>
  </section>
</template>

<script setup lang="ts">
import { onMounted, ref } from 'vue'

import { listEntries } from '@/api/backend-service'
import {
  batchCloseIncidents,
  fetchBoothControl,
  submitRecheckReport,
} from '@/api/exhibition-client'
import type { BoothControl, RecheckRestriction } from '@/data/exhibition-types'
import type { EntryRow as IncidentRow } from '@/data/types'

const incidents = ref<IncidentRow[]>([])
const selectedIncidentIds = ref<number[]>([])
const selectAll = ref(false)
const boothNo = ref('BOOT-A02')
const booth = ref<BoothControl | null>(null)
const errorMessage = ref('')
const noticeMessage = ref('')
const submitting = ref(false)
const lastBatch = ref<string[]>([])
const reportTeam = ref<Record<number, string>>({})
const reportConclusion = ref<Record<number, string>>({})
const reportSummary = ref<Record<number, string>>({})

function toggleAll() {
  selectedIncidentIds.value = selectAll.value ? incidents.value.map((row) => Number(row.id)) : []
}

async function reloadAll() {
  errorMessage.value = ''
  try {
    const page = await listEntries('incident')
    incidents.value = page.items
    if (boothNo.value) await loadBooth()
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '加载失败'
  }
}

async function runBatchClose() {
  submitting.value = true
  errorMessage.value = ''
  noticeMessage.value = ''
  lastBatch.value = []
  try {
    const result = await batchCloseIncidents(selectedIncidentIds.value)
    const lines: string[] = [result.reason]
    for (const item of result.opened) {
      lines.push(`封闭 ${item.booth_no}（事件 #${item.incident_id}，${item.incident_type}）→ 复查许可 ${item.permit_id}`)
    }
    for (const item of result.already_closed) {
      lines.push(`${item.booth_no} 已封闭，未重复封闭（事件 #${item.incident_id}）`)
    }
    for (const item of result.already_lifted) {
      lines.push(`${item.booth_no} 限制已解除，未重新封闭（事件 #${item.incident_id}）`)
    }
    lastBatch.value = lines
    await reloadAll()
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '批量封闭失败'
  } finally {
    submitting.value = false
  }
}

async function loadBooth() {
  errorMessage.value = ''
  try {
    const result = await fetchBoothControl(boothNo.value.trim())
    booth.value = result
    for (const restriction of result.restrictions) {
      reportTeam.value[restriction.closure_id] = restriction.team
      reportConclusion.value[restriction.closure_id] = '合格'
      reportSummary.value[restriction.closure_id] = ''
    }
  } catch (error) {
    booth.value = null
    errorMessage.value = error instanceof Error ? error.message : '展位状态读取失败'
  }
}

async function submitReport(restriction: RecheckRestriction) {
  if (!restriction.permit_id) return
  submitting.value = true
  errorMessage.value = ''
  noticeMessage.value = ''
  try {
    const result = await submitRecheckReport(restriction.permit_id, {
      team: reportTeam.value[restriction.closure_id] ?? '',
      conclusion: reportConclusion.value[restriction.closure_id] ?? '合格',
      summary: reportSummary.value[restriction.closure_id] ?? '',
    })
    noticeMessage.value = result.reason
    await loadBooth()
    await reloadAll()
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '复查报告提交失败'
  } finally {
    submitting.value = false
  }
}

onMounted(reloadAll)
</script>

<style scoped>
.control-grid { display: grid; grid-template-columns: 1fr 1fr; gap: 16px; }
.control-card { background: #fff; border: 1px solid var(--border); border-radius: 8px; padding: 16px; }
.control-card h4 { margin: 0 0 6px; }
.hint { color: var(--muted); font-size: 12px; margin: 4px 0; }
.action-row { margin-top: 12px; }
.result-list { margin: 8px 0 0; padding-left: 18px; font-size: 13px; }
.booth-summary { font-size: 14px; margin: 8px 0 4px; }
.restriction { border: 1px solid var(--border); border-radius: 6px; padding: 10px; margin-bottom: 10px; }
.restriction-head { display: flex; gap: 10px; align-items: center; font-size: 13px; }
.tag { background: #e8f4ff; color: var(--brand); border-radius: 4px; padding: 1px 6px; font-size: 12px; }
.report-form { margin-top: 8px; }
.notice-text { color: #15803d; }
.text-success { color: #52c41a; }
.text-danger { color: #f5222d; }
@media (max-width: 960px) { .control-grid { grid-template-columns: 1fr; } }
</style>
