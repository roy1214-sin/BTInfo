<template>
  <div>
    <h2 class="page-title">管理员自身</h2>
    <p class="page-sub">修改自己的邮箱 / 密码，查看配额</p>

    <div v-if="msg" class="notice" :class="msgType">{{ msg }}</div>

    <div class="card">
      <h3>账号信息</h3>
      <div class="row">
        <div class="field"><label>用户名</label><input :value="me.username" disabled /></div>
        <div class="field"><label>邮箱</label><input v-model="form.email" /></div>
        <div class="field"><label>新密码（留空不改）</label><input v-model="form.password" type="password" /></div>
        <button @click="save">保存</button>
      </div>
    </div>

    <div class="card">
      <h3>我的配额</h3>
      <table v-if="quota">
        <thead><tr><th>类别</th><th>上限</th><th>已用</th></tr></thead>
        <tbody>
          <tr v-for="row in quotaRows" :key="row.key"><td>{{ row.label }}</td><td>{{ row.limit }}</td><td>{{ row.used }}</td></tr>
        </tbody>
      </table>
    </div>
  </div>
</template>

<script setup>
import { computed, onMounted, reactive, ref } from 'vue'
import { api } from '../api'
import { auth } from '../store'

const me = reactive({ id: null, username: '' })
const form = reactive({ email: '', password: '' })
const quota = ref(null)
const msg = ref('')
const msgType = ref('ok')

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
  const q = quota.value || {}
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

async function load() {
  try {
    const d = await api.get('/auth/me')
    me.id = d.user.id; me.username = d.user.username; form.email = d.user.email
    quota.value = d.quota
  } catch (e) { msg.value = e.message; msgType.value = 'err' }
}
async function save() {
  const body = { email: form.email }
  if (form.password) body.password = form.password
  try {
    await api.put(`/admin/users/${me.id}`, body)
    msg.value = '账号信息已更新'; msgType.value = 'ok'; form.password = ''
    if (auth.user) auth.user.email = form.email
    await load()
  } catch (e) { msg.value = e.message; msgType.value = 'err' }
}
onMounted(load)
</script>
