<template>
  <div>
    <h2 class="page-title">我的记录</h2>
    <p class="page-sub">查看并管理你的操作记录（删除记录始终允许，不消耗配额）</p>

    <div v-if="msg" class="notice" :class="msgType">{{ msg }}</div>

    <div class="card">
      <h3>统计</h3>
      <div class="grid2" style="grid-template-columns:repeat(4,1fr);">
        <div>
          <div class="muted" style="font-size:12px;">种子</div>
          <div style="font-size:22px;font-weight:700;">{{ typeCounts.torrent }}</div>
        </div>
        <div>
          <div class="muted" style="font-size:12px;">磁力链</div>
          <div style="font-size:22px;font-weight:700;">{{ typeCounts.magnet }}</div>
        </div>
        <div>
          <div class="muted" style="font-size:12px;">评论查看</div>
          <div style="font-size:22px;font-weight:700;">{{ typeCounts.comment_view }}</div>
        </div>
        <div>
          <div class="muted" style="font-size:12px;">下载</div>
          <div style="font-size:22px;font-weight:700;">{{ typeCounts.download }}</div>
        </div>
      </div>
    </div>

    <div class="card">
      <div class="row" style="justify-content:space-between;align-items:center;">
        <h3 style="margin:0;">记录列表（{{ filteredRecords.length }}）</h3>
        <div class="row" style="align-items:center;">
          <select v-model="typeFilter" style="width:auto;">
            <option value="all">全部</option>
            <option value="torrent">种子</option>
            <option value="magnet">磁力链</option>
            <option value="comment_view">评论查看</option>
            <option value="download">下载</option>
            <option value="seed_edit">编辑种子</option>
          </select>
          <button class="ghost small" @click="load">刷新</button>
        </div>
      </div>
      <table v-if="filteredRecords.length">
        <thead>
          <tr><th>ID</th><th>类型</th><th>标题</th><th>大小</th><th>创建时间</th><th>操作</th></tr>
        </thead>
        <tbody>
          <tr v-for="r in filteredRecords" :key="r.id">
            <td>{{ r.id }}</td>
            <td><span class="tag">{{ typeLabel(r.record_type) }}</span></td>
            <td style="max-width:460px;word-break:break-all;">{{ r.title }}</td>
            <td>{{ fmtSize(r.size_bytes) }}</td>
            <td class="muted">{{ fmtTime(r.created_at) }}</td>
            <td><button class="small danger" @click="remove(r.id)">删除</button></td>
          </tr>
        </tbody>
      </table>
      <p v-else-if="records.length" class="muted">无匹配记录</p>
      <p v-else class="muted">暂无记录</p>
    </div>
  </div>
</template>

<script setup>
import { computed, onMounted, ref } from 'vue'
import { api } from '../api'

const records = ref([])
const typeFilter = ref('all')
const typeCounts = computed(() => {
  const c = { torrent: 0, magnet: 0, comment_view: 0, download: 0 }
  for (const r of records.value) {
    if (c[r.record_type] === undefined) c[r.record_type] = 0
    c[r.record_type]++
  }
  return c
})
const filteredRecords = computed(() => {
  if (typeFilter.value === 'all') return records.value
  return records.value.filter((r) => r.record_type === typeFilter.value)
})
const msg = ref('')
const msgType = ref('ok')
function notify(t, type = 'ok') { msg.value = t; msgType.value = type }

const TYPE_LABELS = { torrent: '种子', magnet: '磁力链', comment_view: '评论查看', download: '下载', seed_edit: '编辑种子' }
function typeLabel(t) { return TYPE_LABELS[t] || t }
function fmtTime(s) { return s ? s.replace('T', ' ').slice(0, 19) : '-' }
function fmtSize(n) {
  n = Number(n) || 0
  if (n < 1024) return n + ' B'
  const units = ['KB', 'MB', 'GB', 'TB']
  let v = n, i = -1
  do { v /= 1024; i++ } while (v >= 1024 && i < units.length - 1)
  return v.toFixed(v < 10 ? 2 : 1) + ' ' + units[i]
}

async function load() {
  try {
    const d = await api.get('/records')
    records.value = d.records || []
  } catch (e) { notify(e.message, 'err') }
}

async function remove(id) {
  if (!confirm('确定删除该记录？')) return
  try {
    await api.del('/records/' + id)
    notify('已删除')
    await load()
  } catch (e) { notify(e.message, 'err') }
}

onMounted(load)
</script>
