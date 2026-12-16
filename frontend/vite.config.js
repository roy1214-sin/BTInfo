import { defineConfig } from 'vite'
import vue from '@vitejs/plugin-vue'
import { VitePWA } from 'vite-plugin-pwa'

// 构建产物输出到项目根的 static/，资源 base 走 /static/（落在中间件放行的前缀内）。
// Service Worker 由 vite-plugin-pwa 的 Workbox generateSW 生成，预缓存静态资源与
// app shell（不含 index.html），导航请求在线走网络、离线回退 offline.html；
// 通过 /sw.js（scope:'/'）手动注册，从而可拦截根作用域的导航请求。
export default defineConfig({
  base: '/static/',
  plugins: [
    vue(),
    VitePWA({
      strategies: 'generateSW',
      injectRegister: false,
      registerType: 'autoUpdate',
      manifest: {
        name: 'BTInfo',
        short_name: 'BTInfo',
        description: 'BitTorrent 信息管理与磁力链转种子平台',
        start_url: '/',
        scope: '/',
        display: 'standalone',
        background_color: '#0f172a',
        theme_color: '#2563eb',
        icons: [
          { src: '/static/icons/icon-192.png', sizes: '192x192', type: 'image/png' },
          { src: '/static/icons/icon-512.png', sizes: '512x512', type: 'image/png', purpose: 'any maskable' }
        ]
      },
      workbox: {
        globPatterns: ['**/*.{js,css,ico,png,svg,webp,woff2}', 'offline.html', 'manifest.webmanifest'],
        globIgnores: ['**/index.html', '**/sw.js'],
        inlineWorkboxRuntime: true,
        modifyURLPrefix: { '': '/static/' },
        navigateFallback: '/static/offline.html',
        navigateFallbackDenylist: [
          /^\/api\//, /^\/setup/, /^\/admin\//, /^\/auth\//,
          /^\/seeds/, /^\/magnet/, /^\/records/, /^\/invitations/
        ],
        cleanupOutdatedCaches: true,
        clientsClaim: true,
        skipWaiting: true
      },
      devOptions: { enabled: false }
    })
  ],
  build: {
    outDir: '../static',
    emptyOutDir: true
  },
  server: { port: 5173 }
})
