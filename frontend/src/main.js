import { createApp } from 'vue'
import App from './App.vue'
import router from './router'
import './style.css'

createApp(App).use(router).mount('#app')

// 手动以根 scope 注册 Service Worker：注册 URL 为 /sw.js（由后端根路径返回构建产物），
// 这样 SW 的 location 位于根，scope '/' 生效，才能拦截根作用域的导航请求。
if ('serviceWorker' in navigator) {
  window.addEventListener('load', () => {
    navigator.serviceWorker
      .register('/sw.js', { scope: '/' })
      .catch((e) => console.warn('Service Worker 注册失败：', e))
  })
}
