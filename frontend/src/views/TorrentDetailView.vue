<template>
  <div>
    <div class="row" style="justify-content:space-between;align-items:center;">
      <div>
        <h2 class="page-title">种子详情</h2>
        <p class="page-sub">{{ torrent ? torrent.display_name : '加载中…' }}</p>
      </div>
      <router-link to="/torrents"><button class="ghost">返回种子库</button></router-link>
    </div>

    <div v-if="msg" class="notice" :class="msgType">{{ msg }}</div>

    <div v-if="loading" class="card"><p class="muted">加载中…</p></div>
    <div v-else-if="!torrent" class="card"><p class="muted">未找到该种子或无权访问</p></div>
    <template v-else>
      <div class="card">
        <h3>概览</h3>
        <div class="row" style="align-items:center;margin-bottom:6px;">
          <span class="muted" style="font-size:12px;word-break:break-all;">Info Hash：{{ torrent.info_hash || '-' }}</span>
          <button class="small ghost" @click="copy(torrent.info_hash, 'infohash')">复制</button>
        </div>
        <p class="muted" style="font-size:12px;">大小：{{ fmtSize(torrent.size_bytes) }} · 更新时间：{{ fmtTime(torrent.updated_at) }}</p>
        <div class="row" style="margin-top:6px;">
          <button @click="download">下载 .torrent</button>
        </div>
      </div>

      <div class="card">
        <h3>文件（{{ files.length }}）</h3>
        <table v-if="files.length">
          <thead><tr><th>路径</th><th>大小</th><th>健康（完整 peer 数）</th></tr></thead>
          <tbody>
            <tr v-for="(f, i) in files" :key="i">
              <td style="word-break:break-all;">{{ f.path }}</td>
              <td>{{ fmtSize(f.size) }}</td>
              <td>{{ healthFor(f.path) }}</td>
            </tr>
          </tbody>
        </table>
        <p v-else class="muted">无文件信息</p>
      </div>

      <div class="card">
        <h3>Tracker（{{ trackers.length }}）</h3>
        <table v-if="trackers.length">
          <thead><tr><th>Tracker 地址</th><th>操作</th></tr></thead>
          <tbody>
            <tr v-for="(tr, i) in trackers" :key="i">
              <td style="word-break:break-all;">{{ tr }}</td>
              <td><button class="small ghost" @click="copy(tr, 'tracker')">复制</button></td>
            </tr>
          </tbody>
        </table>
        <p v-else class="muted">无 tracker</p>
      </div>

      <div class="card">
        <h3>健康度 / Peers</h3>
        <p class="muted" style="font-size:12px;">
          活跃 swarm：{{ health.active ? '是' : '否' }} · 连接 peer 数：{{ peers.count }}
          <span v-if="health.note"> · {{ health.note }}</span>
        </p>
        <table v-if="peers.peers.length">
          <thead><tr><th>IP</th><th>客户端</th><th>进度</th></tr></thead>
          <tbody>
            <tr v-for="(p, i) in peers.peers" :key="i">
              <td>{{ p.ip }}</td>
              <td>{{ p.client }}</td>
              <td>{{ p.progress }}%</td>
            </tr>
          </tbody>
        </table>
        <p v-else class="muted" style="font-size:12px;">当前无连接 peer</p>
      </div>
    </template>
  </div>
</template>

<script setup>
import { onMounted, ref } from 'vue'
import { useRoute } from 'vue-router'
import { api, getToken } from '../api'

const route = useRoute()
const id = route.params.id

const loading = ref(true)
const torrent = ref(null)
const files = ref([])
const trackers = ref([])
const health = ref({ active: false, files: [], note: '' })
const peers = ref({ active: false, peers: [], count: 0 })

const msg = ref('')
const msgType = ref('ok')
function notify(t, type = 'ok') { msg.value = t; msgType.value = type }

function fmtTime(s) { return s ? s.replace('T', ' ').slice(0, 19) : '-' }
function fmtSize(n) {
  n = Number(n) || 0
  if (n < 1024) return n + ' B'
  const units = ['KB', 'MB', 'GB', 'TB']
  let v = n, i = -1
  do { v /= 1024; i++ } while (v >= 1024 && i < units.length - 1)
  return v.toFixed(v < 10 ? 2 : 1) + ' ' + units[i]
}
function healthFor(path) {
  if (!health.value || !health.value.files) return '-'
  const hit = health.value.files.find((h) => h.path === path)
  return hit ? hit.complete_peers : 0
}

async function copy(v, label) {
  if (!v) return
  try {
    await navigator.clipboard.writeText(v)
    notify('已复制' + (label ? '：' + label : ''))
  } catch (e) { notify('复制失败：' + e.message, 'err') }
}

async function load() {
  loading.value = true
  try {
    const [info, h, p] = await Promise.all([
      api.get('/seeds/' + id),
      api.get('/seeds/' + id + '/health').catch(() => ({ active: false, files: [], note: '健康度获取失败' })),
      api.get('/seeds/' + id + '/peers').catch(() => ({ active: false, peers: [], count: 0 }))
    ])
    torrent.value = info.torrent
    files.value = info.files || []
    trackers.value = info.trackers || []
    health.value = h || { active: false, files: [], note: '' }
    peers.value = p || { active: false, peers: [], count: 0 }
  } catch (e) {
    torrent.value = null
    notify(e.message, 'err')
  } finally {
    loading.value = false
  }
}

async function download() {
  if (!torrent.value) return
  try {
    const res = await fetch('/seeds/' + id + '/download', { headers: { Authorization: 'Bearer ' + getToken() } })
    if (!res.ok) throw new Error('下载失败：HTTP ' + res.status)
    const blob = await res.blob()
    const a = document.createElement('a')
    a.href = URL.createObjectURL(blob)
    a.download = torrent.value.display_name || ('seed-' + id + '.torrent')
    document.body.appendChild(a)
    a.click()
    a.remove()
    setTimeout(() => URL.revokeObjectURL(a.href), 1000)
  } catch (e) { notify(e.message, 'err') }
}

onMounted(load)
</script>
