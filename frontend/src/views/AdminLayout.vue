<template>
  <div class="layout">
    <aside class="sidebar">
      <div class="brand">BTInfo 管理</div>
      <router-link to="/admin/registration">注册管理</router-link>
      <router-link to="/admin/members">用户管理</router-link>
      <router-link to="/admin/group-settings">用户组管理</router-link>
      <router-link to="/admin/quota">配额配置</router-link>
      <router-link to="/admin/notices">公告管理</router-link>
      <router-link to="/admin/system">系统配置</router-link>
      <router-link to="/admin/audit">审计日志</router-link>
      <router-link to="/admin/self">管理员自身</router-link>
      <div class="spacer"></div>
      <router-link to="/dashboard">← 返回工作台</router-link>
      <a href="#" @click.prevent="logout">退出登录</a>
    </aside>
    <main class="main">
      <router-view />
    </main>
  </div>
</template>

<script setup>
import { useRouter } from 'vue-router'
import { auth } from '../store'
const router = useRouter()
async function logout() {
  await auth.logout()
  router.push('/login')
}
</script>
