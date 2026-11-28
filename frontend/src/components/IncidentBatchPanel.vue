<template>
  <section class="module-panel" data-testid="incident-batch-panel">
    <header class="panel-head">
      <div>
        <h3>批量封闭</h3>
        <p class="hint">
          一次封闭选中事件影响的全部展位，并按事件开具复查许可。同一事件重复提交不会重复封闭；
          已解除的事件也不会被重新封上。
        </p>
      </div>
      <button
        class="btn primary"
        data-testid="incident-batch-close"
        type="button"
        :disabled="busy || !selectedIds.length"
        @click="runBatchClose"
      >
        {{ busy ? '封闭中…' : `封闭选中（${selectedIds.length}）` }}
      </button>
    </header>

    <p v-if="errorMessage" class="error-text" data-testid="incident-batch-error">{{ errorMessage }}</p>
    <ul v-if="resultLines.length" class="result-list" data-testid="incident-batch-result">
      <li v-for="line in resultLines" :key="line">{{ line }}</li>
    </ul>

    <table class="data-table">
      <thead>
        <tr>
          <th class="tick">
            <input v-model="selectAll" type="checkbox" data-testid="incident-select-all" @change="toggleAll" />
          </th>
          <th>事件</th>
          <th>类型</th>
          <th>发生位置</th>
          <th>处置班组</th>
          <th>状态</th>
          <th>当前封闭</th>
        </tr>
      </thead>
      <tbody>
        <tr v-for="row in rows" :key="String(row.id)" :data-testid="`incident-pick-${row.id}`">
          <td class="tick">
            <input v-model="selectedIds" type="checkbox" :value="Number(row.id)" />
          </td>
          <td>#{{ row.id }}</td>
          <td>{{ row['事件类型'] }}</td>
          <td>{{ row['发生位置'] }}</td>
          <td>{{ row['处置班组'] }}</td>
          <td>{{ row.status }}</td>
          <td>
            <span v-for="closure in closuresOf(row.id)" :key="closure.id" class="closure-tag" :class="closure.status === '封闭中' ? 'tag-open' : 'tag-lifted'">
              {{ closure.booth_no }} {{ closure.status }}
            </span>
            <span v-if="!closuresOf(row.id).length" class="hint">—</span>
          </td>
        </tr>
        <tr v-if="!rows.length">
          <td colspan="7" class="empty-state">暂无突发事件</td>
        </tr>
      </tbody>
    </table>
  </section>
</template>

<script setup lang="ts">
import { onMounted, ref } from 'vue'

import { batchCloseIncidents, fetchClosures } from '@/api/exhibition-client'
import type { IncidentClosure } from '@/data/exhibition-types'
import type { EntryRow } from '@/data/types'

const props = defineProps<{ rows: EntryRow[] }>()
const emit = defineEmits<{ (event: 'changed'): void }>()

const selectedIds = ref<number[]>([])
const selectAll = ref(false)
const busy = ref(false)
const errorMessage = ref('')
const resultLines = ref<string[]>([])
const closures = ref<IncidentClosure[]>([])

function closuresOf(incidentId: number | string) {
  return closures.value.filter((item) => item.incident_id === Number(incidentId))
}

function toggleAll() {
  selectedIds.value = selectAll.value ? props.rows.map((row) => Number(row.id)) : []
}

async function loadClosures() {
  try {
    closures.value = await fetchClosures()
  } catch {
    closures.value = []
  }
}

async function runBatchClose() {
  busy.value = true
  errorMessage.value = ''
  resultLines.value = []
  try {
    const result = await batchCloseIncidents(selectedIds.value)
    const lines = [result.reason]
    for (const item of result.opened) {
      lines.push(`封闭 ${item.booth_no}（事件 #${item.incident_id} · ${item.incident_type}）→ 复查许可 ${item.permit_id}`)
    }
    for (const item of result.already_closed) {
      lines.push(`${item.booth_no} 已封闭，未重复封闭（事件 #${item.incident_id}）`)
    }
    for (const item of result.already_lifted) {
      lines.push(`${item.booth_no} 限制已解除，未重新封闭（事件 #${item.incident_id}）`)
    }
    resultLines.value = lines
    await loadClosures()
    emit('changed')
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '批量封闭失败'
  } finally {
    busy.value = false
  }
}

onMounted(loadClosures)
</script>

<style scoped>
.module-panel { background: #fff; border: 1px solid var(--border); border-radius: 8px; padding: 14px; margin-bottom: 16px; }
.panel-head { display: flex; justify-content: space-between; align-items: flex-start; gap: 12px; }
.panel-head h3 { margin: 0 0 4px; }
.hint { color: var(--muted); font-size: 12px; margin: 0; }
.tick { width: 36px; text-align: center; }
.closure-tag { display: inline-block; font-size: 11px; border-radius: 4px; padding: 1px 6px; margin: 1px 3px 1px 0; }
.tag-open { background: #fff1f0; color: #cf1322; }
.tag-lifted { background: #f6ffed; color: #389e0d; }
.result-list { margin: 8px 0; padding-left: 18px; font-size: 13px; }
</style>
