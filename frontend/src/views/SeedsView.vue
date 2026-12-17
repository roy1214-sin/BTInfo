<template>
  <div>
    <h2 class="page-title">种子库</h2>
    <p class="page-sub">管理你的 .torrent 种子：文件夹归类、上传、下载、重命名与健康度查看</p>

    <div v-if="msg" class="notice" :class="msgType">{{ msg }}</div>

    <div class="card">
      <h3>文件夹</h3>
      <div class="row">
        <div class="field">
          <label>当前文件夹</label>
          <select v-model="filterFolder" @change="loadTorrents">
            <option value="">全部</option>
            <option v-for="f in folders" :key="f.id" :value="f.id">{{ f.name }}</option>
          </select>
        </div>
        <div class="field" style="flex:1;min-width:200px;">
          <label>新建文件夹</label>
          <input v-model="newFolder" placeholder="文件夹名称" @keyup.enter="createFolder" />
        </div>
        <button @click="createFolder">新建</button>
      </div>
      <table v-if="folders.length">
        <thead><tr><th>名称</th><th>类型</th><th>操作</th></tr></thead>
        <tbody>
          <tr v-for="f in folders" :key="f.id">
            <td>{{ f.name }}</td>
            <td><span class="tag" :class="f.is_builtin ? '' : 'ok'">{{ f.is_builtin ? '内置' : '自定义' }}</span></td>
            <td>
              <button class="small ghost" :disabled="f.is_builtin" @click="renameFolder(f)">重命名</button>
              <button class="small danger" :disabled="f.is_builtin" @click="deleteFolder(f)">删除</button>
            </td>
          </tr>
        </tbody>
      </table>
      <p v-else class="muted">加载中…</p>
    </div>

    <div class="card">
      <h3>上传 .torrent</h3>
      <div class="row">
        <div class="field" style="flex:1;min-width:240px;">
          <label>选择文件</label>
          <input type="file" accept=".torrent" @change="onFileChange" />
        </div>
        <div class="field">
          <label>目标文件夹（可选）</label>
          <select v-model="uploadFolder">
            <option value="">默认（上传种子）</option>
            <option v-for="f in folders" :key="f.id" :value="f.id">{{ f.name }}</option>
          </select>
        </div>
        <button :disabled="!uploadFile || uploading" @click="upload">上传</button>
      </div>
      <div
        class="row"
        style="justify-content:center;align-items:center;border:2px dashed var(--border);border-radius:10px;padding:18px;margin-top:8px;cursor:pointer;"
        :style="dragActive ? 'border-color:var(--primary);background:rgba(37,99,235,.08);' : ''"
        @dragover.prevent="dragActive = true"
        @dragleave.prevent="dragActive = false"
        @drop.prevent="onDrop"
      >
        <span class="muted" style="font-size:13px;">
          {{ uploadFile ? ('已选择：' + uploadFile.name) : '拖拽 .torrent 文件到此处自动填入' }}
        </span>
      </div>
    </div>

    <div class="card">
      <div class="row" style="justify-content:space-between;align-items:center;">
        <h3 style="margin:0;">种子列表（{{ filteredTorrents.length }}）</h3>
        <div class="row" style="align-items:center;">
          <button v-if="selectedIds.length" class="small danger" @click="batchDelete" :disabled="batchBusy">
            批量删除（{{ selectedIds.length }}）
          </button>
          <button class="ghost small" @click="loadTorrents">刷新</button>
        </div>
      </div>
      <div class="row" style="margin-bottom:10px;align-items:flex-end;">
        <div class="field" style="flex:1;min-width:220px;">
          <label>搜索（名称 / infohash）</label>
          <input v-model="keyword" placeholder="输入关键词过滤" />
        </div>
        <div class="field">
          <label>排序</label>
          <select v-model="sortBy">
            <option value="updated">最近更新</option>
            <option value="name">名称</option>
            <option value="size">大小</option>
          </select>
        </div>
      </div>
      <table v-if="pagedTorrents.length">
        <thead>
          <tr>
            <th style="width:30px;"><input type="checkbox" :checked="allSelected" :disabled="!pagedTorrents.length" @change="toggleAll" /></th>
            <th>名称</th><th>Info Hash</th><th>大小</th><th>更新时间</th><th>操作</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="t in pagedTorrents" :key="t.id">
            <td><input type="checkbox" :checked="selectedIds.includes(t.id)" @change="toggleOne(t.id)" /></td>
            <td style="max-width:260px;word-break:break-all;">
              <router-link :to="'/torrents/' + t.id">{{ t.display_name }}</router-link>
            </td>
            <td><code style="font-size:12px;">{{ t.info_hash || '-' }}</code></td>
            <td>{{ fmtSize(t.size_bytes) }}</td>
            <td class="muted">{{ fmtTime(t.updated_at) }}</td>
            <td>
              <button class="small ghost" @click="openDetail(t)">详情</button>
              <button class="small ghost" @click="openEdit(t)">编辑</button>
              <button class="small" @click="download(t)">下载</button>
              <button class="small ghost" @click="renameTorrent(t)">重命名</button>
              <button class="small danger" @click="deleteTorrent(t)">删除</button>
            </td>
          </tr>
        </tbody>
      </table>
      <p v-else-if="torrents.length" class="muted">无匹配种子</p>
      <p v-else class="muted">暂无种子</p>
      <div v-if="totalPages > 1" class="row" style="justify-content:flex-end;align-items:center;margin-top:10px;">
        <button class="small ghost" :disabled="page <= 1" @click="page--">上一页</button>
        <span class="muted">第 {{ page }} / {{ totalPages }} 页</span>
        <button class="small ghost" :disabled="page >= totalPages" @click="page++">下一页</button>
      </div>
    </div>

    <div v-if="detailOpen && detail" class="modal-mask" @click.self="detailOpen = false">
      <div class="modal" style="width:min(760px,94vw);">
        <h3>{{ detail.torrent.display_name }}</h3>
        <div class="row" style="align-items:center;margin-bottom:6px;">
          <span class="muted" style="font-size:12px;word-break:break-all;">Info Hash：{{ detail.torrent.info_hash }}</span>
          <button class="small ghost" @click="copyHash(detail.torrent.info_hash)">复制 infohash</button>
        </div>
        <p class="muted" style="font-size:12px;">大小：{{ fmtSize(detail.torrent.size_bytes) }} · 更新时间：{{ fmtTime(detail.torrent.updated_at) }}</p>

        <h3 style="margin-top:16px;">文件（{{ detail.files.length }}）</h3>
        <table v-if="detail.files.length">
          <thead><tr><th>路径</th><th>大小</th><th>健康（完整 peer 数）</th></tr></thead>
          <tbody>
            <tr v-for="(f, i) in detail.files" :key="i">
              <td style="word-break:break-all;">{{ f.path }}</td>
              <td>{{ fmtSize(f.size) }}</td>
              <td>{{ healthFor(f.path) }}</td>
            </tr>
          </tbody>
        </table>
        <p v-else class="muted">无文件信息</p>

        <h3 style="margin-top:16px;">Tracker（{{ detail.trackers.length }}）</h3>
        <ul v-if="detail.trackers.length" class="muted" style="font-size:12px;padding-left:18px;word-break:break-all;">
          <li v-for="(tr, i) in detail.trackers" :key="i">{{ tr }}</li>
        </ul>
        <p v-else class="muted">无 tracker</p>

        <h3 style="margin-top:16px;">健康度 / Peers</h3>
        <p class="muted" style="font-size:12px;">
          活跃 swarm：{{ detail.health.active ? '是' : '否' }} · 连接 peer 数：{{ detail.peers.count }}
          <span v-if="detail.health.note"> · {{ detail.health.note }}</span>
        </p>
        <table v-if="detail.peers.peers.length">
          <thead><tr><th>IP</th><th>客户端</th><th>进度</th></tr></thead>
          <tbody>
            <tr v-for="(p, i) in detail.peers.peers" :key="i">
              <td>{{ p.ip }}</td>
              <td>{{ p.client }}</td>
              <td>{{ p.progress }}%</td>
            </tr>
          </tbody>
        </table>
        <p v-else class="muted" style="font-size:12px;">当前无连接 peer</p>

        <div class="row" style="justify-content:flex-end;margin-top:18px;">
          <button class="ghost" @click="detailOpen = false">关闭</button>
        </div>
      </div>
    </div>
    <div v-if="editOpen && edit" class="modal-mask" @click.self="editOpen = false">
      <div class="modal" style="width:min(820px,96vw);max-height:90vh;overflow:auto;">
        <h3>编辑种子：{{ edit.display_name }}</h3>
        <div v-if="editMsg" class="notice" :class="editMsgType">{{ editMsg }}</div>

        <div class="field">
          <label>显示名</label>
          <input v-model="edit.display_name" />
        </div>

        <div class="field">
          <label>Tracker 列表（每行一个，可增删改）</label>
          <textarea v-model="edit.trackersText" rows="4" style="width:100%;box-sizing:border-box;"></textarea>
        </div>

        <h3 style="margin-top:12px;">文件（{{ edit.files.length }} 个，可改名、可上移/下移调整顺序）</h3>
        <table v-if="edit.files.length">
          <thead><tr><th>#</th><th>排序</th><th>路径</th><th>大小</th></tr></thead>
          <tbody>
            <tr v-for="(f, i) in edit.files" :key="f.index">
              <td>{{ i }}</td>
              <td style="white-space:nowrap;">
                <button class="small ghost" :disabled="i === 0" @click="moveFile(i, -1)">上移</button>
                <button class="small ghost" :disabled="i === edit.files.length - 1" @click="moveFile(i, 1)">下移</button>
              </td>
              <td><input v-model="f.path" style="width:100%;box-sizing:border-box;" /></td>
              <td>{{ fmtSize(f.size) }}</td>
            </tr>
          </tbody>
        </table>
        <p v-else class="muted">无文件信息</p>

        <p v-if="editPreview" class="muted" style="font-size:12px;margin-top:10px;">
          预览：{{ (editPreview.changed || editPreview.info_changed) ? '有改动' : '无改动' }} · infohash {{ shortHash(editPreview.old_infohash) }} → {{ editPreview.piece_length_change_unsupported ? '（不支持改 piece 长度）' : shortHash(editPreview.new_infohash) }}
        </p>

        <div class="row" style="justify-content:space-between;align-items:center;margin-top:16px;">
          <button class="ghost small" @click="previewEdit" :disabled="editBusy">预览变更</button>
          <div class="row">
            <button class="ghost" @click="editOpen = false">取消</button>
            <button @click="saveEdit" :disabled="editBusy">{{ editBusy ? '保存中…' : '保存' }}</button>
          </div>
        </div>
      </div>
    </div>

    <div v-if="confirmOpen" class="modal-mask" style="z-index:60" @click.self="confirmOpen = false">
      <div class="modal" style="width:min(560px,94vw);">
        <h3>infohash 将发生变化</h3>
        <p class="muted" style="font-size:12px;word-break:break-all;">旧：{{ confirmInfo.old }}</p>
        <p class="muted" style="font-size:12px;word-break:break-all;">新：{{ confirmInfo.new }}</p>
        <p class="muted" style="font-size:12px;">改名或调整顺序会改变 infohash，已在外部分享的链接将失效。可选择一键舍弃 info 改动（仅保留 tracker 变更），或仍然保存。</p>
        <div class="row" style="justify-content:flex-end;margin-top:16px;gap:8px;">
          <button class="ghost" @click="confirmOpen = false" :disabled="editBusy">取消</button>
          <button class="ghost" @click="chooseDiscard" :disabled="editBusy">一键舍弃 info 改动（保留 tracker）</button>
          <button @click="chooseKeep" :disabled="editBusy">仍然保存</button>
        </div>
      </div>
    </div>
  </div>
</template>

<script setup>
import { computed, onMounted, ref, watch } from 'vue'
import { api, getToken } from '../api'

const folders = ref([])
const torrents = ref([])
const filterFolder = ref('')
const newFolder = ref('')
const uploadFile = ref(null)
const uploadFolder = ref('')
const uploading = ref(false)
const dragActive = ref(false)
const selectedIds = ref([])
const batchBusy = ref(false)

const keyword = ref('')
const sortBy = ref('updated')
const page = ref(1)
const pageSize = 20

const detail = ref(null)
const detailOpen = ref(false)

const msg = ref('')
const msgType = ref('ok')
function notify(t, type = 'ok') { msg.value = t; msgType.value = type }

function fmtTime(s) { return s ? s.replace('T', ' ').slice(0, 19) : '-' }
function fmtSize(n) {
  n = Number(n) || 0
  if (n < 1024) return n + ' B'
  const units = ['KB', 'MB', 'GB', 'TB']
  let v = n, i = -1
  do { v /= 1024; i++ } while (v >= 1024 && i < units.length - 1)
  return v.toFixed(v < 10 ? 2 : 1) + ' ' + units[i]
}
function healthFor(path) {
  if (!detail.value || !detail.value.health || !detail.value.health.files) return '-'
  const hit = detail.value.health.files.find((h) => h.path === path)
  return hit ? hit.complete_peers : 0
}

const filteredTorrents = computed(() => {
  const kw = keyword.value.trim().toLowerCase()
  let list = torrents.value
  if (kw) {
    list = list.filter((t) =>
      (t.display_name || '').toLowerCase().includes(kw) || (t.info_hash || '').toLowerCase().includes(kw)
    )
  }
  const arr = [...list]
  if (sortBy.value === 'name') {
    arr.sort((a, b) => String(a.display_name || '').localeCompare(String(b.display_name || ''), 'zh-Hans-CN'))
  } else if (sortBy.value === 'size') {
    arr.sort((a, b) => (Number(b.size_bytes) || 0) - (Number(a.size_bytes) || 0))
  } else {
    arr.sort((a, b) => new Date(b.updated_at || 0) - new Date(a.updated_at || 0))
  }
  return arr
})
const totalPages = computed(() => Math.max(1, Math.ceil(filteredTorrents.value.length / pageSize)))
const pagedTorrents = computed(() => {
  const p = Math.min(page.value, totalPages.value)
  return filteredTorrents.value.slice((p - 1) * pageSize, p * pageSize)
})
watch([keyword, sortBy], () => { page.value = 1 })
watch(totalPages, (tp) => { if (page.value > tp) page.value = tp })

const allSelected = computed(() => pagedTorrents.value.length > 0 && pagedTorrents.value.every((t) => selectedIds.value.includes(t.id)))
function toggleAll() {
  if (allSelected.value) {
    const ids = pagedTorrents.value.map((t) => t.id)
    selectedIds.value = selectedIds.value.filter((x) => !ids.includes(x))
  } else {
    const set = new Set(selectedIds.value)
    pagedTorrents.value.forEach((t) => set.add(t.id))
    selectedIds.value = Array.from(set)
  }
}
function toggleOne(id) {
  const i = selectedIds.value.indexOf(id)
  if (i >= 0) selectedIds.value.splice(i, 1)
  else selectedIds.value.push(id)
}
async function batchDelete() {
  const ids = [...selectedIds.value]
  if (!ids.length) return
  if (!confirm('确定批量删除选中的 ' + ids.length + ' 个种子？')) return
  batchBusy.value = true
  let ok = 0
  const failed = []
  for (const id of ids) {
    try { await api.del('/seeds/' + id); ok++ } catch (e) { failed.push('#' + id + '：' + e.message) }
  }
  batchBusy.value = false
  selectedIds.value = []
  await loadTorrents()
  if (failed.length) notify('成功删除 ' + ok + ' 个，失败 ' + failed.length + ' 个（' + failed.join('；') + '）', 'err')
  else notify('已删除 ' + ok + ' 个种子')
}

async function loadFolders() {
  try {
    const d = await api.get('/seeds/folders')
    folders.value = d.folders || []
  } catch (e) { notify(e.message, 'err') }
}

async function loadTorrents() {
  try {
    const q = filterFolder.value !== '' ? ('?folder_id=' + filterFolder.value) : ''
    const d = await api.get('/seeds' + q)
    torrents.value = d.torrents || []
    page.value = 1
    selectedIds.value = []
  } catch (e) { notify(e.message, 'err') }
}

async function createFolder() {
  const name = newFolder.value.trim()
  if (!name) { notify('文件夹名称不能为空', 'err'); return }
  try {
    await api.post('/seeds/folders', { name })
    notify('文件夹已创建')
    newFolder.value = ''
    await loadFolders()
  } catch (e) { notify(e.message, 'err') }
}

async function renameFolder(f) {
  const v = prompt('新的文件夹名称：', f.name)
  if (v === null) return
  const name = v.trim()
  if (!name) { notify('文件夹名称不能为空', 'err'); return }
  try {
    await api.patch('/seeds/folders/' + f.id, { name })
    notify('文件夹已重命名')
    await loadFolders()
  } catch (e) { notify(e.message, 'err') }
}

async function deleteFolder(f) {
  if (!confirm('确定删除文件夹「' + f.name + '」？其下种子将移至未分类。')) return
  try {
    await api.del('/seeds/folders/' + f.id)
    notify('文件夹已删除')
    if (String(filterFolder.value) === String(f.id)) filterFolder.value = ''
    await loadFolders()
    await loadTorrents()
  } catch (e) { notify(e.message, 'err') }
}

function onFileChange(ev) {
  uploadFile.value = ev.target.files && ev.target.files[0] ? ev.target.files[0] : null
}

function onDrop(ev) {
  dragActive.value = false
  const f = ev.dataTransfer && ev.dataTransfer.files && ev.dataTransfer.files[0]
  if (!f) return
  if (!f.name.toLowerCase().endsWith('.torrent')) { notify('仅支持 .torrent 文件', 'err'); return }
  uploadFile.value = f
}

async function upload() {
  if (!uploadFile.value) { notify('请先选择 .torrent 文件', 'err'); return }
  uploading.value = true
  try {
    const fd = new FormData()
    fd.append('file', uploadFile.value)
    if (uploadFolder.value !== '') fd.append('folder_id', uploadFolder.value)
    const d = await api.upload('/seeds/upload', fd)
    notify('上传成功：' + (d.torrent ? d.torrent.display_name : ''))
    uploadFile.value = null
    await loadTorrents()
  } catch (e) { notify(e.message, 'err') } finally { uploading.value = false }
}

async function openDetail(t) {
  try {
    const [info, health, peers] = await Promise.all([
      api.get('/seeds/' + t.id),
      api.get('/seeds/' + t.id + '/health').catch(() => ({ active: false, files: [], note: '健康度获取失败' })),
      api.get('/seeds/' + t.id + '/peers').catch(() => ({ active: false, peers: [], count: 0 }))
    ])
    detail.value = {
      torrent: info.torrent,
      files: info.files || [],
      trackers: info.trackers || [],
      health: health || { active: false, files: [], note: '' },
      peers: peers || { active: false, peers: [], count: 0 }
    }
    detailOpen.value = true
  } catch (e) { notify(e.message, 'err') }
}

async function copyHash(h) {
  if (!h) return
  try {
    await navigator.clipboard.writeText(h)
    notify('已复制 infohash')
  } catch (e) { notify('复制失败：' + e.message, 'err') }
}

async function renameTorrent(t) {
  const v = prompt('新的显示名：', t.display_name)
  if (v === null) return
  const display_name = v.trim()
  if (!display_name) { notify('显示名不能为空', 'err'); return }
  try {
    await api.patch('/seeds/' + t.id, { display_name })
    notify('种子已重命名')
    await loadTorrents()
  } catch (e) { notify(e.message, 'err') }
}

async function deleteTorrent(t) {
  if (!confirm('确定删除种子「' + t.display_name + '」？')) return
  try {
    await api.del('/seeds/' + t.id)
    notify('种子已删除')
    await loadTorrents()
  } catch (e) { notify(e.message, 'err') }
}

async function download(t) {
  try {
    const res = await fetch(t.download_url, { headers: { Authorization: 'Bearer ' + getToken() } })
    if (!res.ok) throw new Error('下载失败：HTTP ' + res.status)
    const blob = await res.blob()
    const a = document.createElement('a')
    a.href = URL.createObjectURL(blob)
    a.download = t.display_name || ('seed-' + t.id + '.torrent')
    document.body.appendChild(a)
    a.click()
    a.remove()
    setTimeout(() => URL.revokeObjectURL(a.href), 1000)
  } catch (e) { notify(e.message, 'err') }
}

const editOpen = ref(false)
const edit = ref(null)
const editPreview = ref(null)
const editBusy = ref(false)
const editMsg = ref('')
const editMsgType = ref('ok')

const confirmOpen = ref(false)
const confirmInfo = ref({ old: '', new: '' })
const pendingPayload = ref(null)

function shortHash(h) { return h ? (h.slice(0, 12) + '…') : '—' }

async function openEdit(t) {
  try {
    const info = await api.get('/seeds/' + t.id)
    edit.value = {
      id: t.id,
      display_name: info.torrent.display_name,
      trackersText: (info.trackers || []).join(String.fromCharCode(10)),
      files: (info.files || []).map((f) => ({ index: f.index, path: f.path, origPath: f.path, size: f.size }))
    }
    editPreview.value = null
    editMsg.value = ''
    editOpen.value = true
  } catch (e) { notify(e.message, 'err') }
}

function moveFile(i, dir) {
  const j = i + dir
  const arr = edit.value.files
  if (j < 0 || j >= arr.length) return
  const item = arr.splice(i, 1)[0]
  arr.splice(j, 0, item)
  editPreview.value = null
}

function buildEditPayload() {
  const trackers = edit.value.trackersText.split(String.fromCharCode(10)).map((x) => x.trim()).filter(Boolean)
  const files = edit.value.files.filter((f) => f.path && f.path !== f.origPath).map((f) => ({ index: f.index, path: f.path }))
  const order = edit.value.files.map((f) => f.index)
  return { trackers, files, order }
}

async function previewEdit() {
  editBusy.value = true
  editMsg.value = ''
  try {
    editPreview.value = await api.post('/seeds/' + edit.value.id + '/preview', buildEditPayload())
  } catch (e) { editMsg.value = e.message; editMsgType.value = 'err' }
  finally { editBusy.value = false }
}

async function saveEdit() {
  editBusy.value = true
  editMsg.value = ''
  try {
    const payload = buildEditPayload()
    const prev = await api.post('/seeds/' + edit.value.id + '/preview', payload)
    editPreview.value = prev
    if (prev.piece_length_change_unsupported) {
      editMsg.value = '修改 piece 长度需要重新计算磁盘内容，本任务不支持'
      editMsgType.value = 'err'
      return
    }
    if (prev.info_changed && prev.new_infohash && prev.new_infohash !== prev.old_infohash) {
      pendingPayload.value = payload
      confirmInfo.value = { old: prev.old_infohash, new: prev.new_infohash }
      confirmOpen.value = true
      return
    }
    await doSave(payload, false)
  } catch (e) { editMsg.value = e.message; editMsgType.value = 'err' }
  finally { editBusy.value = false }
}

async function chooseDiscard() {
  confirmOpen.value = false
  const payload = pendingPayload.value
  await doSave(payload, true)
}
async function chooseKeep() {
  confirmOpen.value = false
  const payload = pendingPayload.value
  await doSave(payload, false)
}

async function doSave(payload, discard) {
  editBusy.value = true
  editMsg.value = ''
  try {
    const body = { ...payload }
    if (discard) body.discard_info_changes = true
    const res = await api.post('/seeds/' + edit.value.id + '/save', body)
    const cur = torrents.value.find((x) => x.id === edit.value.id)
    if (cur && edit.value.display_name && edit.value.display_name !== cur.display_name) {
      await api.patch('/seeds/' + edit.value.id, { display_name: edit.value.display_name })
    }
    editOpen.value = false
    await loadTorrents()
    const tag = discard ? '（已舍弃 info 改动）' : ''
    notify('保存成功' + tag + (res && res.info_hash ? ('，infohash=' + shortHash(res.info_hash)) : ''))
  } catch (e) { editMsg.value = e.message; editMsgType.value = 'err' }
  finally { editBusy.value = false }
}

onMounted(async () => {
  await loadFolders()
  await loadTorrents()
})
</script>
