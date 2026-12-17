<template>
  <div class="login-wrap">
    <div class="login-card">
      <h1>注册 BTInfo</h1>
      <p class="sub">创建账号</p>
      <div class="field">
        <label>用户名</label>
        <input v-model="username" placeholder="用户名" @keyup.enter="submit" />
      </div>
      <div class="field">
        <label>邮箱</label>
        <input v-model="email" placeholder="邮箱" @keyup.enter="submit" />
      </div>
      <div class="field">
        <label>密码</label>
        <input v-model="password" type="password" placeholder="至少 6 位" @keyup.enter="submit" />
      </div>
      <div class="field">
        <label>邀请码（邀请制站点需填，可选）</label>
        <input v-model="inviteCode" placeholder="可选" @keyup.enter="submit" />
      </div>
      <div v-if="error" class="notice err">{{ error }}</div>
      <div v-if="okMsg" class="notice ok">{{ okMsg }}</div>
      <button :disabled="loading" @click="submit">{{ loading ? '提交中…' : '注册' }}</button>
      <router-link to="/login" class="reg-link">已有账号？返回登录</router-link>
    </div>
  </div>
</template>

<script setup>
import { ref } from 'vue'
import { useRouter } from 'vue-router'
import { api } from '../api'

const username = ref('')
const email = ref('')
const password = ref('')
const inviteCode = ref('')
const error = ref('')
const okMsg = ref('')
const loading = ref(false)
const router = useRouter()

async function submit() {
  error.value = ''
  okMsg.value = ''
  if (!username.value || !email.value || !password.value) {
    error.value = '请填写用户名、邮箱与密码'
    return
  }
  loading.value = true
  try {
    const payload = {
      username: username.value.trim(),
      email: email.value.trim(),
      password: password.value
    }
    if (inviteCode.value.trim()) payload.invite_code = inviteCode.value.trim()
    const d = await api.post('/auth/register', payload)
    const status = d && d.user ? d.user.status : 'normal'
    if (status === 'pending') {
      okMsg.value = '注册成功，待管理员审批通过后即可登录。'
    } else {
      okMsg.value = '注册成功，正在跳转登录…'
      setTimeout(() => router.push('/login'), 1200)
    }
  } catch (e) {
    error.value = e.message || '注册失败'
  } finally {
    loading.value = false
  }
}
</script>

<style scoped>
.reg-link {
  display: block;
  margin-top: 14px;
  font-size: 13px;
  color: #2563eb;
  text-decoration: none;
}
.reg-link:hover { text-decoration: underline; }
</style>
