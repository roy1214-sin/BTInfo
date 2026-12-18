<template>
  <div>
    <h2 class="page-title">系统配置</h2>
    <p class="page-sub">SMTP、评论模板、Tracker 多来源、DHT 分层配置</p>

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
      <h3>Tracker 多来源配置</h3>
      <p class="muted" style="font-size:12px;">每条来源独立刷新与启停；所有<b>启用</b>来源的 tracker 合并去重后立即作用于磁力链→种子转换。</p>

      <div class="row" style="margin-bottom:8px;">
        <div class="field"><label>刷新间隔(秒)</label><input v-model="tracker.refresh_interval" /></div>
        <button @click="saveTrackerInterval">保存刷新间隔</button>
        <button class="ghost" @click="refreshAll">刷新全部来源</button>
        <span class="tag ok">生效 Tracker：{{ effectiveCount }} 条</span>
      </div>

      <h3 style="margin-top:14px;">新增来源</h3>
      <div class="row">
        <div class="field"><label>名称</label><input v-model="newSrc.name" placeholder="来源名称" /></div>
        <div class="field"><label>类型</label>
          <select v-model="newSrc.source_type">
            <option value="url">URL 拉取</option>
            <option value="manual">手动粘贴</option>
          </select>
        </div>
        <div class="field"><label>解析格式</label>
          <select v-model="newSrc.parse_format">
            <option value="lines">每行一个</option>
            <option value="comma">逗号分隔</option>
            <option value="json">JSON 数组</option>
          </select>
        </div>
        <label class="tag"><input type="checkbox" v-model="newSrc.enabled" style="width:auto;margin-right:6px;" />启用</label>
      </div>
      <div class="field" style="min-width:100%;">
        <label>{{ newSrc.source_type === 'url' ? 'URL 地址' : 'Tracker 文本' }}</label>
        <textarea v-model="newSrc.content" rows="3" style="width:100%;box-sizing:border-box;"
          :placeholder="newSrc.source_type === 'url' ? 'https://example.com/trackers.txt' : '每行一个 tracker，或按所选解析格式填写'"></textarea>
      </div>
      <div class="row"><button @click="createSource">添加来源</button></div>

      <h3 style="margin-top:14px;">上传文件导入（.txt / .json）</h3>
      <div class="row">
        <div class="field"><label>文件</label><input type="file" accept=".txt,.json" @change="onImportFile" /></div>
        <div class="field"><label>名称（可选）</label><input v-model="importName" placeholder="默认取文件名" /></div>
        <div class="field"><label>解析格式</label>
          <select v-model="importFormat">
            <option value="">按扩展名自动</option>
            <option value="lines">每行一个</option>
            <option value="comma">逗号分隔</option>
            <option value="json">JSON 数组</option>
          </select>
        </div>
        <button :disabled="!importFile || importing" @click="doImport">{{ importing ? '导入中…' : '上传导入' }}</button>
      </div>

      <h3 style="margin-top:14px;">来源列表（{{ sources.length }}）</h3>
      <table v-if="sources.length">
        <thead><tr><th>名称</th><th>类型</th><th>格式</th><th>启用</th><th>Tracker 数</th><th>最近刷新</th><th>操作</th></tr></thead>
        <tbody>
          <tr v-for="s in sources" :key="s.id">
            <td>{{ s.name }}</td>
            <td><span class="tag">{{ typeLabel(s.source_type) }}</span></td>
            <td>{{ formatLabel(s.parse_format) }}</td>
            <td><input type="checkbox" :checked="s.enabled" @change="toggleSource(s)" style="width:auto;" /></td>
            <td>{{ s.tracker_count }}</td>
            <td class="muted" style="font-size:12px;">
              {{ s.last_refresh_at ? fmtTime(s.last_refresh_at) : '-' }}
              <span v-if="s.last_refresh_status === 'failed'" class="tag off">失败</span>
              <span v-else-if="s.last_refresh_status === 'ok'" class="tag ok">成功</span>
            </td>
            <td>
              <button class="small ghost" @click="refreshOne(s)">刷新</button>
              <button class="small ghost" @click="editSource(s)">编辑</button>
              <button class="small danger" @click="deleteSource(s)">删除</button>
              <div v-if="s.last_refresh_message" class="muted" style="font-size:12px;margin-top:4px;word-break:break-all;">{{ s.last_refresh_message }}</div>
            </td>
          </tr>
        </tbody>
      </table>
      <p v-else class="muted">暂无来源，请新增或导入。</p>
    </div>

    <div class="card">
      <h3>DHT Bootstrap 节点</h3>
      <p class="muted" style="font-size:12px;">所有<b>启用</b>节点在磁力链→种子转换时合并为 dht_bootstrap_nodes 应用到会话；内置节点（标「内置」）不可删除，仅可停用。</p>
      <div class="row" style="margin-bottom:8px;">
        <div class="field" style="flex:1;"><label>新增节点（host:port）</label><input v-model="newBoot.node" placeholder="router.bittorrent.com:6881" /></div>
        <label class="tag"><input type="checkbox" v-model="newBoot.enabled" style="width:auto;margin-right:6px;" />启用</label>
        <button @click="createBoot">添加节点</button>
      </div>
      <table v-if="bootstraps.length">
        <thead><tr><th>节点</th><th>来源</th><th>启用</th><th>操作</th></tr></thead>
        <tbody>
          <tr v-for="b in bootstraps" :key="b.id">
            <td>{{ b.node }} <span v-if="b.builtin" class="tag">内置</span></td>
            <td><span class="tag">{{ b.source || '-' }}</span></td>
            <td><input type="checkbox" :checked="b.enabled" @change="toggleBoot(b)" style="width:auto;" /></td>
            <td>
              <button class="small ghost" @click="editBoot(b)">编辑</button>
              <button class="small danger" :disabled="b.builtin" :title="b.builtin ? '内置节点不可删除，仅可停用' : ''" @click="deleteBoot(b)">删除</button>
            </td>
          </tr>
        </tbody>
      </table>
      <p v-else class="muted">暂无 DHT Bootstrap 节点。</p>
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

    <div class="card">
      <h3>磁力转种 · 网络高级选项</h3>
      <p class="muted" style="font-size:12px;">全部默认关闭；关闭时转换行为与历史完全一致。按部署网络情况按需开启。</p>
      <div class="row">
        <label class="tag"><input type="checkbox" v-model="netw.force_tcp" style="width:auto;margin-right:6px;" />强制 TCP（UDP 被封时开启）</label>
        <label class="tag"><input type="checkbox" v-model="netw.protocol_encryption" style="width:auto;margin-right:6px;" />协议加密 MSE/PE（加密 peer 连接，绕 DPI/限速）</label>
        <label class="tag"><input type="checkbox" v-model="netw.auto_retry" style="width:auto;margin-right:6px;" />失败自动重试</label>
        <div class="field"><label>重试次数</label><input type="number" min="0" v-model.number="netw.retry_count" /></div>
        <label class="tag"><input type="checkbox" v-model="netw.adaptive_timeout" style="width:auto;margin-right:6px;" />超时自适应</label>
        <button @click="saveNetwork">保存网络选项</button>
      </div>
    </div>
  </div>
</template>

<script setup>
import { onMounted, reactive, ref } from 'vue'
import { api } from '../api'

const smtp = reactive({ host: '', port: '', user: '', from_addr: '', use_tls: true, password: '' })
const comment = reactive({ url_template: '' })
const tracker = reactive({ refresh_interval: 86400 })
const sources = ref([])
const effectiveCount = ref(0)
const bootstraps = ref([])
const newBoot = reactive({ node: '', enabled: true })
const newSrc = reactive({ name: '', source_type: 'manual', content: '', parse_format: 'lines', enabled: true })
const importFile = ref(null)
const importName = ref('')
const importFormat = ref('')
const importing = ref(false)
const dhtGroups = ref([])
const dhtValues = reactive({})
const magnet = reactive({ timeout_seconds: 120 })
const netw = reactive({ force_tcp: false, protocol_encryption: false, auto_retry: false, retry_count: 2, adaptive_timeout: false })
const testResult = ref(null)
const msg = ref('')
const msgType = ref('ok')
function notify(t, type = 'ok') { msg.value = t; msgType.value = type }
function fmtTime(s) { return s ? s.replace('T', ' ').slice(0, 19) : '-' }
function typeLabel(t) { return { url: 'URL', manual: '手动', file: '文件', builtin: '内置' }[t] || t }
function formatLabel(f) { return { lines: '每行一个', comma: '逗号分隔', json: 'JSON 数组' }[f] || f }

async function load() {
  try {
    const sys = await api.get('/admin/system-settings')
    Object.assign(smtp, sys.settings.smtp)
    if (!smtp.password) smtp.password = ''
    comment.url_template = (await api.get('/admin/comment-settings')).settings.url_template
    const tr = (await api.get('/admin/tracker-config')).settings
    tracker.refresh_interval = tr.refresh_interval ?? 86400
    await loadSources()
    await loadBootstraps()
    const dht = (await api.get('/admin/dht-config')).config
    dhtGroups.value = dht.groups
    for (const g of dht.groups) for (const f of g.fields) dhtValues[f.name] = f.value
    magnet.timeout_seconds = (await api.get('/admin/magnet-settings')).settings.timeout_seconds
    Object.assign(netw, (await api.get('/admin/magnet-network-settings')).settings)
  } catch (e) { notify(e.message, 'err') }
}

async function loadSources() {
  const d = await api.get('/admin/tracker-sources')
  sources.value = d.sources || []
  effectiveCount.value = d.effective_count || 0
}

async function loadBootstraps() {
  const d = await api.get('/admin/dht-bootstraps')
  bootstraps.value = d.bootstraps || []
}

async function createBoot() {
  if (!newBoot.node.trim()) { notify('节点不能为空', 'err'); return }
  try {
    await api.post('/admin/dht-bootstraps', { node: newBoot.node.trim(), enabled: newBoot.enabled })
    notify('DHT Bootstrap 节点已添加')
    newBoot.node = ''
    await loadBootstraps()
  } catch (e) { notify(e.message, 'err') }
}

async function toggleBoot(b) {
  try {
    await api.patch('/admin/dht-bootstraps/' + b.id, { enabled: !b.enabled })
    await loadBootstraps()
    notify('节点已' + (!b.enabled ? '启用' : '停用'))
  } catch (e) { notify(e.message, 'err') }
}

async function editBoot(b) {
  const node = prompt('节点（host:port）：', b.node)
  if (node === null) return
  try {
    await api.patch('/admin/dht-bootstraps/' + b.id, { node: node.trim() })
    notify('节点已更新')
    await loadBootstraps()
  } catch (e) { notify(e.message, 'err') }
}

async function deleteBoot(b) {
  if (b.builtin) { notify('内置节点不可删除，仅可停用', 'err'); return }
  if (!confirm('确定删除节点「' + b.node + '」？')) return
  try {
    await api.del('/admin/dht-bootstraps/' + b.id)
    notify('节点已删除')
    await loadBootstraps()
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

async function saveTrackerInterval() {
  try {
    await api.put('/admin/tracker-config', { refresh_interval: Number(tracker.refresh_interval) || 86400 })
    notify('刷新间隔已保存')
  } catch (e) { notify(e.message, 'err') }
}

async function refreshAll() {
  try {
    const r = await api.post('/admin/trackers/refresh')
    const res = r.result || {}
    notify(`刷新完成：${res.ok_sources ?? 0}/${res.sources ?? 0} 个来源成功，生效 ${res.effective ?? 0} 条`, r.ok ? 'ok' : 'err')
    await loadSources()
  } catch (e) { notify(e.message, 'err') }
}

async function createSource() {
  if (!newSrc.content.trim()) { notify('来源内容不能为空', 'err'); return }
  try {
    const r = await api.post('/admin/tracker-sources', {
      name: newSrc.name.trim(),
      source_type: newSrc.source_type,
      content: newSrc.content,
      parse_format: newSrc.parse_format,
      enabled: newSrc.enabled
    })
    notify(r.message || '来源已添加', r.refresh && r.refresh.ok ? 'ok' : 'err')
    newSrc.name = ''; newSrc.content = ''
    await loadSources()
  } catch (e) { notify(e.message, 'err') }
}

async function toggleSource(s) {
  try {
    await api.put('/admin/tracker-sources/' + s.id, { enabled: !s.enabled })
    await loadSources()
    notify('来源已' + (!s.enabled ? '启用' : '停用'))
  } catch (e) { notify(e.message, 'err') }
}

async function refreshOne(s) {
  try {
    const r = await api.post('/admin/tracker-sources/' + s.id + '/refresh')
    notify(r.ok ? `来源「${s.name}」刷新成功，解析 ${r.result.count} 条` : `来源「${s.name}」刷新失败：${r.result.error}`, r.ok ? 'ok' : 'err')
    await loadSources()
  } catch (e) { notify(e.message, 'err') }
}

async function editSource(s) {
  const name = prompt('来源名称：', s.name)
  if (name === null) return
  const content = prompt(s.source_type === 'url' ? 'URL：' : 'Tracker 文本：', s.content)
  if (content === null) return
  const fmt = prompt('解析格式（lines / comma / json）：', s.parse_format)
  if (fmt === null) return
  try {
    await api.put('/admin/tracker-sources/' + s.id, { name: name.trim(), content: content, parse_format: fmt.trim() })
    notify('来源已更新')
    await loadSources()
  } catch (e) { notify(e.message, 'err') }
}

async function deleteSource(s) {
  if (!confirm('确定删除来源「' + s.name + '」？其 tracker 将从生效集合移除。')) return
  try {
    await api.del('/admin/tracker-sources/' + s.id)
    notify('来源已删除')
    await loadSources()
  } catch (e) { notify(e.message, 'err') }
}

function onImportFile(ev) {
  importFile.value = ev.target.files && ev.target.files[0] ? ev.target.files[0] : null
}

async function doImport() {
  if (!importFile.value) { notify('请先选择文件', 'err'); return }
  importing.value = true
  try {
    const fd = new FormData()
    fd.append('file', importFile.value)
    if (importName.value.trim()) fd.append('name', importName.value.trim())
    if (importFormat.value) fd.append('parse_format', importFormat.value)
    fd.append('enabled', 'true')
    const r = await api.upload('/admin/tracker-sources/import', fd)
    notify(r.refresh && r.refresh.ok ? `导入成功，解析 ${r.refresh.count} 条` : `导入完成，但首次解析失败：${r.refresh && r.refresh.error}`, r.refresh && r.refresh.ok ? 'ok' : 'err')
    importFile.value = null
    importName.value = ''
    await loadSources()
  } catch (e) { notify(e.message, 'err') } finally { importing.value = false }
}

async function saveDht() {
  try { await api.put('/admin/dht-config', { ...dhtValues }); notify('DHT 配置已保存并应用') }
  catch (e) { notify(e.message, 'err') }
}
async function saveMagnet() {
  try { await api.put('/admin/magnet-settings', { timeout_seconds: Number(magnet.timeout_seconds) || 120 }); notify('磁力链超时已保存') }
  catch (e) { notify(e.message, 'err') }
}
async function saveNetwork() {
  try {
    const r = await api.put('/admin/magnet-network-settings', {
      force_tcp: !!netw.force_tcp,
      protocol_encryption: !!netw.protocol_encryption,
      auto_retry: !!netw.auto_retry,
      retry_count: Number(netw.retry_count) || 0,
      adaptive_timeout: !!netw.adaptive_timeout
    })
    if (r.settings) Object.assign(netw, r.settings)
    notify('网络高级选项已保存')
  } catch (e) { notify(e.message, 'err') }
}
onMounted(load)
</script>
