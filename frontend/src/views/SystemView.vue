<template>
  <div>
    <h2 class="page-title">系统配置</h2>
    <p class="page-sub">SMTP、评论模板、Tracker、DHT 分层配置</p>

    <div v-if="msg" class="notice" :class="msgType">{{ msg }}</div>

    <div class="card">
      <h3>SMTP 参数</h3>
      <div class="row">
        <div class="field"><label>服务器</label><input v-model="smtp.host" /></div>
        <div class="field"><label>端口</label><input v-model="smtp.port" /></div>
        <div class="field"><label>账号</label><input v-model="smtp.user" /></div>
        <div class="field"><label>发件人</label><input v-model="smtp.from_addr" /></div>
        <div class="field"><label>密码（脱敏只写不读）</label><input v-model="smtp.password" type="password" placeholder="******" /></div>
        <label class="tag"><input type="checkbox" v-model="smtp.use_tls" style="width:auto;margin-right:6px;" />使用 TLS</label>
        <button @click="saveSmtp">保存 SMTP</button>
      </div>
    </div>

    <div class="card">
      <h3>评论 URL 模板</h3>
      <div class="row">
        <div class="field" style="flex:1;"><label>模板（必须含 {infohash}）</label><input v-model="comment.url_template" /></div>
        <button @click="saveComment">保存模板</button>
        <button class="ghost" @click="testComment">测试代理</button>
      </div>
      <div v-if="testResult" class="notice" :class="testResult.ok ? 'ok' : 'err'">{{ testResult.message }}</div>
    </div>

    <div class="card">
      <h3>Tracker 刷新配置</h3>
      <div class="row">
        <div class="field" style="flex:1;"><label>来源 URL</label><input v-model="tracker.source_url" /></div>
        <div class="field"><label>解析格式</label>
          <select v-model="tracker.parse_format"><option value="lines">每行一个</option><option value="comma">逗号分隔</option><option value="json">JSON 数组</option></select>
        </div>
        <div class="field"><label>刷新间隔(秒)</label><input v-model="tracker.refresh_interval" /></div>
        <button @click="saveTracker">保存配置</button>
        <button class="ghost" @click="refreshTracker">立即刷新</button>
      </div>
      <p class="muted">Tracker 池数量：{{ pool.length }}</p>
    </div>

    <div class="card">
      <h3>DHT 分层配置</h3>
      <details v-for="g in dhtGroups" :key="g.key" class="group" :open="g.expanded">
        <summary>{{ g.title }}（{{ g.fields.length }} 项）</summary>
        <div class="grid2" style="margin-top:12px;">
          <div class="field" v-for="f in g.fields" :key="f.name">
            <label :title="f.description">{{ f.label }}</label>
            <input v-if="f.type==='bool'" type="checkbox" v-model="dhtValues[f.name]" style="width:auto;" />
            <input v-else type="number" v-model.number="dhtValues[f.name]" />
          </div>
        </div>
      </details>
      <button @click="saveDht">保存 DHT 配置</button>
    </div>

    <div class="card">
      <h3>磁力链超时</h3>
      <div class="row">
        <div class="field"><label>获取元数据超时(秒)</label><input v-model="magnet.timeout_seconds" /></div>
        <button @click="saveMagnet">保存</button>
      </div>
    </div>
  </div>
</template>

<script setup>
import { onMounted, reactive, ref } from 'vue'
import { api } from '../api'

const smtp = reactive({ host: '', port: '', user: '', from_addr: '', use_tls: true, password: '' })
const comment = reactive({ url_template: '' })
const tracker = reactive({ source_url: '', parse_format: 'lines', refresh_interval: 86400 })
const pool = ref([])
const dhtGroups = ref([])
const dhtValues = reactive({})
const magnet = reactive({ timeout_seconds: 120 })
const testResult = ref(null)
const msg = ref('')
const msgType = ref('ok')
function notify(t, type = 'ok') { msg.value = t; msgType.value = type }

async function load() {
  try {
    const sys = await api.get('/admin/system-settings')
    Object.assign(smtp, sys.settings.smtp)
    if (!smtp.password) smtp.password = ''
    comment.url_template = (await api.get('/admin/comment-settings')).settings.url_template
    const tr = (await api.get('/admin/tracker-config')).settings
    tracker.source_url = tr.source_url || ''; tracker.parse_format = tr.parse_format || 'lines'; tracker.refresh_interval = tr.refresh_interval ?? 86400
    pool.value = (await api.get('/admin/trackers')).trackers || []
    const dht = (await api.get('/admin/dht-config')).config
    dhtGroups.value = dht.groups
    for (const g of dht.groups) for (const f of g.fields) dhtValues[f.name] = f.value
    magnet.timeout_seconds = (await api.get('/admin/magnet-settings')).settings.timeout_seconds
  } catch (e) { notify(e.message, 'err') }
}

async function saveSmtp() {
  try {
    await api.put('/admin/system-settings', {
      smtp: { host: smtp.host, port: Number(smtp.port) || 0, user: smtp.user, from_addr: smtp.from_addr, use_tls: smtp.use_tls, password: smtp.password }
    })
    notify('SMTP 参数已保存')
  } catch (e) { notify(e.message, 'err') }
}
async function saveComment() {
  try { await api.put('/admin/comment-settings', { url_template: comment.url_template }); notify('评论模板已保存') }
  catch (e) { notify(e.message, 'err') }
}
async function testComment() {
  testResult.value = null
  try {
    const r = await api.post('/admin/comment-settings/test', { url_template: comment.url_template })
    testResult.value = { ok: !!r.ok, message: r.message || (r.ok ? '代理成功' : '代理失败') }
  } catch (e) {
    testResult.value = { ok: false, message: '测试失败：' + e.message }
  }
}
async function saveTracker() {
  try {
    await api.put('/admin/tracker-config', { source_url: tracker.source_url, parse_format: tracker.parse_format, refresh_interval: Number(tracker.refresh_interval) || 86400 })
    notify('Tracker 配置已保存')
  } catch (e) { notify(e.message, 'err') }
}
async function refreshTracker() {
  try { const r = await api.post('/admin/trackers/refresh'); notify(r.ok ? `刷新成功，新增 ${r.result.added} 条` : `刷新失败：${r.result.error}`, r.ok ? 'ok' : 'err'); pool.value = (await api.get('/admin/trackers')).trackers || [] }
  catch (e) { notify(e.message, 'err') }
}
async function saveDht() {
  try { await api.put('/admin/dht-config', { ...dhtValues }); notify('DHT 配置已保存并应用') }
  catch (e) { notify(e.message, 'err') }
}
async function saveMagnet() {
  try { await api.put('/admin/magnet-settings', { timeout_seconds: Number(magnet.timeout_seconds) || 120 }); notify('磁力链超时已保存') }
  catch (e) { notify(e.message, 'err') }
}
onMounted(load)
</script>
