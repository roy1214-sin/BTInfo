<template>
  <div class="app-root">
    <div v-if="banner && !dismissed" class="global-banner">
      <div class="gb-text">
        <strong>{{ banner.title }}</strong>
        <span v-if="banner.content"> — {{ banner.content }}</span>
      </div>
      <button class="gb-close" title="关闭" @click="dismissed = true">×</button>
    </div>
    <router-view />
    <ToastHost />
  </div>
</template>

<script setup>
import { ref, onMounted, watch } from 'vue'
import { useRoute } from 'vue-router'
import { api } from './api'
import ToastHost from './components/ToastHost.vue'

const banner = ref(null)
const dismissed = ref(false)
const route = useRoute()

async function loadBanner() {
  try {
    const d = await api.get('/api/announcements/current')
    banner.value = d && d.banner ? d.banner : null
    dismissed.value = false
  } catch (e) {
    banner.value = null
  }
}

onMounted(loadBanner)
watch(() => route.fullPath, loadBanner)
</script>
