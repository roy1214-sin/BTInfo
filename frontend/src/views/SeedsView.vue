<template>
  <div>
    <h2 class="page-title">种子库</h2>
    <p class="page-sub">像网盘一样管理你的 .torrent 种子：文件夹分类、上传、搜索、批量操作与健康度查看</p>

    <div v-if="msg" class="notice" :class="msgType">{{ msg }}</div>

    <div class="drive">
      <!-- 左侧文件夹栏 -->
      <aside class="drive-sidebar">
        <div class="side-head">
          <span>文件夹</span>
        </div>
        <div class="folder-list">
          <div class="folder-item" :class="{ active: currentKey === '__all__' }" @click="selectFolder('__all__')">
            <span class="fi-icon">🗂️</span>
            <span class="fi-name">全部</span>
            <span class="fi-count">{{ allCount }}</span>
          </div>
          <div class="folder-item" :class="{ active: currentKey === '__none__' }" @click="selectFolder('__none__')">
            <span class="fi-icon">📭</span>
            <span class="fi-name">未分类</span>
            <span class="fi-count">{{ noneCount }}</span>
          </div>

          <div class="side-sep" v-if="builtinFolders.length"><span>内置文件夹</span></div>
          <div
            v-for="f in builtinFolders"
            :key="f.id"
            class="folder-item"
            :class="{ active: currentKey === 'f:' + f.id }"
            @click="selectFolder('f:' + f.id)"
          >
            <span class="fi-icon">📁</span>
            <span class="fi-name" :title="f.name">{{ f.name }}</span>
            <span class="fi-badge">内置</span>
            <span class="fi-count">{{ countForFolder(f.id) }}</span>
          </div>

          <div class="side-sep" v-if="customFolders.length"><span>自定义文件夹</span></div>
          <div
            v-for="f in customFolders"
            :key="f.id"
            class="folder-item"
            :class="{ active: currentKey === 'f:' + f.id }"
            @click="selectFolder('f:' + f.id)"
          >
            <span class="fi-icon">📁</span>
            <span class="fi-name" :title="f.name">{{ f.name }}</span>
            <span class="fi-count">{{ countForFolder(f.id) }}</span>
            <span class="fi-ops">
              <button class="mini ghost" title="重命名" @click.stop="renameFolder(f)">✎</button>
              <button class="mini danger" title="删除" @click.stop="deleteFolder(f)">🗑</button>
            </span>
          </div>
        </div>

        <div class="side-new">
          <input v-model="newFolder" placeholder="新建文件夹" @keyup.enter="createFolder" />
          <button class="small" title="新建文件夹" @click="createFolder">＋</button>
        </div>
      </aside>

      <!-- 右侧文件区 -->
      <section class="drive-main">
        <!-- 顶部工具栏 -->
        <div class="toolbar">
          <div class="crumbs">
            <span class="crumb-root" @click="selectFolder('__all__')">种子库</span>
            <span class="sep">/</span>
            <span class="crumb-cur">{{ currentTitle }}</span>
          </div>
          <div class="tools">
            <input class="search" v-model="keyword" placeholder="搜索名称 / infohash" />
            <select v-model="sortBy" class="sortsel">
              <option value="updated">最近更新</option>
              <option value="name">名称</option>
              <option value="size">大小</option>
            </select>
            <div class="view-toggle">
              <button :class="{ on: viewMode === 'grid' }" title="网格视图" @click="viewMode = 'grid'">▦</button>
              <button :class="{ on: viewMode === 'list' }" title="列表视图" @click="viewMode = 'list'">☰</button>
            </div>
            <button class="small" :disabled="uploading" @click="pickFile">{{ uploading ? '上传中…' : '上传' }}</button>
            <input ref="fileInput" type="file" accept=".torrent" multiple style="display:none" @change="onFileSelected" />
          </div>
        </div>

        <!-- 批量操作条 -->
        <div v-if="selectedIds.length" class="batchbar">
          <span>已选 {{ selectedIds.length }} 项</span>
          <button class="small ghost" @click="openMove(selectedIds)">移动到…</button>
          <button class="small ghost" @click="batchDownload">批量下载</button>
          <button class="small danger" :disabled="batchBusy" @click="batchDelete">批量删除</button>
          <button class="small ghost" @click="selectedIds = []">取消选择</button>
        </div>

        <!-- 文件区（支持拖拽上传） -->
        <div
          class="dropzone"
          :class="{ drag: dragActive }"
          @dragenter.prevent="onDragEnter"
          @dragover.prevent
          @dragleave.prevent="onDragLeave"
          @drop.prevent="onDrop"
        >
          <div v-if="dragActive" class="drag-hint">松开即可上传 .torrent 到当前文件夹</div>

          <div v-if="loading" class="empty">
            <div class="empty-icon">⏳</div>
            <p class="muted">加载中…</p>
          </div>

          <template v-else-if="pagedTorrents.length">
            <label class="selall">
              <input type="checkbox" :checked="allSelected" @change="toggleAll" /> 全选本页
            </label>

            <!-- 网格视图 -->
            <div v-if="viewMode === 'grid'" class="file-grid">
              <div v-for="t in pagedTorrents" :key="t.id" class="file-card" :class="{ sel: selectedIds.includes(t.id) }">
                <label class="chk"><input type="checkbox" :checked="selectedIds.includes(t.id)" @change="toggleOne(t.id)" /></label>
                <div class="fc-icon">🧲</div>
                <div class="fc-name" :title="t.display_name">{{ t.display_name }}</div>
                <div class="fc-meta">{{ fmtSize(t.size_bytes) }} · {{ fmtTime(t.updated_at) }}</div>
                <div class="fc-ops">
                  <button class="mini ghost" @click="openDetail(t)">详情</button>
                  <button class="mini ghost" @click="openEdit(t)">编辑</button>
                  <button class="mini" @click="download(t)">下载</button>
                  <button class="mini ghost" @click="openMove(t.id)">移动</button>
                  <button class="mini danger" @click="deleteTorrent(t)">删除</button>
                </div>
              </div>
            </div>

            <!-- 列表视图 -->
            <table v-else class="file-table">
              <thead>
                <tr>
                  <th style="width:34px;"><input type="checkbox" :checked="allSelected" @change="toggleAll" /></th>
                  <th>名称</th><th>Info Hash</th><th>大小</th><th>更新时间</th><th style="width:260px;">操作</th>
                </tr>
              </thead>
              <tbody>
                <tr v-for="t in pagedTorrents" :key="t.id" :class="{ sel: selectedIds.includes(t.id) }">
                  <td><input type="checkbox" :checked="selectedIds.includes(t.id)" @change="toggleOne(t.id)" /></td>
                  <td style="max-width:280px;word-break:break-all;">{{ t.display_name }}</td>
                  <td><code style="font-size:12px;">{{ t.info_hash || '-' }}</code></td>
                  <td>{{ fmtSize(t.size_bytes) }}</td>
                  <td class="muted">{{ fmtTime(t.updated_at) }}</td>
                  <td class="ops-cell">
                    <button class="mini ghost" @click="openDetail(t)">详情</button>
                    <button class="mini ghost" @click="openEdit(t)">编辑</button>
                    <button class="mini" @click="download(t)">下载</button>
                    <button class="mini ghost" @click="openMove(t.id)">移动</button>
                    <button class="mini danger" @click="deleteTorrent(t)">删除</button>
                  </td>
                </tr>
              </tbody>
            </table>

            <div v-if="totalPages > 1" class="pager">
              <button class="small ghost" :disabled="page <= 1" @click="page--">上一页</button>
              <span class="muted">第 {{ page }} / {{ totalPages }} 页</span>
              <button class="small ghost" :disabled="page >= totalPages" @click="page++">下一页</button>
            </div>
          </template>

          <!-- 空状态 -->
          <div v-else class="empty">
            <div class="empty-icon">📂</div>
            <p>{{ keyword ? '没有匹配的种子' : '这里还没有种子' }}</p>
            <p class="muted">拖拽 .torrent 文件到此处，或点击右上角「上传」</p>
          </div>
        </div>
      </section>
    </div>

    <!-- 移动文件到文件夹 -->
    <div v-if="moveOpen" class="modal-mask" @click.self="moveOpen = false">
      <div class="modal" style="width:min(440px,94vw);">
        <h3>移动到文件夹</h3>
        <p class="muted" style="font-size:12px;">共 {{ moveIds.length }} 个种子</p>
        <div class="field" style="min-width:100%;">
          <label>目标文件夹</label>
          <select v-model="moveTargetVal" style="width:100%;">
            <option value="">未分类</option>
            <option v-for="f in folders" :key="f.id" :value="String(f.id)">{{ f.name }}{{ f.is_builtin ? '（内置）' : '' }}</option>
          </select>
        </div>
        <div class="row" style="justify-content:flex-end;margin-top:12px;">
          <button class="ghost" @click="moveOpen = false">取消</button>
          <button :disabled="moveBusy" @click="confirmMove">{{ moveBusy ? '移动中…' : '确定移动' }}</button>
        </div>
      </div>
    </div>

    <!-- 详情弹窗 -->
    <div v-if="detailOpen && detail" class="modal-mask" @click.self="detailOpen = false">
      <div class="modal" style="width:min(760px,94vw);">
        <h3>{{ detail.torrent.display_name }}</h3>
        <div class="row" style="align-items:center;margin-bottom:6px;">
          <span class="muted" style="font-size:12px;word-break:break-all;">Info Hash：{{ detail.torrent.info_hash }}</span>
          <button class="small ghost" @click="copyHash(detail.torrent.info_hash)">复制 infohash</button>
        </div>
        <p class="muted" style="font-size:12px;">大小：{{ fmtSize(detail.torrent.size_bytes) }} · 更新时间：{{ fmtTime(detail.torrent.updated_at) }}</p>

        <div class="row" style="margin:10px 0;">
          <button class="small" @click="download(detail.torrent)">下载</button>
          <button class="small ghost" @click="openEdit(detail.torrent)">编辑</button>
          <button class="small ghost" @click="renameTorrent(detail.torrent)">重命名</button>
          <button class="small ghost" @click="openMove(detail.torrent.id)">移动到文件夹</button>
        </div>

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
  </div>
</template>

<script setup>
import { computed, onMounted, ref, watch } from 'vue'
import { useRouter } from 'vue-router'
import { api, getToken } from '../api'

const router = useRouter()

const folders = ref([])
const allTorrents = ref([])
const loading = ref(false)
const uploading = ref(false)
const batchBusy = ref(false)

// 当前文件夹：'__all__' 全部 | '__none__' 未分类 | 'f:<id>' 具体文件夹
const currentKey = ref('__all__')
const newFolder = ref('')
const fileInput = ref(null)
const dragActive = ref(false)

const keyword = ref('')
const sortBy = ref('updated')
const viewMode = ref('grid')
const page = ref(1)
const pageSize = 24

const selectedIds = ref([])

const detail = ref(null)
const detailOpen = ref(false)

const moveOpen = ref(false)
const moveIds = ref([])
const moveTargetVal = ref('')
const moveBusy = ref(false)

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

const builtinFolders = computed(() => folders.value.filter((f) => f.is_builtin))
const customFolders = computed(() => folders.value.filter((f) => !f.is_builtin))
const allCount = computed(() => allTorrents.value.length)
const noneCount = computed(() => allTorrents.value.filter((t) => t.folder_id == null).length)
function countForFolder(fid) { return allTorrents.value.filter((t) => t.folder_id === fid).length }

const currentFolderObj = computed(() => {
  if (currentKey.value.startsWith('f:')) {
    const id = Number(currentKey.value.slice(2))
    return folders.value.find((f) => f.id === id) || null
  }
  return null
})
const currentTitle = computed(() => {
  if (currentKey.value === '__all__') return '全部文件'
  if (currentKey.value === '__none__') return '未分类'
  return currentFolderObj.value ? currentFolderObj.value.name : '文件夹'
})

const filteredTorrents = computed(() => {
  let list = allTorrents.value
  if (currentKey.value === '__none__') {
    list = list.filter((t) => t.folder_id == null)
  } else if (currentKey.value.startsWith('f:')) {
    const id = Number(currentKey.value.slice(2))
    list = list.filter((t) => t.folder_id === id)
  }
  const kw = keyword.value.trim().toLowerCase()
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
watch([keyword, sortBy, viewMode], () => { page.value = 1 })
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

function selectFolder(key) {
  currentKey.value = key
  page.value = 1
  selectedIds.value = []
}

async function loadFolders() {
  try {
    const d = await api.get('/seeds/folders')
    folders.value = d.folders || []
  } catch (e) { notify(e.message, 'err') }
}

async function loadTorrents() {
  loading.value = true
  try {
    const d = await api.get('/seeds')
    allTorrents.value = d.torrents || []
  } catch (e) { notify(e.message, 'err') }
  finally { loading.value = false }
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
    if (currentKey.value === 'f:' + f.id) currentKey.value = '__all__'
    await loadFolders()
    await loadTorrents()
  } catch (e) { notify(e.message, 'err') }
}

function pickFile() { fileInput.value && fileInput.value.click() }

let dragDepth = 0
function onDragEnter() { dragDepth++; dragActive.value = true }
function onDragLeave() {
  dragDepth = Math.max(0, dragDepth - 1)
  if (dragDepth === 0) dragActive.value = false
}
function onDrop(ev) {
  dragDepth = 0
  dragActive.value = false
  const files = ev.dataTransfer && ev.dataTransfer.files
  if (files && files.length) doUpload(Array.from(files))
}

function onFileSelected(ev) {
  const files = ev.target.files
  if (files && files.length) doUpload(Array.from(files))
  ev.target.value = ''
}

function uploadTargetFolderId() {
  // 具体且非内置的文件夹才作为上传目标；全部/未分类/内置 → 默认“上传种子”文件夹
  const f = currentFolderObj.value
  if (f && !f.is_builtin) return f.id
  return ''
}

async function doUpload(files) {
  const list = files.filter((f) => (f.name || '').toLowerCase().endsWith('.torrent'))
  if (!list.length) { notify('仅支持 .torrent 文件', 'err'); return }
  uploading.value = true
  let ok = 0
  const failed = []
  const fid = uploadTargetFolderId()
  for (const f of list) {
    try {
      const fd = new FormData()
      fd.append('file', f)
      if (fid !== '') fd.append('folder_id', fid)
      await api.upload('/seeds/upload', fd)
      ok++
    } catch (e) { failed.push(f.name + '：' + e.message) }
  }
  uploading.value = false
  await loadTorrents()
  if (failed.length) notify('成功上传 ' + ok + ' 个，失败 ' + failed.length + ' 个（' + failed.join('；') + '）', 'err')
  else notify('已上传 ' + ok + ' 个种子')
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
    if (detail.value && detail.value.torrent.id === t.id) detail.value.torrent.display_name = display_name
  } catch (e) { notify(e.message, 'err') }
}

async function deleteTorrent(t) {
  if (!confirm('确定删除种子「' + t.display_name + '」？')) return
  try {
    await api.del('/seeds/' + t.id)
    notify('种子已删除')
    selectedIds.value = selectedIds.value.filter((x) => x !== t.id)
    await loadTorrents()
  } catch (e) { notify(e.message, 'err') }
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

function openMove(ids) {
  moveIds.value = Array.isArray(ids) ? [...ids] : [ids]
  moveTargetVal.value = ''
  moveOpen.value = true
}

async function confirmMove() {
  const fid = moveTargetVal.value === '' ? null : Number(moveTargetVal.value)
  moveBusy.value = true
  let ok = 0
  const failed = []
  for (const id of moveIds.value) {
    try { await api.patch('/seeds/' + id, { folder_id: fid }); ok++ } catch (e) { failed.push('#' + id + '：' + e.message) }
  }
  moveBusy.value = false
  moveOpen.value = false
  selectedIds.value = []
  if (detail.value) detailOpen.value = false
  await loadTorrents()
  if (failed.length) notify('成功移动 ' + ok + ' 个，失败 ' + failed.length + ' 个（' + failed.join('；') + '）', 'err')
  else notify('已移动 ' + ok + ' 个种子')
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

async function batchDownload() {
  const ids = [...selectedIds.value]
  if (!ids.length) return
  for (const id of ids) {
    const t = allTorrents.value.find((x) => x.id === id)
    if (t) await download(t)
  }
}

function openEdit(t) {
  router.push('/seed-edit?torrent=' + t.id)
}

onMounted(async () => {
  await loadFolders()
  await loadTorrents()
})
</script>

<style scoped>
.drive { display: flex; gap: 16px; align-items: flex-start; }

/* 左侧文件夹栏 */
.drive-sidebar {
  width: 240px; flex-shrink: 0; background: var(--panel); border: 1px solid var(--border);
  border-radius: 12px; padding: 12px; position: sticky; top: 12px;
  display: flex; flex-direction: column; gap: 8px; max-height: calc(100vh - 40px);
}
.side-head { font-size: 13px; color: var(--muted); font-weight: 600; padding: 2px 6px; }
.folder-list { display: flex; flex-direction: column; gap: 2px; overflow: auto; }
.folder-item {
  display: flex; align-items: center; gap: 8px; padding: 8px 10px; border-radius: 8px;
  cursor: pointer; color: var(--text); font-size: 14px; white-space: nowrap;
}
.folder-item:hover { background: var(--panel-2); }
.folder-item.active { background: var(--primary); color: #fff; }
.fi-icon { font-size: 15px; line-height: 1; }
.fi-name { flex: 1; overflow: hidden; text-overflow: ellipsis; }
.fi-badge { font-size: 11px; opacity: .75; border: 1px solid currentColor; border-radius: 999px; padding: 0 6px; }
.fi-count { font-size: 12px; opacity: .7; }
.fi-ops { display: none; gap: 4px; }
.folder-item:hover .fi-ops { display: inline-flex; }
.side-sep { font-size: 12px; color: var(--muted); padding: 10px 6px 4px; }
.side-new { display: flex; gap: 6px; margin-top: 6px; }
.side-new input { flex: 1; min-width: 0; padding: 6px 8px; font-size: 13px; }

/* 右侧主区 */
.drive-main { flex: 1; min-width: 0; }
.toolbar {
  display: flex; align-items: center; justify-content: space-between; gap: 12px; flex-wrap: wrap;
  background: var(--panel); border: 1px solid var(--border); border-radius: 12px;
  padding: 10px 14px; margin-bottom: 12px;
}
.crumbs { display: flex; align-items: center; gap: 6px; font-size: 14px; }
.crumb-root { color: #60a5fa; cursor: pointer; }
.crumb-root:hover { text-decoration: underline; }
.crumbs .sep { color: var(--muted); }
.crumb-cur { font-weight: 600; }
.tools { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; }
.tools .search { width: 200px; }
.tools .sortsel { padding: 6px 8px; font-size: 13px; }
.view-toggle { display: inline-flex; border: 1px solid var(--border); border-radius: 8px; overflow: hidden; }
.view-toggle button {
  background: var(--panel-2); color: var(--muted); border: 0; border-radius: 0;
  padding: 6px 10px; font-size: 14px; cursor: pointer;
}
.view-toggle button.on { background: var(--primary); color: #fff; }

.batchbar {
  display: flex; align-items: center; gap: 10px; flex-wrap: wrap;
  background: rgba(37,99,235,.12); border: 1px solid var(--primary);
  border-radius: 10px; padding: 8px 12px; margin-bottom: 12px; font-size: 13px;
}

/* 文件区 */
.dropzone {
  position: relative; border: 1px solid var(--border); border-radius: 12px;
  background: var(--panel); padding: 14px; min-height: 240px;
}
.dropzone.drag { border: 2px dashed var(--primary); background: rgba(37,99,235,.08); }
.drag-hint {
  position: absolute; inset: 0; display: flex; align-items: center; justify-content: center;
  color: #93c5fd; font-size: 14px; pointer-events: none; z-index: 2;
}
.selall { display: inline-flex; align-items: center; gap: 6px; font-size: 13px; color: var(--muted); margin-bottom: 10px; }

.file-grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(170px, 1fr)); gap: 14px; }
.file-card {
  position: relative; background: var(--panel-2); border: 1px solid var(--border);
  border-radius: 10px; padding: 14px 12px 10px; display: flex; flex-direction: column;
  align-items: center; gap: 6px; text-align: center;
}
.file-card.sel { border-color: var(--primary); box-shadow: 0 0 0 2px rgba(37,99,235,.35); }
.file-card .chk { position: absolute; top: 8px; left: 8px; }
.fc-icon { font-size: 34px; line-height: 1; }
.fc-name {
  font-size: 13px; font-weight: 600; width: 100%; overflow: hidden; text-overflow: ellipsis;
  display: -webkit-box; -webkit-line-clamp: 2; -webkit-box-orient: vertical; word-break: break-all; min-height: 34px;
}
.fc-meta { font-size: 12px; color: var(--muted); }
.fc-ops { display: flex; flex-wrap: wrap; gap: 4px; justify-content: center; margin-top: 4px; }

.file-table td.ops-cell { white-space: nowrap; }
.file-table tr.sel td { background: rgba(37,99,235,.12); }

.pager { display: flex; align-items: center; justify-content: flex-end; gap: 10px; margin-top: 12px; }

.empty { display: flex; flex-direction: column; align-items: center; justify-content: center; padding: 60px 10px; text-align: center; }
.empty-icon { font-size: 44px; margin-bottom: 8px; }
.empty p { margin: 4px 0; }

.mini { padding: 3px 8px; font-size: 12px; border-radius: 6px; line-height: 1.4; }

@media (max-width: 900px) {
  .drive { flex-direction: column; }
  .drive-sidebar { width: 100%; position: static; max-height: none; }
  .tools .search { width: 100%; }
  .file-grid { grid-template-columns: repeat(auto-fill, minmax(140px, 1fr)); }
}
</style>
