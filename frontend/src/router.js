import { createRouter, createWebHistory } from 'vue-router'
import { getToken } from './api'
import { auth } from './store'

const routes = [
  { path: '/login', component: () => import('./views/Login.vue'), meta: { public: true } },
  { path: '/register', component: () => import('./views/RegisterView.vue'), meta: { public: true } },
  {
    path: '/',
    component: () => import('./views/UserLayout.vue'),
    meta: { auth: true },
    children: [
      { path: '', redirect: '/dashboard' },
      { path: 'dashboard', component: () => import('./views/Dashboard.vue'), meta: { auth: true } },
      { path: 'magnet', component: () => import('./views/MagnetView.vue'), meta: { auth: true } },
      { path: 'torrents', component: () => import('./views/SeedsView.vue'), meta: { auth: true } },
      { path: 'torrents/:id', component: () => import('./views/TorrentDetailView.vue'), meta: { auth: true } },
      { path: 'seed-edit', component: () => import('./views/SeedEditView.vue'), meta: { auth: true } },
      { path: 'magnet-library', component: () => import('./views/MagnetLibraryView.vue'), meta: { auth: true } },
      { path: 'myrecords', component: () => import('./views/RecordsView.vue'), meta: { auth: true } },
      { path: 'comments', component: () => import('./views/CommentsView.vue'), meta: { auth: true } }
    ]
  },
  {
    path: '/admin',
    component: () => import('./views/AdminLayout.vue'),
    meta: { auth: true, admin: true },
    children: [
      { path: '', redirect: '/admin/registration' },
      { path: 'registration', component: () => import('./views/RegistrationView.vue') },
      { path: 'members', component: () => import('./views/UsersView.vue') },
      { path: 'group-settings', component: () => import('./views/GroupsView.vue') },
      { path: 'quota', component: () => import('./views/QuotaView.vue') },
      { path: 'notices', component: () => import('./views/AnnouncementsView.vue') },
      { path: 'system', component: () => import('./views/SystemView.vue') },
      { path: 'audit', component: () => import('./views/AuditView.vue') },
      { path: 'self', component: () => import('./views/SelfView.vue') }
    ]
  },
  { path: '/:pathMatch(.*)*', redirect: '/dashboard' }
]

const router = createRouter({
  history: createWebHistory(),
  routes
})

router.beforeEach(async (to) => {
  if (to.meta.public) return true
  if (!getToken()) return { path: '/login', query: { redirect: to.fullPath } }
  // 登录后 store 只 set 了 user、未 set quota；这里在缺 user 或缺 quota 时都补拉一次，避免配额一直“加载中”
  if (!auth.user || !auth.quota) {
    try {
      await auth.loadMe()
    } catch (e) {
      return { path: '/login' }
    }
  }
  if (to.meta.admin && !auth.isAdmin) return { path: '/dashboard' }
  return true
})

export default router
