/* BTInfo Service Worker（手写，经 vite-plugin-pwa injectManifest 构建）
 * 纪律：
 *  - 只缓存静态资源与 app shell；
 *  - 任何 API 请求（/api、/auth、/admin、/seeds、/magnet、/records、/invitations、/setup）
 *    一律 network-only，绝不缓存；
 *  - 导航请求（mode==='navigate'）**在线走网络**，只有网络失败时才回退 offline.html（“离线不可用”）。
 */
// 由 vite-plugin-pwa injectManifest 注入的预缓存清单（构建产物）。
// 必须真正使用该变量，否则打包时会被 tree-shaking 移除，导致 manifest 注入点丢失、构建失败。
const PRECACHE = self.__WB_MANIFEST || []
const CACHE = 'btinfo-shell-v2'
const SHELL = ['/', '/index.html', '/offline.html', '/manifest.webmanifest']

const API_PREFIXES = [
  '/api/', '/setup', '/auth/', '/admin/', '/seeds', '/magnet', '/records', '/invitations'
]

self.addEventListener('install', (event) => {
  event.waitUntil(
    (async () => {
      const cache = await caches.open(CACHE)
      const urls = new Set(SHELL)
      for (const entry of PRECACHE) {
        const u = typeof entry === 'string' ? entry : (entry && entry.url)
        if (!u) continue
        urls.add(u.startsWith('/') ? u : '/' + u)
      }
      // 逐个加入，单个失败不影响其它（离线首次安装时尽力而为）
      for (const url of urls) {
        try { await cache.add(new Request(url, { cache: 'reload' })) } catch (e) { /* ignore */ }
      }
      await self.skipWaiting()
    })()
  )
})

self.addEventListener('activate', (event) => {
  event.waitUntil(
    (async () => {
      const keys = await caches.keys()
      await Promise.all(keys.filter((k) => k !== CACHE).map((k) => caches.delete(k)))
      await self.clients.claim()
    })()
  )
})

function isApi(pathname) {
  return API_PREFIXES.some((p) => pathname === p || pathname.startsWith(p))
}

async function offlineResponse() {
  const cache = await caches.open(CACHE)
  const cached =
    (await cache.match('/offline.html')) || (await cache.match('/static/offline.html'))
  if (cached) return cached
  return new Response(
    '<!doctype html><html lang="zh-CN"><head><meta charset="utf-8"><title>BTInfo 离线</title></head>' +
      '<body style="font-family:Microsoft YaHei,Arial;text-align:center;margin-top:20vh;">' +
      '<h1>离线不可用，请连接网络后重试</h1></body></html>',
    { headers: { 'Content-Type': 'text/html; charset=utf-8' } }
  )
}

self.addEventListener('fetch', (event) => {
  const req = event.request
  if (req.method !== 'GET') return
  let url
  try { url = new URL(req.url) } catch (e) { return }
  if (url.origin !== self.location.origin) return // 跨域请求直接走网络
  if (isApi(url.pathname)) return // API network-only：不 respondWith，交给浏览器直连

  if (req.mode === 'navigate') {
    // 导航：网络优先。在线一定拿到服务端真实页面；只有 fetch 抛错（真正断网）才回退离线页。
    event.respondWith(
      (async () => {
        try {
          return await fetch(req)
        } catch (e) {
          return await offlineResponse()
        }
      })()
    )
    return
  }

  // 静态资源：缓存优先，回源成功后写缓存
  event.respondWith(
    (async () => {
      const cache = await caches.open(CACHE)
      const hit = await cache.match(req)
      if (hit) return hit
      try {
        const resp = await fetch(req)
        const cacheable =
          resp && resp.ok &&
          (url.pathname.startsWith('/static/') ||
            ['script', 'style', 'image', 'font', 'manifest'].includes(req.destination))
        if (cacheable) cache.put(req, resp.clone())
        return resp
      } catch (e) {
        return new Response('', { status: 504, statusText: 'Offline' })
      }
    })()
  )
})
