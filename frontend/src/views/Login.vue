<template>
  <div class="login-wrap">
    <div class="login-card">
      <h1>BTInfo</h1>
      <p class="sub">BitTorrent 信息管理与磁力链转种子平台</p>
      <div class="field">
        <label>用户名 / 邮箱</label>
        <input v-model="username" placeholder="请输入用户名或邮箱" @keyup.enter="submit" />
      </div>
      <div class="field">
        <label>密码</label>
        <input v-model="password" type="password" placeholder="请输入密码" @keyup.enter="submit" />
      </div>
      <div v-if="error" class="notice err">{{ error }}</div>
      <button :disabled="loading" @click="submit">{{ loading ? '登录中…' : '登录' }}</button>
      <router-link to="/register" class="reg-link">还没有账号？去注册</router-link>
      <p class="muted" style="margin-top:10px;font-size:12px;">离线时核心功能不可用，请保持联网。</p>
    </div>
  </div>
</template>

<script setup>
import { ref } from 'vue'
import { useRouter, useRoute } from 'vue-router'
import { auth } from '../store'

const username = ref('')
const password = ref('')
const error = ref('')
const loading = ref(false)
const router = useRouter()
const route = useRoute()

async function submit() {
  error.value = ''
  if (!username.value || !password.value) {
    error.value = '请输入用户名与密码'
    return
  }
  loading.value = true
  try {
    await auth.login(username.value.trim(), password.value)
    const redirect = route.query.redirect
    router.push(typeof redirect === 'string' && redirect ? redirect : '/dashboard')
  } catch (e) {
    error.value = e.message || '登录失败'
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
