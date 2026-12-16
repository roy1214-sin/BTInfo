<template>
  <div>
    <h2 class="page-title">审计日志</h2>
    <p class="page-sub">只读：操作者 / 操作类型 / 目标对象 / 时间</p>

    <div v-if="msg" class="notice" :class="msgType">{{ msg }}</div>

    <div class="card">
      <div class="row" style="justify-content:space-between;margin-bottom:10px;">
        <span class="muted">共 {{ logs.length }} 条</span>
        <button class="ghost" @click="load">刷新</button>
      </div>
      <table v-if="logs.length">
        <thead><tr><th>ID</th><th>操作者</th><th>操作类型</th><th>目标类型</th><th>目标ID</th><th>详情</th><th>时间</th></tr></thead>
        <tbody>
          <tr v-for="l in logs" :key="l.id">
            <td>{{ l.id }}</td>
            <td>{{ l.operator_username }}</td>
            <td>{{ l.action }}</td>
            <td>{{ l.target_type }}</td>
            <td>{{ l.target_id }}</td>
            <td style="max-width:320px;word-break:break-all;">{{ l.detail }}</td>
            <td>{{ l.created_at }}</td>
          </tr>
        </tbody>
      </table>
      <p v-else class="muted">暂无审计记录</p>
    </div>
  </div>
</template>

<script setup>
import { onMounted, ref } from 'vue'
import { api } from '../api'
const logs = ref([])
const msg = ref('')
const msgType = ref('ok')
async function load() {
  try { logs.value = (await api.get('/admin/audit-logs')).logs || [] }
  catch (e) { msg.value = e.message; msgType.value = 'err' }
}
onMounted(load)
</script>
