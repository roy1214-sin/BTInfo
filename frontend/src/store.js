import { reactive } from 'vue'
import { api, getToken, setToken } from './api'

export const auth = reactive({
  user: null,
  quota: null,
  get isAdmin() {
    return !!(this.user && this.user.is_admin)
  },
  async loadMe() {
    const d = await api.get('/auth/me')
    this.user = d.user
    this.quota = d.quota
    return d
  },
  async login(username, password) {
    const d = await api.post('/auth/login', { username, password })
    setToken(d.token)
    this.user = d.user
    // 登录响应只含 user，不含 quota；这里补拉一次 /auth/me，避免工作台配额一直“加载中”直到刷新
    try { await this.loadMe() } catch (e) { /* ignore */ }
    return d
  },
  async logout() {
    try { await api.post('/auth/logout') } catch (e) { /* ignore */ }
    setToken('')
    this.user = null
    this.quota = null
  },
  token: getToken()
})
