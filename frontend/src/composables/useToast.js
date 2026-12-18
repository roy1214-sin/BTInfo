import { reactive } from 'vue'

export const toasts = reactive([])

let seq = 0

export function showToast(msg, type = 'ok', duration = 3500) {
  if (msg === undefined || msg === null || msg === '') return
  const id = ++seq
  const t = type === 'err' ? 'err' : (type === 'info' ? 'info' : 'ok')
  toasts.push({ id, msg: String(msg), type: t })
  if (duration > 0) setTimeout(() => removeToast(id), duration)
  return id
}

export function removeToast(id) {
  const i = toasts.findIndex((x) => x.id === id)
  if (i !== -1) toasts.splice(i, 1)
}
