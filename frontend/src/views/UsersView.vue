<template>
  <div>
    <h2 class="page-title">用户管理</h2>
    <p class="page-sub">用户列表、搜索筛选、编辑（邮箱 / 密码 / 状态 / 用户组 / 配额）</p>

    <div v-if="msg" class="notice" :class="msgType">{{ msg }}</div>

    <div class="card">
      <div class="row" style="margin-bottom:10px;">
        <div class="field"><label>搜索（用户名/邮箱）</label><input v-model="search" placeholder="输入关键字" /></div>
      </div>
      <table>
        <thead><tr><th>ID</th><th>用户名</th><th>邮箱</th><th>用户组</th><th>状态</th><th>管理员</th><th>操作</th></tr></thead>
        <tbody>
          <tr v-for="u in filtered" :key="u.id">
            <td>{{ u.id }}</td>
            <td>{{ u.username }}</td>
            <td>{{ u.email }}</td>
            <td>{{ groupName(u.group_id) }}</td>
            <td><span class="tag" :class="statusClass(u.status)">{{ statusLabel(u.status) }}</span></td>
            <td>{{ u.is_admin ? '是' : '否' }}</td>
            <td>
              <button class="small ghost" @click="openEdit(u)">编辑</button>
              <button class="small danger" @click="removeUser(u)">删除</button>
            </td>
          </tr>
        </tbody>
      </table>
    </div>

    <div v-if="editing" class="modal-mask">
      <div class="modal">
        <h3>编辑用户：{{ editing.username }}</h3>
        <div class="grid2">
          <div class="field"><label>邮箱</label><input v-model="form.email" /></div>
          <div class="field"><label>重置密码（留空不改）</label><input v-model="form.password" type="password" /></div>
          <div class="field"><label>状态</label>
            <select v-model="form.status">
              <option value="normal">正常</option><option value="pending">待审批</option><option value="disabled">禁用</option>
            </select>
          </div>
          <div class="field"><label>用户组</label>
            <select v-model="form.group_id">
              <option :value="null">（不修改）</option>
              <option v-for="g in groups" :key="g.id" :value="g.id">{{ g.name }}</option>
            </select>
          </div>
        </div>
        <h3 style="margin-top:10px;">配额（留空=不修改，0=禁用；存储/流量按 MiB）</h3>
        <div class="grid2">
          <div class="field" v-for="q in QUOTA" :key="q.key"><label>{{ q.label }}</label><input v-model="form[q.key]" /></div>
          <div class="field"><label>评论查看扣次策略</label>
            <select v-model="form.comment_view_policy">
              <option value="">（不修改）</option>
              <option value="on_success">仅成功扣次</option>
              <option value="always">失败也扣次</option>
            </select>
          </div>
        </div>
        <div class="row" style="justify-content:flex-end;">
          <button class="ghost" @click="editing = null">取消</button>
          <button @click="save">保存</button>
        </div>
      </div>
    </div>
  </div>
</template>

<script setup>
import { computed, onMounted, reactive, ref } from 'vue'
import { api } from '../api'
import { mibToBytes } from '../utils/quota'

const QUOTA = [
  { key: 'storage_limit', label: '存储空间(MiB)', kind: 'bytes' },
  { key: 'magnet_limit', label: '磁力链条目(条)', kind: 'count' },
  { key: 'comment_view_limit', label: '评论查看次数(次)', kind: 'count' },
  { key: 'download_limit', label: '下载次数(次)', kind: 'count' },
  { key: 'download_traffic_limit', label: '下载流量(MiB)', kind: 'bytes' }
]
const users = ref([])
const groups = ref([])
const search = ref('')
const editing = ref(null)
const form = reactive({})
const msg = ref('')
const msgType = ref('ok')

const filtered = computed(() => {
  const s = search.value.trim().toLowerCase()
  if (!s) return users.value
  return users.value.filter((u) => u.username.toLowerCase().includes(s) || (u.email || '').toLowerCase().includes(s))
})
function groupName(id) { const g = groups.value.find((x) => x.id === id); return g ? g.name : (id ?? '-') }
function statusLabel(s) { return { normal: '正常', pending: '待审批', disabled: '禁用' }[s] || s }
function statusClass(s) { return { normal: 'ok', pending: 'warn', disabled: 'off' }[s] || '' }
function notify(t, type = 'ok') { msg.value = t; msgType.value = type }

async function load() {
  try {
    users.value = (await api.get('/admin/users')).users || []
    groups.value = (await api.get('/admin/groups')).groups || []
  } catch (e) { notify(e.message, 'err') }
}
function openEdit(u) {
  editing.value = u
  Object.assign(form, {
    email: u.email, password: '', status: u.status, group_id: null,
    storage_limit: '', magnet_limit: '', comment_view_limit: '', download_limit: '', download_traffic_limit: '',
    comment_view_policy: ''
  })
}
async function removeUser(u) {
  if (!confirm('确定删除用户「' + u.username + '」？此操作不可恢复。')) return
  try {
    await api.del('/admin/users/' + u.id)
    notify('用户已删除')
    await load()
  } catch (e) { notify(e.message, 'err') }
}
async function save() {
  const body = { email: form.email, status: form.status }
  if (form.password) body.password = form.password
  if (form.group_id !== null && form.group_id !== '') body.group_id = form.group_id
  for (const q of QUOTA) {
    const raw = form[q.key]
    if (raw === '' || raw === null || raw === undefined) continue
    body[q.key] = q.kind === 'bytes' ? mibToBytes(raw) : Number(raw)
  }
  if (form.comment_view_policy) body.comment_view_policy = form.comment_view_policy
  try {
    await api.put(`/admin/users/${editing.value.id}`, body)
    notify('用户已更新')
    editing.value = null
    await load()
  } catch (e) { notify(e.message, 'err') }
}
onMounted(load)
</script>
