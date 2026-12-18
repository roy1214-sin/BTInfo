<template>
  <div>
    <h2 class="page-title">种子编辑</h2>
    <p class="page-sub">选择你的种子，编辑显示名、Tracker、文件改名与排序，预览 infohash 变更后保存</p>

    <div v-if="msg" class="notice" :class="msgType">{{ msg }}</div>

    <div class="card">
      <h3>选择种子</h3>
      <div class="row">
        <div class="field" style="flex:1;min-width:260px;">
          <label>我的种子</label>
          <select v-model="selectedId" @change="loadTorrent">
            <option value="">请选择…</option>
            <option v-for="t in torrents" :key="t.id" :value="t.id">
              {{ t.display_name }}（{{ shortHash(t.info_hash) }}）
            </option>
          </select>
        </div>
        <button class="ghost" @click="loadList">刷新列表</button>
        <button class="ghost" @click="pickUpload" :disabled="uploading">{{ uploading ? '上传中…' : '上传 .torrent' }}</button>
        <input ref="uploadInput" type="file" accept=".torrent" style="display:none" @change="onUpload" />
      </div>
      <p v-if="!torrents.length" class="muted">暂无种子，请先到种子库上传。</p>
    </div>

    <div v-if="edit" class="card">
      <div class="row" style="justify-content:space-between;align-items:center;">
        <h3 style="margin:0;">编辑：{{ edit.origName }}</h3>
        <span class="muted" style="font-size:12px;">当前 infohash：{{ shortHash(edit.curInfoHash) }}</span>
      </div>

      <div class="field">
        <label>显示名</label>
        <input v-model="edit.displayName" />
      </div>

      <div class="field">
        <label>Tracker 列表（每行一个，可增删改）</label>
        <textarea v-model="edit.trackersText" rows="5" style="width:100%;box-sizing:border-box;"></textarea>
      </div>
      <div class="row" style="margin-bottom:10px;align-items:center;">
        <button class="ghost small" @click="importEffective" :disabled="importing">
          {{ importing ? '导入中…' : '一键导入本站已启用 Tracker' }}
        </button>
        <span class="muted" style="font-size:12px;">当前 {{ trackerLines.length }} 条 tracker</span>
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

      <p v-if="preview" class="muted" style="font-size:12px;margin-top:10px;">
        预览：{{ (preview.changed || preview.info_changed) ? '有改动' : '无改动' }} ·
        infohash {{ shortHash(preview.old_infohash) }} →
        {{ preview.piece_length_change_unsupported ? '（不支持改 piece 长度）' : shortHash(preview.new_infohash) }}
      </p>

      <div class="row" style="justify-content:space-between;align-items:center;margin-top:16px;">
        <div class="row">
          <button class="ghost small" @click="doPreview" :disabled="busy">预览变更</button>
          <button class="ghost small" @click="openExport" :disabled="busy">导出为磁力链</button>
        </div>
        <div class="row">
          <button class="ghost" @click="loadTorrent" :disabled="busy">重置</button>
          <button class="ghost" @click="discardSave" :disabled="busy" title="舍弃 info 改动，仅保留 tracker 变更">一键舍弃 info 改动</button>
          <button @click="save" :disabled="busy">{{ busy ? '保存中…' : '保存' }}</button>
        </div>
      </div>
    </div>

    <div v-if="exportOpen" class="modal-mask" style="z-index:60" @click.self="exportOpen = false">
      <div class="modal" style="width:min(600px,94vw);">
        <h3>导出为磁力链</h3>
        <p class="muted" style="font-size:12px;">请选择磁力链是否携带 tracker 信息：</p>
        <div class="row" style="gap:8px;margin-bottom:12px;">
          <button :class="['small', exportMode === 'with' ? '' : 'ghost']" @click="chooseExport('with')" :disabled="!trackerLines.length">
            带 tracker（{{ trackerLines.length }} 条）
          </button>
          <button :class="['small', exportMode === 'without' ? '' : 'ghost']" @click="chooseExport('without')">不带 tracker</button>
        </div>
        <p v-if="!trackerLines.length" class="muted" style="font-size:12px;">该种子无 tracker，仅可导出不带 tracker 的磁力链。</p>
        <div v-if="exportMagnet" class="field">
          <label>生成的磁力链</label>
          <textarea :value="exportMagnet" readonly rows="4" style="width:100%;box-sizing:border-box;word-break:break-all;" @focus="$event.target.select()"></textarea>
          <div class="row" style="margin-top:8px;justify-content:flex-end;gap:8px;">
            <button class="ghost" @click="exportOpen = false">关闭</button>
            <button @click="copyExport">复制</button>
          </div>
        </div>
        <div v-else class="row" style="justify-content:flex-end;">
          <button class="ghost" @click="exportOpen = false">取消</button>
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
          <button class="ghost" @click="confirmOpen = false" :disabled="busy">取消</button>
          <button class="ghost" @click="confirmDiscard" :disabled="busy">一键舍弃 info 改动（保留 tracker）</button>
          <button @click="confirmKeep" :disabled="busy">仍然保存</button>
        </div>
      </div>
    </div>
  </div>
</template>

<script setup>
import { computed, onMounted, ref } from 'vue'
import { useRoute } from 'vue-router'
import { api } from '../api'

const route = useRoute()

const torrents = ref([])
const selectedId = ref('')
const edit = ref(null)
const preview = ref(null)
const busy = ref(false)
const importing = ref(false)
const uploading = ref(false)
const uploadInput = ref(null)
const confirmOpen = ref(false)
const confirmInfo = ref({ old: '', new: '' })
const pendingPayload = ref(null)

const exportOpen = ref(false)
const exportMode = ref('')
const exportMagnet = ref('')
const recordedMagnet = ref('')

const msg = ref('')
const msgType = ref('ok')
function notify(t, type = 'ok') { msg.value = t; msgType.value = type }

function shortHash(h) { return h ? (h.slice(0, 12) + '…') : '—' }
function fmtSize(n) {
  n = Number(n) || 0
  if (n < 1024) return n + ' B'
  const units = ['KB', 'MB', 'GB', 'TB']
  let v = n, i = -1
  do { v /= 1024; i++ } while (v >= 1024 && i < units.length - 1)
  return v.toFixed(v < 10 ? 2 : 1) + ' ' + units[i]
}
const trackerLines = computed(() => {
  if (!edit.value) return []
  return edit.value.trackersText.split('\n').map((x) => x.trim()).filter(Boolean)
})

async function loadList() {
  try {
    const d = await api.get('/seeds')
    torrents.value = d.torrents || []
    const qid = route.query.torrent
    if (qid && !edit.value) {
      selectedId.value = Number(qid)
      await loadTorrent()
    }
  } catch (e) { notify(e.message, 'err') }
}

async function loadTorrent() {
  if (selectedId.value === '' || selectedId.value === null) { edit.value = null; return }
  try {
    const info = await api.get('/seeds/' + selectedId.value)
    edit.value = {
      id: Number(selectedId.value),
      origName: info.torrent.display_name,
      displayName: info.torrent.display_name,
      curInfoHash: info.torrent.info_hash,
      trackersText: (info.trackers || []).join('\n'),
      files: (info.files || []).map((f) => ({ index: f.index, path: f.path, origPath: f.path, size: f.size }))
    }
    preview.value = null
  } catch (e) { notify(e.message, 'err') }
}

function pickUpload() {
  if (uploadInput.value) uploadInput.value.click()
}
async function onUpload(e) {
  const f = e.target.files && e.target.files[0]
  if (!f) return
  uploading.value = true
  try {
    const fd = new FormData()
    fd.append('file', f)
    await api.upload('/seeds/upload', fd)
    notify('上传成功，已加入种子库')
    try { e.target.value = '' } catch (_) { /* ignore */ }
    await refreshListOnly()
  } catch (err) {
    notify(err.message, 'err')
    try { e.target.value = '' } catch (_) { /* ignore */ }
  } finally {
    uploading.value = false
  }
}

function moveFile(i, dir) {
  const j = i + dir
  const arr = edit.value.files
  if (j < 0 || j >= arr.length) return
  const item = arr.splice(i, 1)[0]
  arr.splice(j, 0, item)
  preview.value = null
}

function buildPayload() {
  const trackers = edit.value.trackersText.split('\n').map((x) => x.trim()).filter(Boolean)
  const files = edit.value.files
    .filter((f) => f.path && f.path !== f.origPath)
    .map((f) => ({ index: f.index, path: f.path }))
  const order = edit.value.files.map((f) => f.index)
  return { trackers, files, order }
}

async function importEffective() {
  importing.value = true
  try {
    const d = await api.get('/seeds/effective-trackers')
    const list = d.trackers || []
    const existing = edit.value.trackersText.split('\n').map((x) => x.trim()).filter(Boolean)
    const set = new Set(existing)
    let added = 0
    for (const u of list) {
      if (u && !set.has(u)) { set.add(u); existing.push(u); added++ }
    }
    edit.value.trackersText = existing.join('\n')
    preview.value = null
    notify(`已导入 ${added} 条本站启用 tracker（来源共 ${list.length} 条，已去重）`)
  } catch (e) { notify(e.message, 'err') } finally { importing.value = false }
}

function openExport() {
  if (!edit.value) return
  exportOpen.value = true
  exportMode.value = ''
  exportMagnet.value = ''
  recordedMagnet.value = ''
}
async function chooseExport(mode) {
  const hash = (edit.value.curInfoHash || '').toLowerCase()
  if (!hash) { notify('缺少 infohash，无法生成磁力链', 'err'); return }
  exportMode.value = mode
  let s = 'magnet:?xt=urn:btih:' + hash
  const dn = edit.value.displayName || edit.value.origName
  if (dn) s += '&dn=' + encodeURIComponent(dn)
  if (mode === 'with') {
    for (const tr of trackerLines.value) s += '&tr=' + encodeURIComponent(tr)
    if (!trackerLines.value.length) notify('该种子无 tracker，已生成不带 tracker 的磁力链', 'err')
  }
  exportMagnet.value = s
  if (s && s !== recordedMagnet.value) {
    try {
      await api.post('/magnet/export', { title: dn || '', magnet: s })
      recordedMagnet.value = s
      notify('已记录到我的记录/磁力链库')
    } catch (e) {
      notify(e.message + '（磁力链已生成，可手动复制）', 'err')
    }
  }
}
async function copyExport() {
  try { await navigator.clipboard.writeText(exportMagnet.value); notify('磁力链已复制') }
  catch (e) { notify('复制失败：' + e.message, 'err') }
}

async function doPreview() {
  busy.value = true
  msg.value = ''
  try {
    preview.value = await api.post('/seeds/' + edit.value.id + '/preview', buildPayload())
  } catch (e) { notify(e.message, 'err') } finally { busy.value = false }
}

async function save() {
  if (busy.value) return
  busy.value = true
  msg.value = ''
  try {
    const payload = buildPayload()
    const prev = await api.post('/seeds/' + edit.value.id + '/preview', payload)
    preview.value = prev
    if (prev.piece_length_change_unsupported) {
      notify('修改 piece 长度需要重新计算磁盘内容，本任务不支持', 'err')
      return
    }
    if (prev.info_changed && prev.new_infohash && prev.new_infohash !== prev.old_infohash) {
      pendingPayload.value = payload
      confirmInfo.value = { old: prev.old_infohash, new: prev.new_infohash }
      confirmOpen.value = true
      return
    }
    await doSave(payload, false)
  } catch (e) { notify(e.message, 'err') } finally { busy.value = false }
}

function confirmDiscard() { confirmOpen.value = false; doSave(pendingPayload.value, true) }
function confirmKeep() { confirmOpen.value = false; doSave(pendingPayload.value, false) }

async function discardSave() {
  await doSave(buildPayload(), true)
}

async function doSave(payload, discard) {
  busy.value = true
  msg.value = ''
  try {
    const body = { ...payload }
    if (discard) body.discard_info_changes = true
    const res = await api.post('/seeds/' + edit.value.id + '/save', body)
    if (edit.value.displayName && edit.value.displayName !== edit.value.origName) {
      await api.patch('/seeds/' + edit.value.id, { display_name: edit.value.displayName })
    }
    const tag = discard ? '（已舍弃 info 改动）' : ''
    notify('保存成功' + tag + (res && res.info_hash ? ('，infohash=' + shortHash(res.info_hash)) : ''))
    await loadTorrent()
    await refreshListOnly()
  } catch (e) { notify(e.message, 'err') } finally { busy.value = false }
}

async function refreshListOnly() {
  try {
    const d = await api.get('/seeds')
    torrents.value = d.torrents || []
  } catch (e) { /* ignore */ }
}

onMounted(loadList)
</script>
