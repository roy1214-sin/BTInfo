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
