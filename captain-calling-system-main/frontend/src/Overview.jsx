import { useEffect, useState } from 'react'
import { ResponsiveContainer, AreaChart, Area, XAxis, YAxis, Tooltip, CartesianGrid, PieChart, Pie, Cell, BarChart, Bar, Legend } from 'recharts'
import { PhoneCall, Clock, CheckCircle2, Users, Timer } from 'lucide-react'
import { api, label } from './api'
import { useApp } from './App'

const COLORS = ['var(--accent)', 'var(--busy)', 'var(--wait)', 'var(--late)', 'var(--done)', 'var(--muted)']
const utc = t => new Date(/Z|[+-]\d\d:\d\d$/.test(t) ? t : t + 'Z')
const count = (list, key) => list.reduce((m, r) => (m[key(r)] = (m[key(r)] || 0) + 1, m), {})
const Panel = ({ title, className = '', empty, children }) => <section className={`card min-w-0 ${className}`}><h2 className="mb-3">{title}</h2>
  {empty ? <p className="h-56 grid place-items-center text-sm text-(--muted)">No calls yet.</p> : <div className="h-56"><ResponsiveContainer>{children}</ResponsiveContainer></div>}</section>

export default function Overview() {
  const { tick, notify } = useApp()
  const [d, set] = useState(null)
  useEffect(() => {
    Promise.all(['/admin/stats', '/waiter-requests', '/auth/waiters'].map(u => api.get(u)))
      .then(([s, r, c]) => set({ s: s.data, r: r.data, c: c.data })).catch(e => notify(e.message))
  }, [tick])
  if (!d) return <p>Loading…</p>
  const days = [...Array(7)].map((_, i) => { const x = new Date(); x.setDate(x.getDate() - 6 + i); return x })
  const since = new Date(days[0]).setHours(0, 0, 0, 0)
  const week = d.r.filter(r => utc(r.created_at) >= since)
  const perDay = count(week, r => utc(r.created_at).toDateString())
  const trend = days.map(x => ({ day: x.toLocaleDateString([], { weekday: 'short' }), calls: perDay[x.toDateString()] || 0 }))
  const types = Object.entries(count(week, r => label(r.request_type))).map(([name, value]) => ({ name, value }))
  const tables = Object.entries(count(week, r => r.table.table_number)).map(([table, calls]) => ({ table, calls })).sort((a, b) => b.calls - a.calls).slice(0, 6)
  const waits = week.filter(r => r.accepted_at).map(r => (utc(r.accepted_at) - utc(r.created_at)) / 1000)
  const avg = waits.length ? Math.round(waits.reduce((a, b) => a + b, 0) / waits.length) : null
  const kpis = [['Pending', d.s.pending_requests, PhoneCall, 'wait'], ['Active', d.s.accepted_requests, Clock, 'busy'],
    ['Completed', d.s.completed_requests, CheckCircle2, 'done'], ['Captains free', `${d.c.filter(c => c.is_available).length} of ${d.c.length}`, Users, 'accent'],
    ['Avg. response, 7 days', avg === null ? '–' : avg < 60 ? `${avg}s` : `${Math.round(avg / 60)} min`, Timer, 'muted']]
  return <><h1>Overview</h1>
    <div className="grid grid-cols-2 xl:grid-cols-5 gap-4">{kpis.map(([name, v, Icon, tone]) => <div key={name} className="card flex items-center gap-3">
      <span className="p-2.5 rounded-xl" style={{ color: `var(--${tone})`, background: `color-mix(in srgb, var(--${tone}) 14%, transparent)` }}><Icon size={20} /></span><div><p className="text-2xl font-bold">{v}</p><p className="text-xs text-(--muted)">{name}</p></div></div>)}</div>
    <div className="grid gap-4 lg:grid-cols-3">
      <Panel title="Calls in the last 7 days" className="lg:col-span-2"><AreaChart data={trend}><CartesianGrid vertical={false} stroke="var(--line)" /><XAxis dataKey="day" axisLine={false} tickLine={false} /><YAxis width={28} allowDecimals={false} axisLine={false} tickLine={false} /><Tooltip /><Area isAnimationActive={false} dataKey="calls" type="monotone" stroke="var(--accent)" strokeWidth={3} fill="var(--accent)" fillOpacity={0.18} /></AreaChart></Panel>
      <Panel title="Request types" empty={!types.length}><PieChart><Pie isAnimationActive={false} data={types} dataKey="value" nameKey="name" innerRadius={55} outerRadius={85} paddingAngle={3} stroke="none">{types.map((t, i) => <Cell key={t.name} fill={COLORS[i % 6]} />)}</Pie><Tooltip /><Legend /></PieChart></Panel>
      <Panel title="Busiest tables" empty={!tables.length} className="lg:col-span-3"><BarChart data={tables}><XAxis dataKey="table" axisLine={false} tickLine={false} /><YAxis width={28} allowDecimals={false} axisLine={false} tickLine={false} /><Tooltip cursor={{ fill: 'var(--sunken)' }} /><Bar isAnimationActive={false} dataKey="calls" fill="var(--accent)" radius={[6, 6, 0, 0]} maxBarSize={48} /></BarChart></Panel>
    </div></>
}
