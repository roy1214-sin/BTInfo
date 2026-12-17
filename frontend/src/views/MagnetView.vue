<template>
  <div>
    <h2 class="page-title">磁力链转种子</h2>
    <p class="page-sub">提交磁力链由后台转换为 .torrent；转换中每 3 秒自动轮询</p>

    <div v-if="msg" class="notice" :class="msgType">{{ msg }}</div>

    <div class="card">
      <h3>提交磁力链</h3>
      <div class="field">
        <label>磁力链（必填，须以 magnet:? 开头）</label>
        <input v-model="form.magnet_uri" placeholder="magnet:?xt=urn:btih:..." style="min-width:420px;" />
      </div>
      <div class="field">
        <label>标签（可选）</label>
        <input v-model="form.label" placeholder="给任务起个名字" />
      </div>
      <button :disabled="submitting" @click="submit">提交任务</button>
    </div>

    <div class="card">
      <div class="row" style="justify-content:space-between;align-items:center;">
        <h3 style="margin:0;">任务列表（{{ filteredTasks.length }}）</h3>
        <div class="row" style="align-items:center;">
          <span v-if="polling" class="muted">轮询中…</span>
          <select v-model="statusFilter" style="width:auto;">
            <option value="all">全部</option>
            <option value="converting">转换中</option>
            <option value="completed">已完成</option>
            <option value="failed">失败</option>
          </select>
          <button class="ghost small" @click="load">刷新</button>
        </div>
      </div>
      <table v-if="filteredTasks.length">
        <thead>
          <tr><th>ID</th><th>状态</th><th>标签</th><th>文件名</th><th>Info Hash</th><th>创建时间</th><th>操作</th></tr>
        </thead>
        <tbody>
          <tr v-for="t in filteredTasks" :key="t.id">
            <td>{{ t.id }}</td>
            <td><span class="tag" :class="statusClass(t.status)">{{ t.status_label }}</span></td>
            <td>{{ t.label }}</td>
            <td>{{ t.file_name || '-' }}</td>
            <td><code style="font-size:12px;">{{ t.info_hash || '-' }}</code></td>
            <td class="muted">{{ fmtTime(t.created_at) }}</td>
            <td>
              <button v-if="t.status === 'completed' && t.torrent_available" class="small" @click="download(t)">下载</button>
              <button class="small ghost" @click="editLabel(t)">改标签</button>
              <div v-if="t.error_message" class="muted" style="font-size:12px;margin-top:4px;">{{ t.error_message }}</div>
            </td>
          </tr>
        </tbody>
      </table>
      <p v-else-if="tasks.length" class="muted">无匹配任务</p>
      <p v-else class="muted">暂无任务</p>
    </div>
  </div>
</template>

<script setup>
import { computed, onMounted, onUnmounted, reactive, ref } from 'vue'
import { api, getToken } from '../api'

const tasks = ref([])
const statusFilter = ref('all')
const filteredTasks = computed(() => {
  const f = statusFilter.value
  if (f === 'all') return tasks.value
  if (f === 'converting') return tasks.value.filter((t) => t.status === 'pending' || t.status === 'fetching')
  return tasks.value.filter((t) => t.status === f)
})
const form = reactive({ magnet_uri: '', label: '' })
const submitting = ref(false)
const polling = ref(false)
const msg = ref('')
const msgType = ref('ok')
let timer = null

function notify(t, type = 'ok') { msg.value = t; msgType.value = type }
function statusClass(s) { return s === 'completed' ? 'ok' : (s === 'failed' ? 'off' : 'warn') }
function fmtTime(s) { return s ? s.replace('T', ' ').slice(0, 19) : '-' }

async function load() {
  try {
    const d = await api.get('/magnet/tasks')
    tasks.value = d.tasks || []
    schedule()
  } catch (e) { notify(e.message, 'err') }
}

function schedule() {
  const active = tasks.value.some((t) => t.status === 'pending' || t.status === 'fetching')
  if (active && !timer) {
    polling.value = true
    timer = setInterval(load, 3000)
  } else if (!active && timer) {
    clearInterval(timer)
    timer = null
    polling.value = false
  }
}

async function submit() {
  const uri = form.magnet_uri.trim()
  if (!uri.startsWith('magnet:?')) { notify('磁力链必须以 magnet:? 开头', 'err'); return }
  submitting.value = true
  try {
    await api.post('/magnet/tasks', { magnet_uri: uri, label: form.label.trim() })
    notify('任务已提交')
    form.magnet_uri = ''
    form.label = ''
    await load()
  } catch (e) { notify(e.message, 'err') } finally { submitting.value = false }
}

async function editLabel(t) {
  const v = prompt('新的标签：', t.label || '')
  if (v === null) return
  const label = v.trim()
  if (!label) { notify('标签不能为空', 'err'); return }
  try {
    await api.patch('/magnet/tasks/' + t.id, { label })
    notify('标签已更新')
    await load()
  } catch (e) { notify(e.message, 'err') }
}

async function download(t) {
  try {
    const res = await fetch(t.download_url, { headers: { Authorization: 'Bearer ' + getToken() } })
    if (!res.ok) throw new Error('下载失败：HTTP ' + res.status)
    const blob = await res.blob()
    const name = t.file_name || ('task-' + t.id + '.torrent')
    const a = document.createElement('a')
    a.href = URL.createObjectURL(blob)
    a.download = name.endsWith('.torrent') ? name : name + '.torrent'
    document.body.appendChild(a)
    a.click()
    a.remove()
    setTimeout(() => URL.revokeObjectURL(a.href), 1000)
  } catch (e) { notify(e.message, 'err') }
}

onMounted(load)
onUnmounted(() => { if (timer) clearInterval(timer) })
</script>
