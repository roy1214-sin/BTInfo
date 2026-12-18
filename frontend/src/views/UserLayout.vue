<template>
  <div class="layout">
    <aside class="sidebar">
      <div class="brand">BTInfo</div>
      <router-link to="/dashboard">工作台</router-link>
      <router-link to="/magnet">磁力链转种子</router-link>
      <router-link to="/magnet-library">磁力链库</router-link>
      <router-link to="/torrents">种子库</router-link>
      <router-link to="/seed-edit">种子编辑</router-link>
      <router-link to="/myrecords">我的记录</router-link>
      <router-link to="/comments">评论查看</router-link>
      <router-link v-if="auth.isAdmin" to="/admin">管理后台</router-link>
      <div class="spacer"></div>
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
