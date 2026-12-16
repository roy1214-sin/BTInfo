<template>
  <div>
    <h2 class="page-title">公告管理</h2>
    <p class="page-sub">横幅 / 弹窗各最多一条生效；同形态新公告替换旧公告</p>

    <div v-if="msg" class="notice" :class="msgType">{{ msg }}</div>

    <div class="card">
      <h3>发布公告</h3>
      <div class="row">
        <div class="field"><label>形态</label>
          <select v-model="form.kind"><option value="banner">横幅（登录页顶部）</option><option value="popup">弹窗（工作台）</option></select>
        </div>
        <div class="field" style="flex:1;"><label>标题</label><input v-model="form.title" /></div>
      </div>
      <div class="field"><label>内容</label><textarea v-model="form.content"></textarea></div>
      <button @click="publish">{{ editingId ? '保存修改' : '发布' }}</button>
      <button v-if="editingId" class="ghost" style="margin-left:8px;" @click="resetForm">取消编辑</button>
    </div>

    <div class="card">
      <h3>公告列表（{{ list.length }}）</h3>
      <table v-if="list.length">
        <thead><tr><th>ID</th><th>形态</th><th>标题</th><th>内容</th><th>生效</th><th>操作</th></tr></thead>
        <tbody>
          <tr v-for="a in list" :key="a.id">
            <td>{{ a.id }}</td>
            <td><span class="tag" :class="a.kind==='banner'?'ok':''">{{ a.kind === 'banner' ? '横幅' : '弹窗' }}</span></td>
            <td>{{ a.title }}</td>
            <td style="max-width:320px;white-space:pre-wrap;">{{ a.content }}</td>
            <td><span class="tag" :class="a.is_active ? 'ok' : 'off'">{{ a.is_active ? '生效中' : '已失效' }}</span></td>
            <td>
              <button class="small ghost" @click="edit(a)">编辑</button>
              <button class="small danger" @click="remove(a.id)">删除</button>
            </td>
          </tr>
        </tbody>
      </table>
      <p v-else class="muted">暂无公告</p>
    </div>
  </div>
</template>

<script setup>
import { onMounted, reactive, ref } from 'vue'
import { api } from '../api'

const list = ref([])
const form = reactive({ kind: 'banner', title: '', content: '' })
const editingId = ref(null)
const msg = ref('')
const msgType = ref('ok')
function notify(t, type = 'ok') { msg.value = t; msgType.value = type }

async function load() { try { list.value = (await api.get('/admin/announcements')).announcements || [] } catch (e) { notify(e.message, 'err') } }
function resetForm() { editingId.value = null; form.kind = 'banner'; form.title = ''; form.content = '' }
function edit(a) { editingId.value = a.id; form.kind = a.kind; form.title = a.title; form.content = a.content }
async function publish() {
  if (!form.title.trim()) { notify('标题不能为空', 'err'); return }
  try {
    if (editingId.value) {
      await api.put(`/admin/announcements/${editingId.value}`, { kind: form.kind, title: form.title, content: form.content })
      notify('公告已更新')
    } else {
      await api.post('/admin/announcements', { kind: form.kind, title: form.title, content: form.content })
      notify('公告已发布（同形态旧公告已被替换）')
    }
    resetForm(); await load()
  } catch (e) { notify(e.message, 'err') }
}
async function remove(id) {
  if (!confirm('确定删除该公告？')) return
  try { await api.del(`/admin/announcements/${id}`); notify('已删除'); await load() } catch (e) { notify(e.message, 'err') }
}
onMounted(load)
</script>
