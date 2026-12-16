<template>
  <div>
    <h2 class="page-title">用户组管理</h2>
    <p class="page-sub">创建/删除组（内置组不可删）、编辑组配额、查看与调整成员</p>

    <div v-if="msg" class="notice" :class="msgType">{{ msg }}</div>

    <div class="card">
      <h3>新建用户组</h3>
      <div class="row">
        <div class="field"><label>组名</label><input v-model="newGroup.name" /></div>
        <div class="field"><label>存储空间(MiB)</label><input v-model="newGroup.storage_limit" placeholder="MiB" /></div>
        <div class="field"><label>磁力链条目(条)</label><input v-model="newGroup.magnet_limit" placeholder="条" /></div>
        <div class="field"><label>评论查看次数(次)</label><input v-model="newGroup.comment_view_limit" placeholder="次" /></div>
        <div class="field"><label>下载次数(次)</label><input v-model="newGroup.download_limit" placeholder="次" /></div>
        <div class="field"><label>下载流量(MiB)</label><input v-model="newGroup.download_traffic_limit" placeholder="MiB" /></div>
        <button @click="createGroup">创建</button>
      </div>
      <p class="muted" style="font-size:12px;margin:8px 0 0;">存储空间与下载流量按 MiB 填写，其余为计数（条 / 次）。</p>
    </div>

    <div class="card">
      <h3>用户组列表</h3>
      <table>
        <thead><tr><th>ID</th><th>名称</th><th>类型</th><th>存储空间</th><th>磁力链</th><th>评论</th><th>下载</th><th>下载流量</th><th>操作</th></tr></thead>
        <tbody>
          <tr v-for="g in groups" :key="g.id">
            <td>{{ g.id }}</td>
            <td>{{ g.name }} <span v-if="g.is_builtin" class="tag ok">内置</span></td>
            <td>{{ g.group_type }}</td>
            <td>{{ fmtQuota('storage_limit', g.storage_limit) }}</td>
            <td>{{ fmtQuota('magnet_limit', g.magnet_limit) }}</td>
            <td>{{ fmtQuota('comment_view_limit', g.comment_view_limit) }}</td>
            <td>{{ fmtQuota('download_limit', g.download_limit) }}</td>
            <td>{{ fmtQuota('download_traffic_limit', g.download_traffic_limit) }}</td>
            <td>
              <button class="small ghost" @click="openEdit(g)">编辑配额</button>
              <button class="small ghost" @click="viewMembers(g)">成员</button>
              <button class="small danger" :disabled="g.is_builtin" @click="deleteGroup(g)">删除</button>
            </td>
          </tr>
        </tbody>
      </table>
    </div>

    <div v-if="editing" class="modal-mask">
      <div class="modal">
        <h3>编辑配额：{{ editing.name }}</h3>
        <div class="grid2">
          <div class="field" v-for="q in QUOTA" :key="q.key"><label>{{ q.label }}</label><input v-model="editForm[q.key]" /></div>
          <div class="field"><label>评论查看扣次策略</label>
            <select v-model="editForm.comment_view_policy">
              <option value="">（不修改）</option>
              <option value="on_success">仅成功扣次</option>
              <option value="always">失败也扣次</option>
            </select>
          </div>
        </div>
        <div class="row" style="justify-content:flex-end;">
          <button class="ghost" @click="editing = null">取消</button>
          <button @click="saveGroup">保存</button>
        </div>
      </div>
    </div>

    <div v-if="membersOf" class="modal-mask">
      <div class="modal">
        <h3>成员：{{ membersOf.name }}</h3>
        <table v-if="members.length">
          <thead><tr><th>ID</th><th>用户名</th><th>邮箱</th><th>操作</th></tr></thead>
          <tbody>
            <tr v-for="u in members" :key="u.id">
              <td>{{ u.id }}</td><td>{{ u.username }}</td><td>{{ u.email }}</td>
              <td><button class="small ghost" @click="moveToNormal(u)">移出到普通组</button></td>
            </tr>
          </tbody>
        </table>
        <p v-else class="muted">该组暂无成员</p>
        <div class="row" style="justify-content:flex-end;"><button class="ghost" @click="membersOf = null">关闭</button></div>
      </div>
    </div>
  </div>
</template>

<script setup>
import { onMounted, reactive, ref } from 'vue'
import { api } from '../api'
import { bytesToMiB, mibToBytes, fmtQuota } from '../utils/quota'

const QUOTA = [
  { key: 'storage_limit', label: '存储空间(MiB)', kind: 'bytes' },
  { key: 'magnet_limit', label: '磁力链条目(条)', kind: 'count' },
  { key: 'comment_view_limit', label: '评论查看次数(次)', kind: 'count' },
  { key: 'download_limit', label: '下载次数(次)', kind: 'count' },
  { key: 'download_traffic_limit', label: '下载流量(MiB)', kind: 'bytes' }
]
const groups = ref([])
const newGroup = reactive({ name: '', storage_limit: '', magnet_limit: '', comment_view_limit: '', download_limit: '', download_traffic_limit: '' })
const editing = ref(null)
const editForm = reactive({})
const membersOf = ref(null)
const members = ref([])
const msg = ref('')
const msgType = ref('ok')
function notify(t, type = 'ok') { msg.value = t; msgType.value = type }

async function load() { try { groups.value = (await api.get('/admin/groups')).groups || [] } catch (e) { notify(e.message, 'err') } }

function quotasFrom(o) {
  const b = {}
  for (const q of QUOTA) {
    const raw = o[q.key]
    if (raw === '' || raw === null || raw === undefined) continue
    b[q.key] = q.kind === 'bytes' ? mibToBytes(raw) : Number(raw)
  }
  return b
}
async function createGroup() {
  try {
    await api.post('/admin/groups', { name: newGroup.name, ...quotasFrom(newGroup) })
    notify('用户组已创建')
    for (const k of ['name', 'storage_limit', 'magnet_limit', 'comment_view_limit', 'download_limit', 'download_traffic_limit']) newGroup[k] = ''
    await load()
  } catch (e) { notify(e.message, 'err') }
}
function openEdit(g) {
  editing.value = g
  for (const q of QUOTA) editForm[q.key] = q.kind === 'bytes' ? bytesToMiB(g[q.key]) : (g[q.key] ?? '')
  editForm.comment_view_policy = ''
}
async function saveGroup() {
  try {
    await api.put(`/admin/groups/${editing.value.id}`, { ...quotasFrom(editForm), ...(editForm.comment_view_policy ? { comment_view_policy: editForm.comment_view_policy } : {}) })
    notify('用户组已更新'); editing.value = null; await load()
  } catch (e) { notify(e.message, 'err') }
}
async function deleteGroup(g) {
  if (!confirm(`删除用户组「${g.name}」？组内用户将迁移到普通用户组`)) return
  try { await api.del(`/admin/groups/${g.id}`); notify('已删除'); await load() } catch (e) { notify(e.message, 'err') }
}
async function viewMembers(g) {
  try {
    membersOf.value = g
    const all = (await api.get('/admin/users')).users || []
    members.value = all.filter((u) => u.group_id === g.id)
  } catch (e) { notify(e.message, 'err') }
}
async function moveToNormal(u) {
  try {
    const normal = groups.value.find((g) => g.group_type === 'normal' && g.is_builtin)
    if (!normal) { notify('未找到普通用户组', 'err'); return }
    await api.put(`/admin/users/${u.id}/group`, { group_id: normal.id })
    notify('已移出'); await viewMembers(membersOf.value); await load()
  } catch (e) { notify(e.message, 'err') }
}
onMounted(load)
</script>
