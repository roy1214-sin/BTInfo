<template>
  <div>
    <h2 class="page-title">磁力链转种子</h2>
    <p class="page-sub">提交磁力链由后台转换为 .torrent；转换中每 3 秒自动轮询</p>

    <div v-if="msg" class="notice" :class="msgType">{{ msg }}</div>

    <div class="card">
      <h3>提交磁力链</h3>
      <div class="field">
        <label>磁力链或 infohash（magnet:? 开头，或 40 位 infohash / 32 位 base32）</label>
        <input v-model="form.magnet_uri" placeholder="magnet:?xt=urn:btih:... 或 40 位 infohash" style="min-width:420px;" />
      </div>
      <div class="field">
        <label>标签（可选）</label>
        <input v-model="form.label" placeholder="给任务起个名字" />
      </div>
      <div class="field">
        <label>自定义 Tracker（可选，用于获取元数据）</label>
        <textarea v-model="form.trackersText" rows="3" placeholder="每行一个 tracker URL，如 udp://tracker.example.com:6969/announce" style="width:100%;box-sizing:border-box;"></textarea>
        <p class="muted" style="font-size:12px;margin-top:4px;">自定义 tracker 仅用于辅助获取元数据，不影响最终种子按站点规则生成的 Tracker。</p>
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
              <button v-if="t.status === 'failed'" class="small" @click="retry(t)">重试</button>
              <button class="small ghost" @click="editLabel(t)">改标签</button>
              <button class="small ghost" @click="copyMagnet(t)">复制 magnet</button>
              <button class="small ghost" @click="openDetail(t)">详情</button>
              <div v-if="t.error_message" class="muted" style="font-size:12px;margin-top:4px;">{{ t.error_message }}</div>
            </td>
          </tr>
        </tbody>
      </table>
      <p v-else-if="tasks.length" class="muted">无匹配任务</p>
      <p v-else class="muted">暂无任务</p>
    </div>

    <div v-if="detailOpen && detail" class="modal-mask" @click.self="detailOpen = false">
      <div class="modal" style="width:min(560px,94vw);">
        <h3>任务详情 #{{ detail.id }}</h3>
        <table>
          <tbody>
            <tr><th style="width:120px;">状态</th><td><span class="tag" :class="statusClass(detail.status)">{{ detail.status_label }}</span></td></tr>
            <tr><th>超时（秒）</th><td>{{ detail.timeout_seconds ?? '-' }}</td></tr>
            <tr><th>错误信息</th><td style="word-break:break-all;">{{ detail.error_message || '-' }}</td></tr>
            <tr><th>Info Hash</th><td><code style="font-size:12px;word-break:break-all;">{{ detail.info_hash || '-' }}</code></td></tr>
            <tr><th>创建时间</th><td class="muted">{{ fmtTime(detail.created_at) }}</td></tr>
            <tr><th>完成时间</th><td class="muted">{{ fmtTime(detail.completed_at) }}</td></tr>
            <tr><th>磁力链</th><td style="word-break:break-all;font-size:12px;">{{ detail.magnet_uri || '-' }}</td></tr>
          </tbody>
        </table>
        <div class="row" style="justify-content:flex-end;margin-top:16px;">
          <button class="ghost" @click="detailOpen = false">关闭</button>
        </div>
      </div>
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
const form = reactive({ magnet_uri: '', label: '', trackersText: '' })
const submitting = ref(false)
const polling = ref(false)
const msg = ref('')
const msgType = ref('ok')
let timer = null

const detail = ref(null)
const detailOpen = ref(false)
function openDetail(t) { detail.value = t; detailOpen.value = true }

async function retry(t) {
  const uri = (t.magnet_uri || '').trim()
  if (!validMagnetInput(uri)) { notify('该任务缺少可用磁力链，无法重试', 'err'); return }
  try {
    await api.post('/magnet/tasks', { magnet_uri: uri, label: t.label || '' })
    notify('已重新提交任务')
    await load()
  } catch (e) { notify(e.message, 'err') }
}

async function copyMagnet(t) {
  const uri = t.magnet_uri || ''
  if (!uri) { notify('无磁力链可复制', 'err'); return }
  try { await navigator.clipboard.writeText(uri); notify('已复制 magnet') }
  catch (e) { notify('复制失败：' + e.message, 'err') }
}

function notify(t, type = 'ok') { msg.value = t; msgType.value = type }
function parseTrackers(text) {
  return (text || '').split('\n').map((x) => x.trim()).filter(Boolean)
}
function statusClass(s) { return s === 'completed' ? 'ok' : (s === 'failed' ? 'off' : 'warn') }
function fmtTime(s) { return s ? s.replace('T', ' ').slice(0, 19) : '-' }
function validMagnetInput(v) {
  const s = (v || '').trim()
  if (s.startsWith('magnet:?')) return true
  if (/^[0-9a-fA-F]{40}$/.test(s)) return true
  if (/^[A-Za-z2-7]{32}$/.test(s)) return true
  return false
}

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
  if (!validMagnetInput(uri)) { notify('请输入磁力链（magnet:? 开头）或 40 位 infohash / 32 位 base32', 'err'); return }
  submitting.value = true
  try {
    await api.post('/magnet/tasks', { magnet_uri: uri, label: form.label.trim(), trackers: parseTrackers(form.trackersText) })
    notify('任务已提交')
    form.magnet_uri = ''
    form.label = ''
    form.trackersText = ''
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
