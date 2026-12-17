// 配额单位统一：
// 存储空间 / 下载流量在数据库中以「字节」存储，界面统一按「MiB」输入、按可读单位展示；
// 磁力链条目 / 评论查看次数 / 下载次数为计数（条 / 次）。
export const MIB = 1048576

export const QUOTA_FIELDS = [
  { key: 'storage_limit', label: '存储空间', kind: 'bytes' },
  { key: 'magnet_limit', label: '磁力链条目', kind: 'count', unit: '条' },
  { key: 'comment_view_limit', label: '评论查看次数', kind: 'count', unit: '次' },
  { key: 'download_limit', label: '下载次数', kind: 'count', unit: '次' },
  { key: 'download_traffic_limit', label: '下载流量', kind: 'bytes' }
]

export function fieldMeta(key) {
  return QUOTA_FIELDS.find((f) => f.key === key)
}

// 字节 -> 可读单位（B/KiB/MiB/GiB/TiB/PiB），纯展示用
export function fmtBytes(n) {
  const v = Number(n) || 0
  if (v < 1024) return v + ' B'
  const units = ['KiB', 'MiB', 'GiB', 'TiB', 'PiB']
  let x = v
  let i = -1
  do { x /= 1024; i++ } while (x >= 1024 && i < units.length - 1)
  return (Math.round(x * 100) / 100) + ' ' + units[i]
}

export function fmtCount(n, unit) {
  return (Number(n) || 0) + ' ' + unit
}

// 按字段类型返回带单位的可读字符串；空值返回 '-'
export function fmtQuota(key, value) {
  const m = fieldMeta(key)
  if (!m) return value === null || value === undefined ? '-' : String(value)
  if (value === null || value === undefined) return '-'
  return m.kind === 'bytes' ? fmtBytes(value) : fmtCount(value, m.unit)
}

// 字节 -> MiB 字符串（输入框回显，最多 8 位小数并去掉多余 0，保证往返不丢精度）
export function bytesToMiB(bytes) {
  if (bytes === null || bytes === undefined || bytes === '') return ''
  const v = Number(bytes) / MIB
  if (!Number.isFinite(v)) return ''
  return String(Math.round(v * 1e8) / 1e8)
}

// MiB -> 字节（提交用）；空值返回 null
export function mibToBytes(mib) {
  if (mib === '' || mib === null || mib === undefined) return null
  const v = Number(mib)
  if (!Number.isFinite(v)) return null
  return Math.round(v * MIB)
}
