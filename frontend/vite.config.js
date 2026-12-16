import { defineConfig } from 'vite'
import vue from '@vitejs/plugin-vue'
import { VitePWA } from 'vite-plugin-pwa'

// 构建产物输出到项目根的 static/，资源 base 走 /static/。
// Service Worker 采用 injectManifest 策略，使用 src/sw.js 这份手写实现：
//   - 导航请求（navigate）在线走网络，只有网络失败时才回退 offline.html；
//   - 静态资源缓存优先；/api、/setup、/auth 等一律 network-only，绝不缓存。
// 之前误用 generateSW + navigateFallback=offline.html 会导致「在线也返回离线页」的 bug，
// 因为 Workbox 的 navigateFallback 会拦截所有导航请求（非 denylist）并直接返回该页。
export default defineConfig({
  base: '/static/',
  plugins: [
    vue(),
    VitePWA({
      strategies: 'injectManifest',
      srcDir: 'src',
      filename: 'sw.js',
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
      injectManifest: {
        globPatterns: ['**/*.{js,css,ico,png,svg,webp,woff2}', 'offline.html', 'manifest.webmanifest'],
        globIgnores: ['**/index.html', '**/sw.js']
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
