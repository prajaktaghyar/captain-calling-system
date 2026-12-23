import {useCallback,useEffect,useState} from 'react'

export const roleName=r=>({waiter:'Captain',captain:'Head captain',admin:'Admin'}[r]||r)

function useData(api,url,message){
  const [data,setData]=useState(null),[error,setError]=useState('')
  const fail=e=>setError(message(e))
  const load=useCallback(()=>api.get(url).then(r=>setData(r.data)).catch(fail),[url])
  useEffect(()=>{load()},[load])
  const run=async fn=>{setError('');try{await fn();await load();return true}catch(e){fail(e);return false}}
  return {data,error,run}
}
const Page=({title,error,data,children})=><section className="p-4"><h1 className="mb-4 text-2xl font-bold">{title}</h1>{error&&<p role="alert" className="mb-3 text-red-600">{error}</p>}{data?children():!error&&<p>Loading…</p>}</section>
const input='min-h-11 rounded-lg border px-3'
const card='flex flex-wrap items-center gap-2 rounded-xl bg-white p-3 shadow-sm'

export function Overview({api,message}){
  const q=useData(api,'/api/waiter-requests',message),s=useData(api,'/api/auth/users',message),t=useData(api,'/api/tables',message)
  return <Page title="Overview" error={q.error||s.error||t.error} data={q.data&&s.data&&t.data}>{()=>{
    const captains=s.data.filter(u=>u.role.name==='waiter'&&u.is_active),count=x=>q.data.filter(r=>r.status===x).length
    return <div className="grid grid-cols-2 gap-3 lg:grid-cols-3">{[['Tables',t.data.length],['Captains',captains.length],['Available captains',captains.filter(u=>u.is_available).length],['Pending requests',count('pending')],['Active requests',count('accepted')],['Completed requests',count('completed')]].map(([k,v])=><div key={k} className="rounded-xl bg-white p-4 shadow-sm"><p className="text-sm text-slate-500">{k}</p><b className="text-3xl">{v}</b></div>)}</div>}}</Page>
}

export function Staff({api,message}){
  const {data,error,run}=useData(api,'/api/auth/users',message)
  const add=async e=>{e.preventDefault();const f=e.target,body=Object.fromEntries(new FormData(f));body.email=body.email||null
    if(await run(()=>api.post('/api/auth/users',body)))f.reset()}
  const save=(u,change)=>run(()=>api.patch(`/api/auth/users/${u.id}`,{full_name:u.full_name,role_name:u.role.name,...change}))
  const roles=['waiter','captain','admin'].map(r=><option key={r} value={r}>{roleName(r)}</option>)
  return <Page title="Captains and staff" error={error} data={data}>{()=><>
    <form onSubmit={add} className={`${card} mb-4`}>
      <input className={input} name="full_name" placeholder="Full name" required minLength="2"/>
      <input className={input} name="username" placeholder="Username" required minLength="3" pattern="[a-zA-Z0-9_.\-]+"/>
      <input className={input} name="email" type="email" placeholder="Email (optional)"/>
      <input className={input} name="password" type="password" placeholder="Password (8+ characters)" required minLength="8"/>
      <select className={input} name="role_name">{roles}</select><button className="btn bg-accent">Add staff</button></form>
    <ul className="space-y-2">{data.map(u=><li key={u.id} className={card}>
      <div className="mr-auto"><b>{u.full_name}</b><p className="text-sm text-slate-500">{u.username}, {!u.is_active?'inactive':u.is_available?'available':'unavailable'}</p></div>
      <select aria-label="Role" className={input} value={u.role.name} onChange={e=>confirm(`Change role for ${u.full_name}?`)&&save(u,{role_name:e.target.value})}>{roles}</select>
      <button className="btn border" onClick={()=>{const n=prompt('Full name',u.full_name);if(n)save(u,{full_name:n})}}>Rename</button></li>)}</ul></>}</Page>
}

export function Tables({api,message}){
  const {data,error,run}=useData(api,'/api/tables',message)
  const add=async e=>{e.preventDefault();const f=e.target
    if(await run(()=>api.post('/api/tables',{table_number:f.table_number.value,capacity:+f.capacity.value})))f.reset()}
  return <Page title="Tables" error={error} data={data}>{()=><>
    <form onSubmit={add} className={`${card} mb-4`}><input className={input} name="table_number" placeholder="Table number" required/><input className={input} name="capacity" type="number" min="1" placeholder="Seats" required/><button className="btn bg-accent">Add table</button></form>
    {!data.length&&<p>No tables yet.</p>}
    <ul className="grid gap-2 sm:grid-cols-2">{data.map(t=><li key={t.id} className={card}><div className="mr-auto"><b>Table {t.table_number}</b><p className="text-sm text-slate-500">{t.capacity} seats, {t.status}</p></div>
      <button className="btn text-red-600" onClick={()=>confirm(`Delete table ${t.table_number}?`)&&run(()=>api.delete(`/api/tables/${t.id}`))}>Delete</button></li>)}</ul></>}</Page>
}
