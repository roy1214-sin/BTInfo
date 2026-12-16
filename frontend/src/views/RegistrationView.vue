<template>
  <div>
    <h2 class="page-title">注册管理</h2>
    <p class="page-sub">注册模式、待审批、邀请链接、验证码 / 邮箱验证开关</p>

    <div v-if="msg" class="notice" :class="msgType">{{ msg }}</div>

    <div class="card">
      <h3>注册设置</h3>
      <div class="row">
        <div class="field"><label>注册模式</label>
          <select v-model="reg.mode">
            <option value="open">开放注册</option>
            <option value="approval">需审批</option>
            <option value="closed">关闭注册</option>
            <option value="invite">仅邀请</option>
          </select>
        </div>
        <div class="field"><label>待审批上限</label><input v-model="reg.pending_approval_limit" placeholder="留空=不限" /></div>
        <div class="field"><label>每人可生成邀请数</label><input v-model="reg.invite_max_per_user" /></div>
        <div class="field"><label>每组可生成邀请数</label><input v-model="reg.invite_max_per_group" /></div>
        <div class="field"><label>评论查看失败扣次策略</label>
          <select v-model="reg.comment_view_default_policy">
            <option value="on_success">仅成功扣次</option>
            <option value="always">失败也扣次</option>
          </select>
        </div>
      </div>
      <div class="row">
        <div class="field" style="flex:1;"><label>允许生成邀请的用户ID（逗号分隔）</label><input v-model="reg.invite_allowed_user_ids" placeholder="如 2,3" /></div>
        <div class="field" style="flex:1;"><label>允许生成邀请的用户组ID（逗号分隔）</label><input v-model="reg.invite_allowed_group_ids" placeholder="如 1" /></div>
      </div>
      <button :disabled="savingReg" @click="saveReg">保存注册设置</button>
    </div>

    <div class="card">
      <h3>安全开关</h3>
      <div class="row">
        <label class="tag"><input type="checkbox" v-model="security.captcha_enabled" style="width:auto;margin-right:6px;" />启用注册验证码</label>
        <label class="tag"><input type="checkbox" v-model="security.email_verification_enabled" style="width:auto;margin-right:6px;" />启用邮箱验证</label>
        <button class="ghost" @click="saveSecurity">保存开关</button>
      </div>
    </div>

    <div class="card">
      <h3>待审批用户（{{ pending.length }}）</h3>
      <table v-if="pending.length">
        <thead><tr><th>ID</th><th>用户名</th><th>邮箱</th><th>操作</th></tr></thead>
        <tbody>
          <tr v-for="u in pending" :key="u.id">
            <td>{{ u.id }}</td><td>{{ u.username }}</td><td>{{ u.email }}</td>
            <td>
              <button class="small" @click="approve(u.id)">批准</button>
              <button class="small danger" @click="reject(u.id)">拒绝</button>
            </td>
          </tr>
        </tbody>
      </table>
      <p v-else class="muted">暂无待审批用户</p>
    </div>

    <div class="card">
      <h3>邀请链接</h3>
      <div class="row" style="margin-bottom:10px;">
        <div class="field"><label>使用次数上限</label><input v-model="invite.max_uses" /></div>
        <div class="field"><label>有效期(小时)</label><input v-model="invite.expires_in_hours" placeholder="留空=长期" /></div>
        <button @click="createInvite">生成邀请链接</button>
      </div>
      <table v-if="invitations.length">
        <thead><tr><th>ID</th><th>邀请码</th><th>已用/上限</th><th>状态</th><th>过期时间</th><th>操作</th></tr></thead>
        <tbody>
          <tr v-for="i in invitations" :key="i.id">
            <td>{{ i.id }}</td>
            <td><code>{{ i.code }}</code></td>
            <td>{{ i.used_count }}/{{ i.max_uses }}</td>
            <td><span class="tag" :class="i.enabled ? 'ok' : 'off'">{{ i.enabled ? '启用' : '停用' }}</span></td>
            <td>{{ i.expires_at || '长期' }}</td>
            <td>
              <button class="small ghost" @click="toggleInvite(i)">{{ i.enabled ? '停用' : '启用' }}</button>
              <button class="small danger" @click="deleteInvite(i.id)">删除</button>
            </td>
          </tr>
        </tbody>
      </table>
      <p v-else class="muted">暂无邀请链接</p>
    </div>
  </div>
</template>

<script setup>
import { onMounted, reactive, ref } from 'vue'
import { api } from '../api'

const reg = reactive({
  mode: 'closed', pending_approval_limit: '', invite_max_per_user: '', invite_max_per_group: '',
  invite_allowed_user_ids: '', invite_allowed_group_ids: '', comment_view_default_policy: 'on_success'
})
const security = reactive({ captcha_enabled: false, email_verification_enabled: false })
const pending = ref([])
const invitations = ref([])
const invite = reactive({ max_uses: 1, expires_in_hours: '' })
const savingReg = ref(false)
const msg = ref('')
const msgType = ref('info')

function notify(t, type = 'ok') { msg.value = t; msgType.value = type }

function joinIds(v) { return Array.isArray(v) ? v.join(',') : (v || '') }
function splitIds(s) {
  return String(s || '').split(',').map((x) => x.trim()).filter(Boolean).map((x) => Number(x)).filter((n) => !Number.isNaN(n))
}
function intOrNull(v) { return v === '' || v === null || v === undefined ? null : Number(v) }

async function load() {
  try {
    const r = await api.get('/admin/settings/registration')
    const s = r.settings
    reg.mode = s.mode
    reg.pending_approval_limit = s.pending_approval_limit ?? ''
    reg.invite_max_per_user = s.invite_max_per_user ?? ''
    reg.invite_max_per_group = s.invite_max_per_group ?? ''
    reg.invite_allowed_user_ids = joinIds(s.invite_allowed_user_ids)
    reg.invite_allowed_group_ids = joinIds(s.invite_allowed_group_ids)
    reg.comment_view_default_policy = s.comment_view_default_policy || 'on_success'
    const sys = await api.get('/admin/system-settings')
    security.captcha_enabled = !!sys.settings.captcha_enabled
    security.email_verification_enabled = !!sys.settings.email_verification_enabled
    pending.value = (await api.get('/admin/pending')).pending || []
    invitations.value = (await api.get('/admin/invitations')).invitations || []
  } catch (e) { notify(e.message, 'err') }
}

async function saveReg() {
  savingReg.value = true
  try {
    await api.put('/admin/settings/registration', {
      mode: reg.mode,
      pending_approval_limit: intOrNull(reg.pending_approval_limit),
      invite_max_per_user: intOrNull(reg.invite_max_per_user) ?? 0,
      invite_max_per_group: intOrNull(reg.invite_max_per_group) ?? 0,
      invite_allowed_user_ids: splitIds(reg.invite_allowed_user_ids),
      invite_allowed_group_ids: splitIds(reg.invite_allowed_group_ids),
      comment_view_default_policy: reg.comment_view_default_policy
    })
    notify('注册设置已保存')
  } catch (e) { notify(e.message, 'err') } finally { savingReg.value = false }
}

async function saveSecurity() {
  try {
    await api.put('/admin/system-settings', {
      captcha_enabled: security.captcha_enabled,
      email_verification_enabled: security.email_verification_enabled
    })
    notify('安全开关已保存')
  } catch (e) { notify(e.message, 'err') }
}

async function approve(id) { try { await api.post(`/admin/pending/${id}/approve`); notify('已批准'); await load() } catch (e) { notify(e.message, 'err') } }
async function reject(id) { try { await api.post(`/admin/pending/${id}/reject`); notify('已拒绝'); await load() } catch (e) { notify(e.message, 'err') } }

async function createInvite() {
  try {
    const body = { max_uses: Number(invite.max_uses) || 1 }
    if (invite.expires_in_hours !== '') body.expires_in_hours = Number(invite.expires_in_hours)
    const r = await api.post('/invitations', body)
    notify('邀请已生成：' + r.invitation.code)
    invitations.value = (await api.get('/admin/invitations')).invitations || []
  } catch (e) { notify(e.message, 'err') }
}
async function toggleInvite(i) { try { await api.put(`/admin/invitations/${i.id}`, { enabled: !i.enabled }); await load() } catch (e) { notify(e.message, 'err') } }
async function deleteInvite(id) { try { await api.del(`/admin/invitations/${id}`); notify('已删除'); await load() } catch (e) { notify(e.message, 'err') } }

onMounted(load)
</script>
