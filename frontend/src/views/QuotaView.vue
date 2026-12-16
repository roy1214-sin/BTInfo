<template>
  <div>
    <h2 class="page-title">配额配置</h2>
    <p class="page-sub">默认配额、按用户组配额、评论查看失败扣次策略的每用户/用户组配置</p>

    <div v-if="msg" class="notice" :class="msgType">{{ msg }}</div>

    <div class="card">
      <h3>用户组配额（含默认：内置普通用户组）</h3>
      <table>
        <thead><tr><th>组</th><th>存储空间(MiB)</th><th>磁力链(条)</th><th>评论(次)</th><th>下载(次)</th><th>下载流量(MiB)</th><th>评论扣次策略</th><th></th></tr></thead>
        <tbody>
          <tr v-for="g in groups" :key="g.id">
            <td>{{ g.name }} <span v-if="g.group_type==='normal' && g.is_builtin" class="tag ok">默认</span></td>
            <td><input v-model="g.storage_mib" style="width:110px" placeholder="MiB" /></td>
            <td><input v-model="g.magnet_limit" style="width:80px" placeholder="条" /></td>
            <td><input v-model="g.comment_view_limit" style="width:80px" placeholder="次" /></td>
            <td><input v-model="g.download_limit" style="width:80px" placeholder="次" /></td>
            <td><input v-model="g.download_traffic_mib" style="width:110px" placeholder="MiB" /></td>
            <td>
              <select v-model="g.comment_view_policy">
                <option :value="null">（默认）</option>
                <option value="on_success">仅成功扣次</option>
                <option value="always">失败也扣次</option>
              </select>
            </td>
            <td><button class="small" @click="saveGroup(g)">保存</button></td>
          </tr>
        </tbody>
      </table>
      <p class="muted" style="font-size:12px;margin:8px 0 0;">
        存储空间与下载流量按 <b>MiB</b> 填写，保存时换算为字节（1 MiB = 1048576 字节）；磁力链 / 评论 / 下载为计数（条 / 次）。
      </p>
    </div>

    <div class="card">
      <h3>用户级评论扣次策略（用户级 &gt; 用户组级 &gt; 全局默认）</h3>
      <table>
        <thead><tr><th>用户</th><th>用户组</th><th>评论扣次策略</th><th></th></tr></thead>
        <tbody>
          <tr v-for="u in users" :key="u.id">
            <td>{{ u.username }}</td>
            <td>{{ groupName(u.group_id) }}</td>
            <td>
              <select v-model="u.comment_view_policy">
                <option :value="null">（继承）</option>
                <option value="on_success">仅成功扣次</option>
                <option value="always">失败也扣次</option>
              </select>
            </td>
            <td><button class="small" @click="saveUserPolicy(u)">保存</button></td>
          </tr>
        </tbody>
      </table>
    </div>
  </div>
</template>

<script setup>
import { onMounted, ref } from 'vue'
import { api } from '../api'
import { bytesToMiB, mibToBytes } from '../utils/quota'

const groups = ref([])
const users = ref([])
const msg = ref('')
const msgType = ref('ok')
function notify(t, type = 'ok') { msg.value = t; msgType.value = type }
function groupName(id) { const g = groups.value.find((x) => x.id === id); return g ? g.name : (id ?? '-') }
function numOrNull(v) { return v === '' || v === null || v === undefined ? null : Number(v) }

async function load() {
  try {
    const gs = (await api.get('/admin/groups')).groups || []
    groups.value = gs.map((g) => ({
      ...g,
      storage_mib: bytesToMiB(g.storage_limit),
      download_traffic_mib: bytesToMiB(g.download_traffic_limit)
    }))
    users.value = (await api.get('/admin/users')).users || []
  } catch (e) { notify(e.message, 'err') }
}
async function saveGroup(g) {
  try {
    const body = {
      storage_limit: mibToBytes(g.storage_mib),
      magnet_limit: numOrNull(g.magnet_limit),
      comment_view_limit: numOrNull(g.comment_view_limit),
      download_limit: numOrNull(g.download_limit),
      download_traffic_limit: mibToBytes(g.download_traffic_mib)
    }
    if (g.comment_view_policy !== null && g.comment_view_policy !== undefined) body.comment_view_policy = g.comment_view_policy
    await api.put(`/admin/groups/${g.id}`, body)
    notify(`「${g.name}」配额已保存`)
    await load()
  } catch (e) { notify(e.message, 'err') }
}
async function saveUserPolicy(u) {
  try {
    const body = {}
    if (u.comment_view_policy === null || u.comment_view_policy === '') body.comment_view_policy = null
    else body.comment_view_policy = u.comment_view_policy
    await api.put(`/admin/users/${u.id}/quota`, body)
    notify(`用户「${u.username}」策略已保存`)
  } catch (e) { notify(e.message, 'err') }
}
onMounted(load)
</script>
