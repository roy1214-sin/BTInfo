<template>
  <div>
    <h2 class="page-title">磁力链库</h2>
    <p class="page-sub">统一查看你的磁力链条目（磁力转种子任务与导出的纯磁力链），可复制、下载与删除</p>

    <div v-if="msg" class="notice" :class="msgType">{{ msg }}</div>

    <div class="card">
      <h3>磁力配额</h3>
      <div class="row" style="justify-content:space-between;align-items:center;">
        <span class="muted" style="font-size:12px;">已用 / 上限</span>
        <span class="muted" style="font-size:12px;">{{ quotaText }}</span>
      </div>
      <div style="height:10px;background:var(--panel-2);border-radius:999px;overflow:hidden;margin-top:8px;">
        <div :style="{ width: quotaPct + '%', height: '100%', background: quotaPct >= 90 ? 'var(--danger)' : 'var(--primary)' }"></div>
      </div>
    </div>

    <div class="card">
      <div class="row" style="justify-content:space-between;align-items:center;">
        <h3 style="margin:0;">条目列表（{{ items.length }}）</h3>
        <button class="ghost small" @click="load">刷新</button>
      </div>
      <table v-if="items.length">
        <thead>
          <tr><th>名称 / 标签</th><th>磁力链</th><th>状态</th><th>时间</th><th>操作</th></tr>
        </thead>
        <tbody>
          <tr v-for="it in items" :key="it.kind + '-' + it.id">
            <td style="max-width:240px;word-break:break-all;">{{ it.label || '-' }}</td>
            <td style="max-width:300px;word-break:break-all;"><code style="font-size:12px;">{{ it.magnet_uri || '-' }}</code></td>
            <td><span class="tag" :class="statusClass(it.status)">{{ it.status_label }}</span></td>
            <td class="muted">{{ fmtTime(it.created_at) }}</td>
            <td style="white-space:nowrap;">
              <button class="small ghost" @click="copyMagnet(it)">复制</button>
              <button v-if="it.kind === 'task' && it.status === 'completed' && it.download_url" class="small" @click="download(it)">下载</button>
              <button class="small danger" @click="remove(it)">删除</button>
            </td>
          </tr>
        </tbody>
      </table>
      <p v-else class="muted">磁力链库暂无条目。可在「种子编辑」导出磁力链，或在「磁力链转种子」提交任务。</p>
    </div>
  </div>
</template>

<script setup>
import { computed, onMounted, ref } from 'vue'
import { api, getToken } from '../api'

const items = ref([])
const magUsed = ref(0)
const magLimit = ref(0)
const msg = ref('')
const msgType = ref('ok')
function notify(t, type = 'ok') { msg.value = t; msgType.value = type }

const quotaText = computed(() => {
  if (Number(magLimit.value) <= 0) return magUsed.value + ' 条 / 无限制'
  return magUsed.value + ' / ' + magLimit.value + ' 条'
})
const quotaPct = computed(() => {
  const limit = Number(magLimit.value) || 0
  if (limit <= 0) return 0
  return Math.min(100, Math.round((Number(magUsed.value) || 0) / limit * 1000) / 10)
})

function statusClass(s) {
  if (s === 'completed') return 'ok'
  if (s === 'failed') return 'off'
  if (s === 'exported') return ''
  return 'warn'
}
function fmtTime(s) { return s ? s.replace('T', ' ').slice(0, 19) : '-' }

async function load() {
  try {
    const d = await api.get('/magnet/library')
    items.value = d.items || []
    magUsed.value = d.mag_used || 0
    magLimit.value = d.mag_limit || 0
  } catch (e) { notify(e.message, 'err') }
}

async function copyMagnet(it) {
  const uri = it.magnet_uri || ''
  if (!uri) { notify('无磁力链可复制', 'err'); return }
  try { await navigator.clipboard.writeText(uri); notify('已复制磁力链') }
  catch (e) { notify('复制失败：' + e.message, 'err') }
}

async function download(it) {
  try {
    const res = await fetch(it.download_url, { headers: { Authorization: 'Bearer ' + getToken() } })
    if (!res.ok) throw new Error('下载失败：HTTP ' + res.status)
    const blob = await res.blob()
    const name = it.label || ('task-' + it.id + '.torrent')
    const a = document.createElement('a')
    a.href = URL.createObjectURL(blob)
    a.download = name.endsWith('.torrent') ? name : name + '.torrent'
    document.body.appendChild(a)
    a.click()
    a.remove()
    setTimeout(() => URL.revokeObjectURL(a.href), 1000)
  } catch (e) { notify(e.message, 'err') }
}

async function remove(it) {
  if (!confirm('确定删除该条目？将同时释放对应的磁力配额。')) return
  try {
    await api.del('/magnet/library/' + it.kind + '/' + it.id)
    notify('已删除')
    await load()
  } catch (e) { notify(e.message, 'err') }
}

onMounted(load)
</script>
