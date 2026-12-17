<template>
  <div>
    <h2 class="page-title">评论查看</h2>
    <p class="page-sub">输入 40 位十六进制 infohash，通过反代在下方内嵌展示评论页</p>

    <div v-if="msg" class="notice" :class="msgType">{{ msg }}</div>

    <div class="card">
      <div class="row">
        <div class="field" style="flex:1;min-width:320px;">
          <label>Info Hash（40 位十六进制）</label>
          <input v-model="infohash" placeholder="0123456789abcdef0123456789abcdef01234567" @keyup.enter="load" />
        </div>
        <button :disabled="!valid" @click="load">加载评论</button>
        <button v-if="src" class="ghost" @click="reload">重新加载</button>
      </div>
      <p v-if="infohash && !valid" class="muted" style="color:#fca5a5;">infohash 必须为 40 位十六进制字符</p>
    </div>

    <div v-if="src" class="card">
      <h3>评论内容</h3>
      <iframe :src="src" style="width:100%;height:70vh;border:1px solid var(--border);border-radius:10px;background:#fff;" @error="onError"></iframe>
    </div>
    <div v-else class="card">
      <p class="muted">尚未加载任何评论。输入合法 infohash 后点击「加载评论」。</p>
    </div>
  </div>
</template>

<script setup>
import { computed, ref } from 'vue'
import { getToken } from '../api'

const infohash = ref('')
const src = ref('')
const msg = ref('')
const msgType = ref('ok')

const valid = computed(() => /^[0-9a-fA-F]{40}$/.test(infohash.value.trim()))

function notify(t, type = 'ok') { msg.value = t; msgType.value = type }

function build() {
  const ih = infohash.value.trim().toLowerCase()
  return '/api/comment-proxy?token=' + encodeURIComponent(getToken()) + '&infohash=' + ih
}

function load() {
  if (!valid.value) { notify('infohash 必须为 40 位十六进制字符', 'err'); return }
  msg.value = ''
  src.value = build()
}

function reload() {
  if (!src.value) return
  const base = src.value.split('&_=')[0]
  src.value = base + '&_=' + Date.now()
}

function onError() {
  notify('评论页加载失败，已降级显示（不影响种子库等其它功能）', 'err')
}
</script>
