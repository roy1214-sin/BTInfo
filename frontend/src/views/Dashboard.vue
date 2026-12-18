<template>
  <div>
    <h2 class="page-title">工作台</h2>
    <p class="page-sub">欢迎，{{ auth.user ? auth.user.username : '' }}</p>

    <div class="card">
      <h3>概览</h3>
      <div class="grid2" style="grid-template-columns:repeat(3,1fr);">
        <div>
          <div class="muted" style="font-size:12px;">我的种子数</div>
          <div style="font-size:24px;font-weight:700;">{{ overview.seeds }}</div>
        </div>
        <div>
          <div class="muted" style="font-size:12px;">磁力任务数</div>
          <div style="font-size:24px;font-weight:700;">{{ overview.magnet }}</div>
        </div>
        <div>
          <div class="muted" style="font-size:12px;">记录数</div>
          <div style="font-size:24px;font-weight:700;">{{ overview.records }}</div>
        </div>
      </div>
      <div style="margin-top:16px;">
        <div class="row" style="justify-content:space-between;align-items:center;">
          <span class="muted" style="font-size:12px;">配额使用（存储空间）</span>
          <span class="muted" style="font-size:12px;">{{ quotaBar.text }}</span>
        </div>
        <div style="height:10px;background:var(--panel-2);border-radius:999px;overflow:hidden;margin-top:6px;">
          <div :style="{ width: quotaBar.pct + '%', height: '100%', background: quotaBar.pct >= 90 ? 'var(--danger)' : 'var(--primary)' }"></div>
        </div>
      </div>
    </div>

    <div class="card">
      <h3>最近活动</h3>
      <table v-if="recent.length">
        <thead><tr><th>类型</th><th>标题</th><th>时间</th></tr></thead>
        <tbody>
          <tr v-for="r in recent" :key="r.id">
            <td><span class="tag">{{ typeLabel(r.record_type) }}</span></td>
            <td style="max-width:520px;word-break:break-all;">{{ r.title }}</td>
            <td class="muted">{{ fmtTime(r.created_at) }}</td>
          </tr>
        </tbody>
      </table>
      <p v-else class="muted">暂无活动</p>
    </div>

    <div class="card">
      <h3>我的配额</h3>
      <table v-if="auth.quota">
        <thead><tr><th>类别</th><th>上限</th><th>已用</th></tr></thead>
        <tbody>
          <tr v-for="row in quotaRows" :key="row.key"><td>{{ row.label }}</td><td>{{ row.limit }}</td><td>{{ row.used }}</td></tr>
        </tbody>
      </table>
      <p v-else class="muted">加载中…</p>
    </div>

    <div class="card">
      <h3>快捷入口</h3>
      <div class="row">
        <router-link to="/magnet"><button class="ghost">磁力链转种子</button></router-link>
        <router-link to="/magnet-library"><button class="ghost">磁力链库</button></router-link>
        <router-link to="/torrents"><button class="ghost">种子库</button></router-link>
        <router-link to="/seed-edit"><button class="ghost">种子编辑</button></router-link>
        <router-link to="/myrecords"><button class="ghost">我的记录</button></router-link>
        <router-link to="/comments"><button class="ghost">评论查看</button></router-link>
        <router-link to="/admin/self"><button class="ghost">我的账号</button></router-link>
        <router-link v-if="auth.isAdmin" to="/admin/notices"><button class="ghost">公告管理</button></router-link>
        <router-link v-if="auth.isAdmin" to="/admin/members"><button class="ghost">用户管理</button></router-link>
        <router-link v-if="auth.isAdmin" to="/admin/audit"><button class="ghost">审计日志</button></router-link>
      </div>
    </div>

    <div v-if="popup && popupOpen" class="modal-mask">
      <div class="modal">
        <h3>{{ popup.title }}</h3>
        <p style="white-space:pre-wrap;">{{ popup.content }}</p>
        <div class="row" style="justify-content:flex-end;">
          <button @click="popupOpen = false">我知道了</button>
        </div>
      </div>
    </div>
  </div>
</template>

<script setup>
import { computed, onMounted, ref } from 'vue'
import { auth } from '../store'
import { api } from '../api'

const popup = ref(null)
const popupOpen = ref(false)

const overview = ref({ seeds: '-', magnet: '-', records: '-' })
const recent = ref([])
const TYPE_LABELS = { torrent: '种子', magnet: '磁力链', comment_view: '评论查看', download: '下载', seed_edit: '编辑种子' }
function typeLabel(t) { return TYPE_LABELS[t] || t }
function fmtTime(s) { return s ? s.replace('T', ' ').slice(0, 19) : '-' }

const quotaBar = computed(() => {
  const q = auth.quota && auth.quota.storage_limit
  if (!q || q.limit === undefined || q.limit === null) return { pct: 0, text: '-' }
  const limit = Number(q.limit) || 0
  const used = Number(q.used) || 0
  if (limit <= 0) return { pct: 0, text: fmtBytes(used) + ' / 无限制' }
  const pct = Math.min(100, Math.round((used / limit) * 1000) / 10)
  return { pct, text: fmtBytes(used) + ' / ' + fmtBytes(limit) + '（' + pct + '%）' }
})

async function loadOverview() {
  try { const d = await api.get('/seeds'); overview.value.seeds = (d && d.count !== undefined) ? d.count : ((d && d.torrents) || []).length } catch (e) { /* keep '-' */ }
  try { const d = await api.get('/magnet/tasks'); overview.value.magnet = (d && d.count !== undefined) ? d.count : ((d && d.tasks) || []).length } catch (e) { /* keep '-' */ }
  try {
    const d = await api.get('/records')
    overview.value.records = (d && d.count !== undefined) ? d.count : ((d && d.records) || []).length
    recent.value = ((d && d.records) || []).slice(0, 5)
  } catch (e) { /* keep '-' */ }
}

// 存储空间/下载流量以「字节」存储，展示时换算为可读单位；其余为计数（按条/次）
function fmtBytes(n) {
  const v = Number(n) || 0
  if (v < 1024) return v + ' B'
  const units = ['KiB', 'MiB', 'GiB', 'TiB', 'PiB']
  let x = v
  let i = -1
  do { x /= 1024; i++ } while (x >= 1024 && i < units.length - 1)
  return (Math.round(x * 100) / 100) + ' ' + units[i]
}
const FIELD_META = {
  storage_limit:          { label: '存储空间',     fmt: fmtBytes },
  magnet_limit:           { label: '磁力链条目',   fmt: (v) => (Number(v) || 0) + ' 条' },
  comment_view_limit:     { label: '评论查看次数', fmt: (v) => (Number(v) || 0) + ' 次' },
  download_limit:         { label: '下载次数',     fmt: (v) => (Number(v) || 0) + ' 次' },
  download_traffic_limit: { label: '下载流量',     fmt: fmtBytes }
}
const quotaRows = computed(() => {
  const q = auth.quota || {}
  return Object.keys(FIELD_META).map((k) => {
    const meta = FIELD_META[k]
    const item = q[k]
    const hasLimit = item && item.limit !== undefined && item.limit !== null
    const hasUsed = item && item.used !== undefined && item.used !== null
    return {
      key: k,
      label: meta.label,
      limit: hasLimit ? meta.fmt(item.limit) : '-',
      used: hasUsed ? meta.fmt(item.used) : '-'
    }
  })
})

onMounted(async () => {
  loadOverview()
  try {
    if (!auth.user || !auth.quota) await auth.loadMe()
  } catch (e) { /* ignore */ }
  try {
    const d = await api.get('/api/announcements/current')
    if (d && d.popup) {
      popup.value = d.popup
      popupOpen.value = true
    }
  } catch (e) { /* ignore */ }
})
</script>
