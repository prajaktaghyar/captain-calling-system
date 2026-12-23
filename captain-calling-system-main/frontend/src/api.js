import axios from 'axios'
export const api = axios.create({ baseURL: '/api' })
api.interceptors.request.use(c => {
  const t = localStorage.getItem('cc_token'), d = localStorage.getItem('cc_device')
  if (t) c.headers.Authorization = `Bearer ${t}`
  if (d) c.headers['X-Device-Token'] = d
  return c
})
api.interceptors.response.use(r => r, e => {
  if (e.response?.status === 401 && !e.config.url.includes('/login')) { localStorage.removeItem('cc_token'); location.assign('/login') }
  const d = e.response?.data?.detail
  return Promise.reject(new Error(Array.isArray(d) ? d.map(x => x.msg).join(' ') : d || e.message))
})
export const label = s => String(s ?? '').replace(/waiter/gi, 'captain').replace(/_/g, ' ')
