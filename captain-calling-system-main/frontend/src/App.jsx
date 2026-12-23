import { createContext, useCallback, useContext, useEffect, useState } from 'react'
import { Navigate, NavLink, Route, Routes } from 'react-router-dom'
import { Bell, LayoutDashboard, Users, Grid3x3, Map, Cpu, Settings, LogOut, ClipboardList, UtensilsCrossed, Sun, Moon, Monitor, UserCog } from 'lucide-react'
import { api } from './api'
import { Login, Dashboard, Requests, Captains, Staff, Tables, Zones, Devices, Prefs } from './pages'

const Ctx = createContext()
const THEMES = { system: [Monitor, 'light'], light: [Sun, 'dark'], dark: [Moon, 'system'] }
const readTheme = () => { try { return localStorage.getItem('cc_theme') || 'system' } catch { return 'system' } }
export const useApp = () => useContext(Ctx)

export default function App() {
  const [user, setUser] = useState(null)
  const [ready, setReady] = useState(!localStorage.getItem('cc_token'))
  const [tick, setTick] = useState(0)
  const [note, setNote] = useState('')
  const [live, setLive] = useState(false)
  const [theme, setTheme] = useState(readTheme)
  useEffect(() => {
    document.documentElement.dataset.theme = theme
    try { localStorage.setItem('cc_theme', theme) } catch {}
  }, [theme])
  const notify = useCallback(m => { setNote(m); setTimeout(() => setNote(''), 4000) }, [])
  const run = async (fn, ok = 'Saved') => {
    try { await fn(); notify(ok); setTick(t => t + 1); return true } catch (e) { notify(e.message); return false }
  }
  useEffect(() => { if (!ready) api.get('/auth/me').then(r => setUser(r.data)).catch(() => {}).finally(() => setReady(true)) }, [ready])
  useEffect(() => {
    if (!user) return
    let ws, retry, ping, closed = false
    const open = () => {
      ws = new WebSocket(`${location.protocol === 'https:' ? 'wss' : 'ws'}://${location.host}/ws/events?token=${encodeURIComponent(localStorage.getItem('cc_token'))}`)
      ws.onopen = () => { setLive(true); setTick(t => t + 1); ping = setInterval(() => ws.send('ping'), 25000) }
      ws.onmessage = e => {
        const m = JSON.parse(e.data)
        if (m.event === 'pong' || m.event === 'connected') return
        if (m.event === 'waiter_request_updated' && m.action === 'created') { notify('New customer call'); navigator.vibrate?.(200) }
        if (m.event === 'waiter_request_escalated') notify('A call is overdue')
        setTick(t => t + 1)
      }
      ws.onclose = () => { setLive(false); clearInterval(ping); if (!closed) retry = setTimeout(open, 3000) }
    }
    open()
    return () => { closed = true; clearTimeout(retry); clearInterval(ping); ws.close() }
  }, [user?.id, notify])

  if (!ready) return <p className="p-8">Loading…</p>
  const admin = user?.role.name === 'admin'
  const logout = async () => { await api.post('/auth/logout').catch(() => {}); localStorage.removeItem('cc_token'); setUser(null) }
  const nav = [['/', 'Dashboard', LayoutDashboard], ['/requests', 'Requests', ClipboardList], ...(admin ? [
    ['/captains', 'Captains', Users], ['/staff', 'Staff', UserCog], ['/tables', 'Tables', Grid3x3], ['/zones', 'Zones', Map], ['/devices', 'Devices', Cpu], ['/settings', 'Settings', Settings]
  ] : [['/zones', 'Zones', Map]])]
  const guard = el => admin ? el : <Navigate to="/" />

  const [ThemeIcon, nextTheme] = THEMES[theme] || THEMES.system
  const themeButton = <button className="btn ghost" onClick={() => setTheme(nextTheme)} aria-label={`Theme: ${theme}. Switch to ${nextTheme}`} title={`Theme: ${theme}`}><ThemeIcon size={17} /></button>

  return <Ctx.Provider value={{ user, setUser, admin, tick, run, notify }}>
    {note && <div role="status" className="card fixed top-3 left-3 right-3 sm:left-auto z-30 flex items-center gap-3 !py-3 shadow-xl"><Bell size={18} className="text-(--accent)" />{note}</div>}
    {!user ? <><div className="fixed top-3 left-3 z-10">{themeButton}</div><Routes><Route path="/login" element={<Login />} /><Route path="*" element={<Navigate to="/login" />} /></Routes></> :
      <div className="min-h-screen">
        <div className="topbar">
          <header className="mx-auto flex max-w-7xl items-center gap-3 px-4 py-3 md:px-8">
            <span className="grid size-11 shrink-0 place-items-center rounded-full bg-(--gold) text-[#141a3a]"><UtensilsCrossed size={22} aria-hidden="true" /></span>
            <div className="min-w-0 mr-auto">
              <b className="block truncate text-xl font-extrabold [font-family:var(--display)]">Captain Calling</b>
              <span className="block truncate text-sm text-[#dfe3ff]">{user.full_name}</span>
            </div>
            <span className="pill" style={{ '--tone': live ? 'var(--done)' : 'var(--late)' }} aria-live="polite">{live ? 'Live' : 'Reconnecting'}</span>
            {themeButton}
            <button onClick={logout} className="btn ghost" aria-label="Log out" title="Log out"><LogOut size={17} /></button>
          </header>
          <nav className="dock">
            {nav.map(([to, text, Icon]) => <NavLink key={to} to={to} end className="nav"><Icon size={18} />{text}</NavLink>)}
          </nav>
        </div>
        <main className="mx-auto min-w-0 max-w-7xl space-y-6 p-4 pb-28 md:p-8">
          <Routes>
            <Route path="/" element={<Dashboard />} /><Route path="/requests" element={<Requests />} /><Route path="/zones" element={<Zones />} />
            <Route path="/captains" element={guard(<Captains />)} /><Route path="/staff" element={guard(<Staff />)} /><Route path="/tables" element={guard(<Tables />)} />
            <Route path="/devices" element={guard(<Devices />)} /><Route path="/settings" element={guard(<Prefs />)} />
            <Route path="*" element={<Navigate to="/" />} />
          </Routes>
        </main>
      </div>}
  </Ctx.Provider>
}
