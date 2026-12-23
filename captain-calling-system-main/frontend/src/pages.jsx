import { useEffect, useState } from 'react'
import { api, label } from './api'
import { useApp } from './App'
import Overview from "./Overview"
import { Bell, GlassWater, Receipt, BookOpen, Sparkles, HelpCircle, CheckCircle2 } from 'lucide-react'

const TYPES = ['call_waiter', 'water', 'bill', 'menu', 'cleaning', 'assistance']
function useGet(url) {
  const { tick, notify } = useApp()
  const [data, set] = useState(null)
  useEffect(() => { let on = true; api.get(url).then(r => on && set(r.data)).catch(e => notify(e.message)); return () => { on = false } }, [url, tick])
  return data
}
const opts = (list, key) => (list || []).map(x => [x.id, x[key]])

function Form({ fields, onSave, button, initial = {}, inline }) {
  const [v, set] = useState(initial)
  const [open, setOpen] = useState(false)
  useEffect(() => {
    const esc = e => e.key === 'Escape' && setOpen(false)
    addEventListener('keydown', esc); return () => removeEventListener('keydown', esc)
  }, [])
  const form = <form className={`card w-full ${inline ? '' : 'max-w-md'} space-y-3`} onSubmit={async e => { e.preventDefault(); if (await onSave(v)) { set(initial); setOpen(false) } }}>
    {!inline && <h2 className="text-lg font-extrabold">{button}</h2>}
    {fields.map(([k, text, o]) => Array.isArray(o)
      ? <select key={k} aria-label={text} className="input" required={!k.endsWith('_id')} value={v[k] ?? ''} onChange={e => set({ ...v, [k]: e.target.value })}>
          <option value="">{text}</option>{o.map(([id, n]) => <option key={id} value={id}>{label(n)}</option>)}</select>
      : <input key={k} aria-label={text} placeholder={text} className="input" {...o} value={v[k] ?? ''} onChange={e => set({ ...v, [k]: e.target.value })} />)}
    <div className="flex gap-2"><button className="btn flex-1">{button}</button>{!inline && <button type="button" className="btn ghost" onClick={() => setOpen(false)}>Close</button>}</div>
  </form>
  if (inline) return form
  return <><button className="btn" onClick={() => setOpen(true)}>+ {button}</button>
    {open && <div role="dialog" aria-modal="true" className="fixed inset-0 z-20 grid place-items-center bg-black/60 backdrop-blur-sm p-4">{form}</div>}</>
}
function Table({ title, head, rows }) {
  return <><h1>{title}</h1>
    <div className="card overflow-x-auto"><table><thead><tr>{head.map(h => <th key={h}>{h}</th>)}</tr></thead>
      <tbody>{rows?.map((r, i) => <tr key={i}>{r.map((c, j) => <td key={j} data-label={head[j]}>{c}</td>)}</tr>)}</tbody></table>
      {!rows ? <p className="p-2">Loading…</p> : !rows.length && <p className="p-2 text-slate-500">Nothing here yet.</p>}</div></>
}

export function Login() {
  const { setUser, notify } = useApp()
  const [busy, setBusy] = useState(false)
  const login = async v => {
    setBusy(true)
    try {
      if (v.code) localStorage.setItem('cc_device', (await api.post('/security/pair', { code: v.code })).data.device_token)
      const { data } = await api.post('/auth/login', { username: v.username, password: v.password })
      localStorage.setItem('cc_token', data.access_token); setUser(data.user)
    } catch (e) { notify(e.message) }
    setBusy(false)
  }
  return <div className="min-h-screen grid place-items-center p-4"><div className="w-full max-w-sm space-y-5">
    <div className="text-center space-y-2"><span className="token mx-auto w-20" style={{ '--tone': 'var(--accent)' }}><Bell size={36} aria-hidden="true" /></span>
      <h1>Captain Calling</h1><p className="text-(--muted)">Sign in to start taking table calls.</p></div>
    <Form inline onSave={login} button={busy ? 'Signing in…' : 'Sign in'} fields={[['username', 'Username', { required: true, minLength: 3 }], ['password', 'Password', { required: true, type: 'password' }], ['code', 'Pairing code (new phones only)']]} />
  </div></div>
}

function Calls({ history }) {
  const { admin, user, run } = useApp()
  const all = useGet('/waiter-requests')
  const captains = useGet('/auth/waiters')
  const manager = admin || user.role.name === 'captain'
  const [, setNow] = useState(0)
  useEffect(() => { const t = setInterval(() => setNow(Date.now()), 1000); return () => clearInterval(t) }, [])
  const act = (r, a, body) => run(() => api.patch(`/waiter-requests/${r.id}/${a}`, body), 'Request updated')
  const list = all?.filter(r => history || ['pending', 'accepted'].includes(r.status))
  const utc = t => new Date(/Z|[+-]\d\d:\d\d$/.test(t) ? t : t + 'Z')
  const ICONS = { call_waiter: Bell, water: GlassWater, bill: Receipt, menu: BookOpen, cleaning: Sparkles, assistance: HelpCircle }
  const clock = s => s < 3600 ? `${Math.floor(s / 60)}:${String(s % 60).padStart(2, '0')}` : `${Math.floor(s / 3600)}h ${Math.floor(s / 60) % 60}m`
  return <><div className="flex items-baseline gap-3"><h1>{history ? 'Request history' : 'Live calls'}</h1>{!history && list && <span className="text-(--muted)">{list.length} open</span>}</div>
    {!list ? <p>Loading…</p> : !list.length && <div className="card text-center text-(--muted) !py-12"><CheckCircle2 className="mx-auto mb-2 text-(--done)" size={32} />{history ? 'No requests yet.' : 'All tables are looked after.'}</div>}
    <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-3">{list?.map(r => {
      const open = ['pending', 'accepted'].includes(r.status)
      const late = r.escalated_at && r.status === 'pending'
      const tone = late ? 'late' : { pending: 'wait', accepted: 'busy', completed: 'done' }[r.status] || 'muted'
      const secs = Math.max(0, Math.floor((Date.now() - utc(r.created_at)) / 1000))
      const Icon = ICONS[r.request_type] || Bell
      return <article key={r.id} className={`card ticket ${late ? 'late' : ''}`} style={{ '--tone': `var(--${tone})` }}>
        <div className="flex items-center gap-4">
          <p className="token" aria-label={`Table ${r.table.table_number}`}>{r.table.table_number}</p>
          <div className="min-w-0 flex-1 space-y-1.5"><p className="flex items-center gap-2 text-lg font-semibold capitalize"><Icon size={19} />{label(r.request_type)}</p>
            <span className="pill capitalize">{late ? 'Overdue' : r.status}</span></div>
          {open && <p className="self-start text-xl font-bold tabular-nums text-(--tone)" title="Waiting time">{clock(secs)}</p>}
        </div>
        {!open && <p className="text-sm text-(--muted)">{utc(r.created_at).toLocaleString()}</p>}
        {manager && open
          ? <select aria-label="Assign to Captain" className="input" value={r.assigned_waiter_id ?? ''} onChange={e => act(r, 'assign', { waiter_id: +e.target.value })}>
              <option value="" disabled>Assign to Captain</option>{captains?.map(c => <option key={c.id} value={c.id}>{c.full_name}{c.is_available ? '' : ' (busy)'}</option>)}</select>
          : <p className="text-sm text-(--muted)">{r.assigned_waiter?.full_name || 'Not assigned'}</p>}
        {open && <div className="flex gap-2">
          {r.status === 'pending' ? <button className="btn flex-1" onClick={() => act(r, 'accept')}>Accept</button> : <button className="btn flex-1" onClick={() => act(r, 'complete')}>Complete</button>}
          {manager && <button className="btn red" onClick={() => confirm('Cancel this request?') && act(r, 'cancel')}>Cancel</button>}
        </div>}
      </article>
    })}</div></>
}

export function Dashboard() {
  const { admin, user, setUser, run } = useApp()
  const tables = useGet('/tables')
  const toggle = () => run(async () => setUser((await api.patch('/auth/me/availability', { is_available: !user.is_available })).data))
  return <>{admin ? <Overview /> : <div className="card flex items-center justify-between gap-3 !py-3"><span className="pill" style={{ '--tone': user.is_available ? 'var(--done)' : 'var(--wait)' }}>{user.is_available ? 'Available' : 'On break'}</span>
    <button className="btn ghost" onClick={toggle}>{user.is_available ? 'Take a break' : 'Resume'}</button></div>}
    <Calls />
    <Form button="Add request" fields={[['table_id', 'Table', opts(tables, 'table_number')], ['request_type', 'Request type', TYPES.map(t => [t, t])]]}
      onSave={v => v.table_id ? run(() => api.post('/waiter-requests', { ...v, table_id: +v.table_id })) : false} /></>
}
export const Requests = () => <Calls history />

export function Captains() {
  const c = useGet('/auth/waiters')
  return <Table title="Captain Management" head={['Name', 'Username', 'Status']} rows={c?.map(u => [u.full_name, u.username, <span className={u.is_available ? 'pill [--tone:var(--done)]' : 'pill'}>{u.is_available ? 'Available' : 'Busy'}</span>])} />
}
export function Staff() {
  const { run } = useApp()
  const users = useGet('/auth/users'), roles = useGet('/auth/roles')
  return <><Table title="Staff Management" head={['Name', 'Username', 'Role']} rows={users?.map(u => [u.full_name, u.username, <span className="capitalize">{label(u.role.name)}</span>])} />
    <Form button="Add staff" onSave={v => run(() => api.post('/auth/users', v))} fields={[['full_name', 'Full name', { required: true, minLength: 2 }], ['username', 'Username', { required: true, minLength: 3 }], ['password', 'Password (8+)', { required: true, type: 'password', minLength: 8 }], ['role_name', 'Role', (roles || []).map(r => [r.name, r.name])]]} /></>
}
const Del = ({ url, name }) => { const { run } = useApp(); return <button className="btn red" onClick={() => confirm(`Delete ${name}? This cannot be undone.`) && run(() => api.delete(url), 'Deleted')}>Delete</button> }

export function Tables() {
  const { run } = useApp()
  const t = useGet('/tables'), z = useGet('/zones')
  return <><Table title="Table Management" head={['Table', 'Seats', 'Zone', '']} rows={t?.map(x => [x.table_number, x.capacity,
    <select aria-label="Zone" className="input" value={x.zone_id ?? ''} onChange={e => run(() => api.patch(`/tables/${x.id}`, { zone_id: +e.target.value || null }))}><option value="">No zone</option>{z?.map(a => <option key={a.id} value={a.id}>{a.name}</option>)}</select>,
    <Del url={`/tables/${x.id}`} name={`${x.table_number} and its request history`} />])} />
    <Form button="Add table" initial={{ capacity: 4 }} fields={[['table_number', 'Table number', { required: true }], ['capacity', 'Seats', { type: 'number', min: 1, max: 30 }]]} onSave={v => run(() => api.post('/tables', v))} /></>
}
export function Zones() {
  const { admin, user, run } = useApp()
  const z = useGet('/zones')
  return <><Table title="Zones" head={['Zone', 'Tables', 'Captain', '']} rows={z?.map(x => [x.name, x.tables.map(t => t.table_number).join(', '), x.captain?.full_name || 'Free',
    <div className="flex gap-1">
      {!admin && !x.captain_id && <button className="btn ghost" onClick={() => run(() => api.post(`/zones/${x.id}/claim`), 'Zone claimed')}>Claim</button>}
      {x.captain_id && (admin || x.captain_id === user.id) && <button className="btn ghost" onClick={() => run(() => api.post(`/zones/${x.id}/release`), 'Zone released')}>Release</button>}
      {admin && <Del url={`/zones/${x.id}`} name={x.name} />}
    </div>])} />
    {admin && <Form button="Add zone" fields={[['name', 'Zone name', { required: true }]]} onSave={v => run(() => api.post('/zones', v))} />}</>
}
export function Devices() {
  const { run } = useApp()
  const d = useGet('/devices/admin'), t = useGet('/tables')
  return <><Table title="Device Management" head={['Device', 'Status', 'Table', '']} rows={d?.map(x => [x.label || x.device_uid, <span className={x.is_online ? 'pill [--tone:var(--done)]' : 'pill [--tone:var(--late)]'}>{x.is_online ? 'Online' : 'Offline'}</span>,
    <select aria-label="Table" className="input" value={x.table_id ?? ''} onChange={e => run(() => api.patch(`/devices/admin/${x.id}`, { label: x.label, table_id: +e.target.value || null }))}><option value="">Unassigned</option>{t?.map(a => <option key={a.id} value={a.id}>{a.table_number}</option>)}</select>,
    <Del url={`/devices/admin/${x.id}`} name={x.device_uid} />])} />
    <Form button="Add device" fields={[['device_uid', 'Device ID (MAC)', { required: true }], ['label', 'Label']]} onSave={v => run(() => api.post('/devices/admin', v))} /></>
}
export function Prefs() {
  const { run } = useApp()
  const s = useGet('/admin/settings')
  if (!s) return <p>Loading…</p>
  const num = (max) => ({ type: 'number', min: 0, max, required: true })
  return <><h1>Settings</h1><p className="text-sm">Restaurant name, overdue alert (seconds), break auto-release (minutes), release zones on logout.</p>
    <Form inline initial={s} button="Save settings" onSave={v => run(() => api.patch('/admin/settings', v))} fields={[['restaurant_name', 'Restaurant name', { required: true }], ['escalation_seconds', 'Overdue seconds', num(3600)], ['auto_release_break_minutes', 'Break minutes', num(240)], ['auto_release_zone_on_logout', 'Release zones', [[true, 'yes'], [false, 'no']]]]} /></>
}
