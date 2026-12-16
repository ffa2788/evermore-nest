import { useEffect, useMemo, useState } from 'react'
import * as api from './api'
import { buildName, code, nameOk, parseRatio, ratioStr, SIZES } from './naming'
import type { Lang } from './i18n'

const L = (lang: Lang, es: string, en: string) => (lang === 'en' ? en : es)
const f = (n: number | undefined | null, d = 2) => (n == null || isNaN(n) ? '—' : n.toLocaleString('en-US', { minimumFractionDigits: d, maximumFractionDigits: d }))
export const hn = (iso?: string | null) => {
  if (!iso) return '—'
  try { return new Date(iso).toLocaleString('es-HN', { timeZone: 'America/Tegucigalpa', year: 'numeric', month: '2-digit', day: '2-digit', hour: '2-digit', minute: '2-digit', hour12: false }) } catch { return iso }
}

// ------------------------------------------------------------------ sign-in
export function Login({ lang, onIn, mailOk }: { lang: Lang; onIn: (u: string) => void; mailOk: boolean }) {
  const [email, setEmail] = useState(() => localStorage.getItem('nest_email') || '')
  const [mode, setMode] = useState<'pw' | 'code'>('pw'); const [pw, setPw] = useState('')
  const [sent, setSent] = useState(false); const [codeV, setCode] = useState(''); const [err, setErr] = useState(''); const [busy, setBusy] = useState(false)
  const norm = email.trim().toLowerCase()
  const domainOk = /^[a-z0-9._%+\-]+@evermore\.hn$/.test(norm)
  const domErr = L(lang, 'Solo se permiten correos @evermore.hn.', 'Only @evermore.hn emails are allowed.')
  const pwLogin = async () => {
    setErr('')
    if (!domainOk) { setErr(domErr); return }
    setBusy(true)
    try { const d = await api.passwordLogin(norm, pw); localStorage.setItem('nest_email', norm); setPw(''); onIn(d.user) } catch (e: any) { setErr(e.message) } finally { setBusy(false) }
  }
  const send = async () => {
    setErr('')
    if (!domainOk) { setErr(domErr); return }
    setBusy(true)
    try { await api.requestLogin(norm); localStorage.setItem('nest_email', norm); setSent(true) } catch (e: any) { setErr(e.message) } finally { setBusy(false) }
  }
  const verify = async () => {
    setErr(''); setBusy(true)
    try { const d = await api.verifyLogin({ email: norm, code: codeV }); onIn(d.user) } catch (e: any) { setErr(e.message) } finally { setBusy(false) }
  }
  return <section className="card login">
    <h2>{L(lang, 'Iniciar sesión en NEST', 'Sign in to NEST')}</h2>
    <p className="muted">{L(lang, 'Acceso solo para personal de Evermore (@evermore.hn).', 'Evermore staff only (@evermore.hn).')}</p>
    {mode === 'pw' ? <form className="loginform" onSubmit={e => { e.preventDefault(); pwLogin() }}>
      <label className="field"><span>{L(lang, 'Correo', 'Email')}</span>
        <input type="email" name="email" autoComplete="username" placeholder="nombre@evermore.hn" value={email} onChange={e => setEmail(e.target.value)} /></label>
      <label className="field"><span>{L(lang, 'Contraseña', 'Password')}</span>
        <input type="password" name="password" autoComplete="current-password" value={pw} onChange={e => setPw(e.target.value)} /></label>
      <button type="submit" className="primary" disabled={busy || !norm || !pw}>{L(lang, 'Entrar', 'Sign in')}</button>
      <button type="button" className="linkbtn" onClick={() => { setMode('code'); setErr('') }}>{L(lang, 'Recibir código por correo', 'Get a code by email')}</button>
    </form> : <>
      {!mailOk && <div className="err">{L(lang, 'El envío de correo aún no está configurado en el servidor. Use su contraseña.', 'Email sending is not configured on the server yet. Use your password.')}</div>}
      {!sent ? <div className="loginrow">
        <input type="email" autoComplete="email" placeholder="nombre@evermore.hn" value={email} onChange={e => setEmail(e.target.value)} onKeyDown={e => e.key === 'Enter' && send()} />
        <button className="primary" disabled={busy || !norm || !mailOk} onClick={send}>{L(lang, 'Enviar enlace y código', 'Send link and code')}</button>
      </div> : <>
        <p>{L(lang, `Revise su correo ${norm}. Abra el enlace o escriba el código (vence en 15 minutos).`, `Check ${norm}. Open the link or type the code (expires in 15 minutes).`)}</p>
        <div className="loginrow">
          <input inputMode="numeric" autoComplete="one-time-code" maxLength={6} placeholder="123456" value={codeV} onChange={e => setCode(e.target.value.replace(/\D/g, ''))} onKeyDown={e => e.key === 'Enter' && codeV.length === 6 && verify()} className="code" />
          <button className="primary" disabled={busy || codeV.length !== 6} onClick={verify}>{L(lang, 'Entrar', 'Sign in')}</button>
          <button className="btn" onClick={() => { setSent(false); setCode('') }}>{L(lang, 'Cambiar correo', 'Change email')}</button>
        </div></>}
      <button type="button" className="linkbtn" onClick={() => { setMode('pw'); setSent(false); setErr('') }}>{L(lang, 'Entrar con contraseña', 'Sign in with password')}</button>
    </>}
    {err && <div className="err">{err}</div>}
  </section>
}

// ------------------------------------------------------------------ approve a result into the library
export function ApproveBox({ lang, jobId, marker, ratio, plies, widthIn, onDone }: { lang: Lang; jobId: string; marker: string; ratio?: Record<string, number>; plies?: number; widthIn: number; onDone?: () => void }) {
  const [open, setOpen] = useState(false)
  const [style, setStyle] = useState('EVM6210'); const [fabric, setFabric] = useState('CVC')
  const [rs, setRs] = useState(ratio ? ratioStr(ratio) : ''); const [T, setT] = useState(ratio ? String(Object.values(ratio).reduce((a, b) => a + b, 0)) : '')
  const [p, setP] = useState(String(plies || 200)); const [notes, setNotes] = useState(''); const [qc, setQc] = useState('')
  const [msg, setMsg] = useState(''); const [err, setErr] = useState(''); const [busy, setBusy] = useState(false)
  const preview = useMemo(() => {
    try { const r = parseRatio(rs, +T); if (!(+p > 0)) throw new Error(L(lang, 'capas inválidas', 'invalid plies')); return { name: buildName(style, fabric, widthIn, r, +p, 'N'), ok: true } }
    catch (e: any) { return { name: e.message, ok: false } }
  }, [rs, T, p, style, fabric, widthIn, lang])
  const go = async () => {
    setErr(''); setBusy(true)
    try { const d = await api.approve({ job_id: jobId, marker, style: code(style), fabric: code(fabric), ratio: code(rs), total: +T, plies: +p, width_in: widthIn, notes, qc_note: qc }); setMsg(d.name); onDone?.() }
    catch (e: any) { setErr(e.message) } finally { setBusy(false) }
  }
  if (msg) return <div className="approved-ok">✔ {L(lang, 'Guardado en Biblioteca de Aprobados:', 'Saved to the Approved library:')} <code>{msg}</code></div>
  if (!open) return <button className="btn approve" onClick={() => setOpen(true)}>✔ {L(lang, 'Aprobar y guardar en Biblioteca', 'Approve and save to Library')}</button>
  return <div className="approvebox">
    <div className="grid-settings">
      <label className="field"><span>{L(lang, 'Estilo', 'Style')}</span><input value={style} onChange={e => setStyle(e.target.value)} /></label>
      <label className="field"><span>{L(lang, 'Tela / programa', 'Fabric / program')}</span><input value={fabric} onChange={e => setFabric(e.target.value)} /></label>
      <label className="field"><span>{L(lang, 'Proporción (orden XS…6XL)', 'Ratio (XS…6XL order)')}</span><input value={rs} readOnly={!!ratio} placeholder="XS1S1M3L3XL32XL23XL1" onChange={e => setRs(e.target.value)} /></label>
      <label className="field"><span>{L(lang, 'T (prendas por capa)', 'T (garments per ply)')}</span><input type="number" value={T} readOnly={!!ratio} onChange={e => setT(e.target.value)} /></label>
      <label className="field"><span>{L(lang, 'P (capas)', 'P (plies)')}</span><input type="number" min={1} value={p} onChange={e => setP(e.target.value)} /></label>
      <label className="field"><span>{L(lang, 'Notas', 'Notes')}</span><input value={notes} onChange={e => setNotes(e.target.value)} /></label>
      <label className="field"><span>QC</span><input value={qc} onChange={e => setQc(e.target.value)} /></label>
    </div>
    <p className="small">{L(lang, 'Nombre (la versión vN la asigna el sistema):', 'Name (the system assigns vN):')} <code className={preview.ok ? 'nameok' : 'namebad'}>{preview.name}</code></p>
    <button className="primary" disabled={busy || !preview.ok} onClick={go}>{L(lang, 'Aprobar y guardar', 'Approve and save')}</button>
    <button className="btn" onClick={() => setOpen(false)}>{L(lang, 'Cancelar', 'Cancel')}</button>
    {err && <div className="err">{err}</div>}
  </div>
}

// ------------------------------------------------------------------ Biblioteca de Aprobados
const ST: Record<string, string> = { aprobado: 'ok', archivado: 'warn' }
export function ApprovedPage({ lang }: { lang: Lang }) {
  const [data, setData] = useState<any[] | null>(null); const [err, setErr] = useState(''); const [open, setOpen] = useState<number | null>(null)
  const load = () => api.listApproved().then(d => setData(d.markers)).catch(e => setErr(e.message))
  useEffect(() => { load() }, [])
  return <section className="card">
    <h2>{L(lang, 'Biblioteca de Aprobados', 'Approved Markers Library')}</h2>
    <p className="muted">{L(lang, 'Nombre canónico: ESTILO-TELA-W{ancho}-{proporción}-T{total por capa}-P{capas}-v{versión}. Las versiones nunca se sobrescriben; una versión cortada queda bloqueada para trazabilidad.', 'Canonical name: STYLE-FABRIC-W{width}-{ratio}-T{per ply}-P{plies}-v{version}. Versions are never overwritten; a cut version is locked for traceability.')}</p>
    {err && <div className="err">{err}</div>}
    {!data ? <p className="muted">…</p> : !data.length ? <p className="muted">{L(lang, 'Sin marcadores aprobados.', 'No approved markers.')}</p> :
      <div className="tablewrap"><table className="appr">
        <thead><tr><th>{L(lang, 'Marcador (versión vigente)', 'Marker (current version)')}</th><th>{L(lang, 'Estado', 'Status')}</th><th>{L(lang, 'Largo (pulg)', 'Length (in)')}</th><th>{L(lang, 'Eficiencia', 'Efficiency')}</th><th>{L(lang, 'Aprobado por', 'Approved by')}</th><th>{L(lang, 'Fecha (Honduras)', 'Date (Honduras)')}</th><th>QC / {L(lang, 'notas', 'notes')}</th><th>MPO #</th><th></th></tr></thead>
        <tbody>{data.map(m => { const v = m.current; return <>
          <tr key={m.id}>
            <td><code className={nameOk(v.name) ? 'nameok' : 'namebad'}>{v.name}</code><div className="muted small">{m.style} · {m.fabric} · {m.width_in}" · T{m.total} · {m.versions.length} {L(lang, 'versión(es)', 'version(s)')}</div></td>
            <td><span className={'tag ' + (ST[v.status] || '')}>{v.status}</span>{v.locked && <> <span className="tag lock">🔒 {L(lang, 'cortado', 'cut')}</span></>}</td>
            <td className="num">{f(v.length_in, 3)}</td>
            <td className="num">{f(v.eff_extracted_pct)}%<div className="muted small">TUKA {f(v.eff_tuka_pct)}%</div></td>
            <td>{v.approved_by}</td><td>{hn(v.approved_at)}</td>
            <td className="small">{v.qc_note}{v.notes ? <div className="muted">{v.notes}</div> : null}</td>
            <td className="mono small">{v.mpos?.length ? v.mpos.map((x: any) => x.mpo).join(', ') : '—'}</td>
            <td className="acts"><a className="btn" href={api.approvedFile(v.id, 'plt', '?action=print')} download={v.name + '.plt'}>⬇ {L(lang, 'Descargar / Imprimir (.plt)', 'Download / Print (.plt)')}</a>
              <a className="btn" href={api.approvedFile(v.id, 'dxf')} download={v.name + '.dxf'}>⬇ DXF</a>
              <button className="btn" onClick={() => setOpen(open === v.id ? null : v.id)}>{open === v.id ? L(lang, 'Cerrar historial', 'Close history') : L(lang, 'Historial', 'History')}</button></td>
          </tr>
          {open === v.id && <tr key={m.id + 'h'} className="hist"><td colSpan={9}><History lang={lang} vid={v.id} onChange={load} /></td></tr>}</> })}</tbody></table></div>}
  </section>
}

function History({ lang, vid, onChange }: { lang: Lang; vid: number; onChange: () => void }) {
  const [d, setD] = useState<any>(null); const [err, setErr] = useState(''); const [edit, setEdit] = useState<number | null>(null)
  const [notes, setNotes] = useState(''); const [qc, setQc] = useState('')
  const load = () => api.getVersion(vid).then(setD).catch(e => setErr(e.message))
  useEffect(() => { load() }, [vid])
  const act = async (p: Promise<any>) => { setErr(''); try { await p; await load(); onChange() } catch (e: any) { setErr(e.message) } }
  if (!d) return <p className="muted">…{err}</p>
  return <div className="history">
    {err && <div className="err">{err}</div>}
    {d.history.map((v: any) => <div key={v.id} className={'ver ' + (v.status === 'archivado' ? 'arch' : '')}>
      <div className="verhead"><code className={v.name_ok ? 'nameok' : 'namebad'}>{v.name}</code>
        <span className={'tag ' + (ST[v.status] || '')}>{v.status}</span>{v.locked && <span className="tag lock">🔒 {L(lang, 'cortado', 'cut')} {hn(v.cut_at)} · {v.cut_by}</span>}</div>
      <div className="small muted">v{v.version} · P{v.plies} · {f(v.length_in, 3)} in · {f(v.eff_extracted_pct)}% ({L(lang, 'base TUKA', 'TUKA basis')} {f(v.eff_tuka_pct)}%) · {L(lang, 'aprobado por', 'approved by')} {v.approved_by} · {hn(v.approved_at)} · {L(lang, 'origen', 'source')}: {v.source}</div>
      {(v.qc_note || v.notes) && <div className="small">QC: {v.qc_note || '—'} · {L(lang, 'Notas', 'Notes')}: {v.notes || '—'}</div>}
      {v.mpos?.length > 0 && <div className="small">MPO #: {v.mpos.map((c: any) => `${c.mpo} (${c.linked_by}, ${hn(c.linked_at)})`).join(' · ')}</div>}
      {v.cut_links?.length > 0 && <div className="small">{L(lang, 'Órdenes de corte', 'Cut tickets')}: {v.cut_links.map((c: any) => `${c.order_ref} (${c.linked_by}, ${hn(c.linked_at)})`).join(' · ')}</div>}
      <div className="dl">
        <a className="btn" href={api.approvedFile(v.id, 'plt', '?action=print')} download={v.name + '.plt'}>⬇ {L(lang, 'Descargar / Imprimir (.plt)', 'Download / Print (.plt)')}</a>
        <a className="btn" href={api.approvedFile(v.id, 'dxf')} download={v.name + '.dxf'}>⬇ DXF</a>
        {v.files?.svg && <a className="btn" href={api.approvedFile(v.id, 'svg')} download={v.name + '.svg'}>⬇ SVG</a>}
        {!v.locked && <button className="btn" onClick={() => { setEdit(edit === v.id ? null : v.id); setNotes(v.notes || ''); setQc(v.qc_note || '') }}>✎ {L(lang, 'Editar notas', 'Edit notes')}</button>}
        <button className="btn" onClick={() => { const p = prompt(L(lang, 'Capas (P) para la nueva versión:', 'Plies (P) for the new version:'), String(v.plies)); if (p && +p > 0) act(api.newVersion(v.id, { plies: +p })) }}>＋ {L(lang, 'Nueva versión', 'New version')}</button>
        {v.status === 'aprobado' ? <button className="btn" onClick={() => act(api.setStatus(v.id, 'archivado'))}>{L(lang, 'Archivar', 'Archive')}</button>
          : <button className="btn" onClick={() => act(api.setStatus(v.id, 'aprobado'))}>{L(lang, 'Restaurar (aprobado)', 'Restore (approved)')}</button>}
        <button className="btn" onClick={() => { const r = prompt(L(lang, 'MPO # (orden de producción) a vincular con esta versión:', 'MPO # (production order) to link to this version:')); if (r && r.trim()) act(api.linkMpo(v.id, r.trim())) }}>🔗 {L(lang, 'Vincular MPO #', 'Link MPO #')}</button>
        <button className="btn" onClick={() => { const r = prompt(L(lang, 'Número de orden / ticket de corte (bloquea esta versión):', 'Order / cut-ticket number (locks this version):')); if (r && r.trim()) act(api.markCut(v.id, { order_ref: r.trim() })) }}>✂ {v.locked ? L(lang, 'Vincular otra orden de corte', 'Link another cut ticket') : L(lang, 'Marcar como cortado / Vincular orden de corte', 'Mark as cut / Link cut ticket')}</button>
      </div>
      {edit === v.id && <div className="approvebox"><div className="grid-settings">
        <label className="field"><span>QC</span><input value={qc} onChange={e => setQc(e.target.value)} /></label>
        <label className="field"><span>{L(lang, 'Notas', 'Notes')}</span><input value={notes} onChange={e => setNotes(e.target.value)} /></label></div>
        <button className="primary" onClick={() => { act(api.updateVersion(v.id, { notes, qc_note: qc })); setEdit(null) }}>{L(lang, 'Guardar', 'Save')}</button></div>}
      {v.edits?.length > 0 && <details className="small"><summary>{L(lang, 'Cambios registrados', 'Recorded changes')} ({v.edits.length})</summary>
        <ul>{v.edits.map((e: any, i: number) => <li key={i}>{hn(e.ts)} · {e.email} · {e.action}: {Object.keys(e.after).filter(k => e.before[k] !== e.after[k]).map(k => `${k}: "${e.before[k] ?? ''}" → "${e.after[k] ?? ''}"`).join('; ')}</li>)}</ul></details>}
    </div>)}
  </div>
}

// ------------------------------------------------------------------ Registro de Actividad
const ACT_ES: Record<string, string> = {
  login_requested: 'solicitó acceso', login_success: 'inició sesión', login_failed: 'acceso fallido', logout: 'cerró sesión', download: 'descarga', print: 'imprimir (.plt)',
  upload_marker: 'subió marcador', run_demand_plan: 'plan de demanda', approve_marker: 'aprobó marcador', update_marker: 'modificó marcador', archive_marker: 'archivó', restore_marker: 'restauró',
  cut_marker: 'marcó cortado', link_cut_ticket: 'vinculó orden de corte',
  user_created: 'creó usuario', password_set: 'asignó contraseña', password_revealed: 'recuperó contraseña (admin)', user_disabled: 'desactivó usuario', user_enabled: 'activó usuario'
}
export function ActivityPage({ lang }: { lang: Lang }) {
  const [q, setQ] = useState<Record<string, string>>({ user: '', action: '', q: '' }); const [rows, setRows] = useState<any[] | null>(null); const [err, setErr] = useState('')
  const clean = () => Object.fromEntries(Object.entries(q).filter(([, v]) => v))
  const load = () => api.listAudit({ ...clean(), limit: '500' }).then(d => setRows(d.rows)).catch(e => setErr(e.message))
  useEffect(() => { const t = setTimeout(load, 250); return () => clearTimeout(t) }, [q.user, q.action, q.q])
  return <section className="card">
    <div className="h2row"><h2>{L(lang, 'Registro de Actividad', 'Activity Log')}</h2>
      <a className="btn" href={api.auditCsvUrl(clean())}>⬇ {L(lang, 'Exportar CSV', 'Export CSV')}</a></div>
    <p className="muted">{L(lang, 'Quién entró, quién descargó o imprimió qué, y quién modificó qué. Horas de Honduras (UTC-6).', 'Who signed in, who downloaded or printed what, and who changed what. Honduras time (UTC-6).')}</p>
    <div className="grid-settings">
      <label className="field"><span>{L(lang, 'Usuario', 'User')}</span><input placeholder="@evermore.hn" value={q.user} onChange={e => setQ({ ...q, user: e.target.value })} /></label>
      <label className="field"><span>{L(lang, 'Acción', 'Action')}</span><select value={q.action} onChange={e => setQ({ ...q, action: e.target.value })}><option value="">{L(lang, 'Todas', 'All')}</option>{Object.keys(ACT_ES).map(a => <option key={a} value={a}>{lang === 'en' ? a : ACT_ES[a]}</option>)}</select></label>
      <label className="field"><span>{L(lang, 'Buscar marcador / estilo / trabajo', 'Search marker / style / job')}</span><input placeholder="EVM6210…" value={q.q} onChange={e => setQ({ ...q, q: e.target.value })} /></label>
    </div>
    {err && <div className="err">{err}</div>}
    {!rows ? <p className="muted">…</p> : <div className="tablewrap"><table className="audit">
      <thead><tr><th>{L(lang, 'Fecha y hora (Honduras)', 'Date & time (Honduras)')}</th><th>{L(lang, 'Usuario', 'User')}</th><th>{L(lang, 'Acción', 'Action')}</th><th>{L(lang, 'Objetivo', 'Target')}</th><th>{L(lang, 'Detalles', 'Details')}</th><th>IP</th></tr></thead>
      <tbody>{rows.map(r => <tr key={r.id}><td className="mono">{r.ts_local}</td><td>{r.email}</td><td><span className={'tag act-' + r.action}>{lang === 'en' ? r.action : (ACT_ES[r.action] || r.action)}</span></td>
        <td className="mono small">{r.target}</td><td className="small">{summ(r.details)}</td><td className="mono small">{r.ip}</td></tr>)}</tbody></table>
      {!rows.length && <p className="muted">{L(lang, 'Sin registros.', 'No entries.')}</p>}</div>}
  </section>
}
function summ(d: any) {
  if (!d) return ''
  if (d.before && d.after) return Object.keys(d.after).filter(k => JSON.stringify(d.before[k]) !== JSON.stringify(d.after[k])).map(k => `${k}: ${JSON.stringify(d.before[k])} → ${JSON.stringify(d.after[k])}`).join('; ')
  return Object.entries(d).filter(([k]) => !['before', 'after'].includes(k)).map(([k, v]) => `${k}: ${typeof v === 'object' ? JSON.stringify(v) : v}`).join(' · ')
}
export { SIZES }
