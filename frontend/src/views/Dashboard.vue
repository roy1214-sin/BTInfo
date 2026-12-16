<template>
  <div class="layout">
    <aside class="sidebar">
      <div class="brand">BTInfo</div>
      <router-link to="/dashboard">工作台</router-link>
      <router-link v-if="auth.isAdmin" to="/admin/registration">管理后台</router-link>
      <div class="spacer"></div>
      <a href="#" @click.prevent="logout">退出登录</a>
    </aside>
    <main class="main">
      <h2 class="page-title">工作台</h2>
      <p class="page-sub">欢迎，{{ auth.user ? auth.user.username : '' }}</p>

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
          <router-link v-if="auth.isAdmin" to="/admin/notices"><button class="ghost">公告管理</button></router-link>
          <router-link v-if="auth.isAdmin" to="/admin/members"><button class="ghost">用户管理</button></router-link>
          <router-link v-if="auth.isAdmin" to="/admin/audit"><button class="ghost">审计日志</button></router-link>
          <router-link to="/admin/self"><button class="ghost">我的账号</button></router-link>
        </div>
      </div>
    </main>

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
import { useRouter } from 'vue-router'
import { auth } from '../store'
import { api } from '../api'

const router = useRouter()
const popup = ref(null)
const popupOpen = ref(false)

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

async function logout() {
  await auth.logout()
  router.push('/login')
}

onMounted(async () => {
  try {
    if (!auth.user) await auth.loadMe()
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
