export type Pc = { size: string; type: string; c: number[][] }
export type Run = { file: string; name: string; length_in: number; eff: number; eff_extracted?: number; tuka_plotted_length_in?: number; tuka_eff_extracted?: number; delta_vs_tuka_in?: number; delta_vs_tuka_pct?: number; start?: string; yd_per_garment: number; kg_per_garment_full: number; verified: boolean; run_seconds: number; seed: number; width_mm: number; length_mm: number; mtime: number; pieces?: Pc[] }
export type WidthData = { width_in: number; width_mm: number; tuka: { length_in: number; eff: number; yd_per_garment: number; length_mm: number; pieces: Pc[] }; engine_brief: { length_in: number; eff: number }; engine_best: Run; engine_runs: Run[] }
export type Demo = { style: string; ratio: Record<string, number>; garments: number; n_pieces: number; widths: Record<string, WidthData> }

let base: string | null = null
export type Auth = { required: boolean; mail_configured: boolean; user: string | null }
let auth: Auth | null = null
export const getAuth = () => auth
export const B = import.meta.env.BASE_URL  // '/nest/'
export async function resolveApi(): Promise<string | null> {
  let b = (import.meta.env.VITE_API_BASE as string | undefined) || B + 'api/engine'
  try { const r = await fetch(B + 'config.json', { cache: 'no-store' }); if (r.ok) { const j = await r.json(); if (j.apiBase) b = j.apiBase } } catch { /* none */ }
  b = b.replace(/\/$/, '')
  if (!b) return null
  try {
    const ctl = new AbortController(); const t = setTimeout(() => ctl.abort(), 4000)
    const r = await fetch(b + '/api/auth/me', { signal: ctl.signal, cache: 'no-store' }); clearTimeout(t)
    if (!r.ok) return null
    auth = await r.json()
    base = b; return b
  } catch { return null }
}
export const apiBase = () => base
// file links never depend on the health check: always same-origin through the Vercel proxy (or the configured base)
const eb = () => base || (B + 'api/engine')
export const fileUrl = (jid: string, p?: string, q = '') => (p && jid ? `${eb()}/files/${jid}/${p.split('/').pop()}${q}` : undefined)
export const viewUrl = (jid: string, p?: string) => fileUrl(jid, p, '?view=1')
export const printUrl = (jid: string, p?: string) => fileUrl(jid, p, '?action=print')
// ---- sign-in, audit log, approved library (all through the same-origin proxy; the session cookie rides along)
export class LoginRequired extends Error { constructor() { super('login_required') } }
async function j(path: string, body?: unknown) {
  const r = await fetch(eb() + path, body === undefined ? { cache: 'no-store' } : { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body), cache: 'no-store' })
  const d = await r.json().catch(() => ({}))
  if (r.status === 401 && d.error === 'login_required') { window.dispatchEvent(new Event('nest-login-required')); throw new LoginRequired() }
  if (!r.ok) throw new Error(d.detail || d.error || ('HTTP ' + r.status))
  return d
}
export const me = () => j('/api/auth/me') as Promise<Auth>
export const requestLogin = (email: string) => j('/api/auth/request', { email, origin: location.origin })
export const passwordLogin = (email: string, password: string) => j('/api/auth/password', { email, password })
export const verifyLogin = (b: { email?: string; code?: string; token?: string }) => j('/api/auth/verify', b)
export const logout = () => j('/api/auth/logout', {})
export const listApproved = () => j('/api/approved')
export const getVersion = (vid: number) => j(`/api/approved/version/${vid}`)
export const approve = (b: unknown) => j('/api/approved', b)
export const updateVersion = (vid: number, b: unknown) => j(`/api/approved/version/${vid}/update`, b)
export const newVersion = (vid: number, b: unknown) => j(`/api/approved/version/${vid}/new-version`, b)
export const setStatus = (vid: number, status: string) => j(`/api/approved/version/${vid}/status`, { status })
export const linkMpo = (vid: number, mpo: string) => j(`/api/approved/version/${vid}/mpo`, { mpo })
export const markCut = (vid: number, b: unknown) => j(`/api/approved/version/${vid}/cut`, b)
export const approvedFile = (vid: number, fmt: string, q = '') => `${eb()}/api/approved/version/${vid}/file/${fmt}${q}`
export const listAudit = (q: Record<string, string>) => j('/api/audit?' + new URLSearchParams(q).toString())
export const auditCsvUrl = (q: Record<string, string>) => `${eb()}/api/audit.csv?` + new URLSearchParams(q).toString()
export const demoJson = () => j('/api/demo/evm6210.json')
export async function postUpload(fd: FormData) { const r = await fetch(base + '/api/upload', { method: 'POST', body: fd }); if (!r.ok) { const tx = await r.text(); let m = tx; try { m = JSON.parse(tx).detail || tx } catch { } if (r.status === 401) window.dispatchEvent(new Event('nest-login-required')); throw new Error(m) } return (await r.json()).job as string }
export async function postDemand(body: unknown) { const r = await fetch(base + '/api/demand', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) }); if (!r.ok) { const tx = await r.text(); let m = tx; try { m = JSON.parse(tx).detail || tx } catch { } if (r.status === 401) window.dispatchEvent(new Event('nest-login-required')); throw new Error(m) } return (await r.json()).job as string }
export async function getJob(jid: string) { return j(`/api/jobs/${jid}`) }
export async function listJobs() { return j('/api/jobs') }
export async function poll(jid: string, onTick: (j: any) => void) {
  for (;;) { const j = await getJob(jid); onTick(j); if (j.status === 'done' || j.status === 'error') return j; await new Promise(r => setTimeout(r, 2500)) }
}
