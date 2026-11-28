<template>
  <section class="module-panel" data-testid="safety-recheck-panel">
    <header class="panel-head">
      <div>
        <h3>事件复查许可</h3>
        <p class="hint">
          这里只显示与突发事件关联、且由本点位处置班组领到的复查许可。办理后只解除对应事件的限制，
          同展位其它事故的限制保持有效。
        </p>
      </div>
      <button class="btn" data-testid="safety-refresh" type="button" @click="load">刷新</button>
    </header>

    <form class="filter-bar" @submit.prevent="load">
      <label class="filter-item">
        <span>展位</span>
        <input v-model="boothNo" data-testid="safety-booth" placeholder="如 BOOT-A02" />
      </label>
      <label class="filter-item">
        <span>复查班组</span>
        <input v-model="team" data-testid="safety-team" placeholder="如 结构搭建组" />
      </label>
      <button class="btn primary" data-testid="safety-query" type="submit">打开许可</button>
    </form>

    <p v-if="errorMessage" class="error-text" data-testid="safety-error">{{ errorMessage }}</p>
    <p v-if="noticeMessage" class="notice-text" data-testid="safety-notice">{{ noticeMessage }}</p>

    <table class="data-table">
      <thead>
        <tr>
          <th>许可</th>
          <th>事件</th>
          <th>类型</th>
          <th>展位</th>
          <th>复查班组</th>
          <th>同展位其它限制</th>
          <th>复查结论</th>
          <th>操作</th>
        </tr>
      </thead>
      <tbody>
        <tr v-for="permit in permits" :key="permit.id" :data-testid="`permit-${permit.id}`">
          <td>{{ permit.permit_no }}</td>
          <td>#{{ permit.incident_id }}</td>
          <td>{{ permit.incident_type }}</td>
          <td>{{ permit.booth_no }}</td>
          <td>{{ permit.team }}</td>
          <td>
            <span v-for="other in permit.other_open_closures ?? []" :key="other.incident_id" class="other-tag">
              事件 #{{ other.incident_id }} {{ other.incident_type }}
            </span>
            <span v-if="!(permit.other_open_closures ?? []).length" class="hint">无</span>
          </td>
          <td>
            <select v-model="conclusion[permit.id]" data-testid="safety-conclusion">
              <option value="合格">合格</option>
              <option value="不合格">不合格</option>
            </select>
            <input v-model="summary[permit.id]" class="summary-input" data-testid="safety-summary" placeholder="报告说明" />
          </td>
          <td>
            <button class="link" data-testid="safety-submit" type="button" :disabled="busy" @click="submit(permit)">
              提交报告
            </button>
          </td>
        </tr>
        <tr v-if="!permits.length">
          <td colspan="8" class="empty-state">没有待办复查许可</td>
        </tr>
      </tbody>
    </table>
  </section>
</template>

<script setup lang="ts">
import { onMounted, ref } from 'vue'

import { request } from '@/api/client'
import { submitRecheckReport } from '@/api/exhibition-client'
import type { RecheckPermit } from '@/data/exhibition-types'

type SafetyPermit = RecheckPermit & {
  event_location?: string
  other_open_closures?: { incident_id: number; incident_type: string }[]
}

const permits = ref<SafetyPermit[]>([])
const boothNo = ref('')
const team = ref('')
const conclusion = ref<Record<number, string>>({})
const summary = ref<Record<number, string>>({})
const errorMessage = ref('')
const noticeMessage = ref('')
const busy = ref(false)

async function load() {
  errorMessage.value = ''
  noticeMessage.value = ''
  try {
    const params = new URLSearchParams()
    if (boothNo.value.trim()) params.set('booth_no', boothNo.value.trim())
    if (team.value.trim()) params.set('team', team.value.trim())
    const response = await request(`/api/incident-control/safety/permits?${params.toString()}`)
    if (!response.ok) throw new Error('复查许可读取失败')
    const payload = (await response.json()) as { items: SafetyPermit[] }
    permits.value = payload.items
    for (const permit of payload.items) {
      conclusion.value[permit.id] = conclusion.value[permit.id] ?? '合格'
      summary.value[permit.id] = summary.value[permit.id] ?? ''
    }
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '复查许可读取失败'
  }
}

async function submit(permit: SafetyPermit) {
  busy.value = true
  errorMessage.value = ''
  noticeMessage.value = ''
  try {
    const result = await submitRecheckReport(permit.id, {
      team: permit.team,
      conclusion: conclusion.value[permit.id] ?? '合格',
      summary: summary.value[permit.id] ?? '',
    })
    noticeMessage.value = result.reason
    await load()
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '复查报告提交失败'
  } finally {
    busy.value = false
  }
}

onMounted(load)
</script>

<style scoped>
.module-panel { background: #fff; border: 1px solid var(--border); border-radius: 8px; padding: 14px; margin-bottom: 16px; }
.panel-head { display: flex; justify-content: space-between; align-items: flex-start; gap: 12px; }
.panel-head h3 { margin: 0 0 4px; }
.hint { color: var(--muted); font-size: 12px; margin: 0; }
.other-tag { display: inline-block; background: #fff7e6; color: #d46b08; border-radius: 4px; padding: 1px 6px; font-size: 11px; margin: 1px 3px 1px 0; }
.summary-input { border: 1px solid var(--border); border-radius: 4px; padding: 3px 6px; margin-top: 4px; width: 100%; }
.notice-text { color: #15803d; }
</style>
