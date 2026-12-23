import { useEffect, useMemo, useState } from 'react'
import { tr, type Lang } from './i18n'
import * as api from './api'
import type { Demo } from './api'
import Viewer, { Legend } from './Viewer'
import { Login, ApproveBox, ApprovedPage, ActivityPage } from './Platform'

const SIZES = ['XS', 'S', 'M', 'L', 'XL', '2XL', '3XL', '4XL', '5XL', '6XL']
const f = (n: number | undefined, d = 2) => (n == null || isNaN(n) ? '—' : n.toLocaleString('en-US', { minimumFractionDigits: d, maximumFractionDigits: d }))
type T = ReturnType<typeof tr>
const TABS = ['upload', 'demand', 'history', 'approved', 'activity'] as const
type Tab = typeof TABS[number]

export default function App() {
  const [lang, setLang] = useState<Lang>(() => (localStorage.getItem('lang') as Lang) || 'es')
  const [loginToken] = useState(() => { const m = location.hash.match(/login=([\w-]+)/); return m ? m[1] : '' })
  const [tab, setTab] = useState<Tab>(() => { const h = location.hash.replace('#', '') as Tab; return TABS.includes(h) ? h : 'upload' })
  const [live, setLive] = useState<string | null | undefined>(undefined)
  const [demo, setDemo] = useState<Demo | null>(null)
  const [auth, setAuth] = useState<api.Auth | null>(null)
  const [linkErr, setLinkErr] = useState('')
  const t = tr(lang)
  useEffect(() => { localStorage.setItem('lang', lang); document.documentElement.lang = lang }, [lang])
  useEffect(() => { if (auth) history.replaceState(null, '', location.pathname + '#' + tab) }, [tab, auth])
  useEffect(() => {
    api.resolveApi().then(async b => {
      setLive(b); let a = api.getAuth()
      if (b && loginToken) {
        try { const d = await api.verifyLogin({ token: loginToken }); a = { ...(a as api.Auth), user: d.user } } catch (e: any) { setLinkErr(String(e.message || e)) }
      }
      setAuth(a)
    })
    const onReq = () => setAuth(a => ({ ...(a || { mail_configured: false }), required: true, user: null } as api.Auth))
    window.addEventListener('nest-login-required', onReq); return () => window.removeEventListener('nest-login-required', onReq)
  }, [])
  const [wantLogin, setWantLogin] = useState(false)
  const signedIn = !!auth && (!auth.required || !!auth.user) && !(wantLogin && !auth.user)
  useEffect(() => { if (live && signedIn) api.demoJson().then(setDemo).catch(() => {}) }, [live, signedIn])
  const out = async () => { try { await api.logout() } catch { /* */ } setAuth(a => a && { ...a, user: null }); setDemo(null) }
  return (
    <div className="app">
      <header>
        <div className="brandrow">
          <div className="logo" aria-hidden><span /><span /><span /></div>
          <div><div className="brand">{t('brand')} <span className="brandco">· {t('company')}</span></div><div className="sub">{t('sub')}</div></div>
          <div className="spacer" />
          {live && auth && !auth.user && !auth.required && !wantLogin && <div className="userbox"><button onClick={() => setWantLogin(true)}>{lang === 'en' ? 'Sign in' : 'Iniciar sesión'}</button></div>}
          {auth?.user && <div className="userbox"><span>{auth.user}</span><button onClick={out}>{lang === 'en' ? 'Sign out' : 'Cerrar sesión'}</button></div>}
          <div className="langs">
            <button className={lang === 'es' ? 'on' : ''} onClick={() => setLang('es')}>ES</button>
            <button className={lang === 'en' ? 'on' : ''} onClick={() => setLang('en')}>EN</button>
          </div>
        </div>
        {signedIn && <nav>
          {TABS.map((k, i) => (
            <button key={k} className={tab === k ? 'on' : ''} onClick={() => setTab(k)}>
              <b>{i + 1}</b> {k === 'approved' ? (lang === 'en' ? 'Approved' : 'Aprobados') : k === 'activity' ? (lang === 'en' ? 'Activity' : 'Actividad') : t(k === 'upload' ? 'tabUpload' : k === 'demand' ? 'tabDemand' : 'tabHistory')}
            </button>))}
        </nav>}
      </header>
      {live === null && <div className="banner demo">⚠ {t('demoBanner')}</div>}
      {live && signedIn && <div className="banner live">● {t('liveBanner')}</div>}
      <main>
        {linkErr && <div className="err">{linkErr}</div>}
        {live && auth && !signedIn && <Login lang={lang} mailOk={auth.mail_configured} onIn={u => { setAuth(a => a && { ...a, user: u }); setLinkErr(''); setWantLogin(false) }} />}
        {live && auth && !auth.user && !auth.required && wantLogin && <div className="center"><button className="linkbtn" onClick={() => setWantLogin(false)}>{lang === 'en' ? '← Continue without signing in' : '← Continuar sin iniciar sesión'}</button></div>}
        {signedIn && <>
          {tab === 'upload' && <UploadPage t={t} live={!!live} demo={demo} lang={lang} />}
          {tab === 'demand' && <DemandPage t={t} live={!!live} demo={demo} lang={lang} />}
          {tab === 'history' && <HistoryPage t={t} live={!!live} demo={demo} lang={lang} />}
          {tab === 'approved' && <ApprovedPage lang={lang} />}
          {tab === 'activity' && <ActivityPage lang={lang} />}
        </>}
      </main>
      <footer>{t('footer')}<br />© Evermore Manufacturing Services · Honduras</footer>
    </div>)
}

function Stat({ k, v, cls }: { k: string; v: string; cls?: string }) { return <div className={'stat ' + (cls || '')}><div className="k">{k}</div><div className="v">{v}</div></div> }

function Field({ label, children, hint }: { label: string; children: React.ReactNode; hint?: string }) {
  return <label className="field"><span>{label}</span>{children}{hint && <small>{hint}</small>}</label>
}

function Settings({ t, s, set, full = true, noSeconds = false }: { t: T; s: any; set: (k: string, v: any) => void; full?: boolean; noSeconds?: boolean }) {
  return <div className="grid-settings">
    <Field label={t('width')} hint={full ? undefined : t('widthAuto')}><input type="number" step="0.25" value={s.width_in} onChange={e => set('width_in', e.target.value)} /></Field>
    <Field label={t('fullWidth')}><input type="number" step="0.25" value={s.full_width_in} onChange={e => set('full_width_in', e.target.value)} /></Field>
    <Field label={t('gsm')}><input type="number" value={s.gsm} onChange={e => set('gsm', e.target.value)} /></Field>
    <Field label={t('rotation')}><select value={s.rotation} onChange={e => set('rotation', e.target.value)}><option value="0,180">{t('rot180')}</option><option value="0">{t('rot0')}</option></select></Field>
    <Field label={t('tilt') + ' ⓘ'} hint={t('tiltHelp')}><select title={t('tiltHelp')} value={s.tilt_deg} onChange={e => set('tilt_deg', e.target.value)}><option value="0">{t('tiltOff')}</option><option value="1">±1°</option><option value="2">±2°</option></select></Field>
    <Field label={t('gap')}><input type="number" step="0.5" value={s.gap_mm} onChange={e => set('gap_mm', e.target.value)} /></Field>
    {!noSeconds && <Field label={t('seconds')}><input type="number" step="30" value={s.seconds} onChange={e => set('seconds', e.target.value)} /></Field>}
  </div>
}

// plain same-origin <a href download="name">: no blobs, no popups, no JS
const dlName = (u: string) => { const m = u.match(/\/files\/([\w-]+)\/([^/?#]+)(\?.*)?$/); return m ? `NEST_${m[1]}_${m[2]}` : (u.split('?')[0].split('/').pop() || 'nest') }
function DL({ href, label, prefix }: { href?: string; label: string; prefix?: string }) {
  if (!href) return null
  return <a className="btn" href={href} download={dlName(href)} rel="noopener">⬇ {prefix ? prefix + ' · ' : ''}{label}</a>
}
// .plt = "Descargar / Imprimir" (logged as print); every download goes through the engine and is logged with the user
function Downloads({ t, plt, dxf, pdf, prefix }: { t: T; plt?: string; dxf?: string; pdf?: string; prefix?: string }) {
  const pr = plt ? plt + (plt.includes('?') ? '&' : '?') + 'action=print' : undefined
  return <div className="dl"><DL href={pr} label={t('dlPrint')} prefix={prefix} /><DL href={dxf} label={t('dlDxf')} prefix={prefix} /><DL href={pdf} label={t('dlPdf')} prefix={prefix} /></div>
}
// demo files = the seeded versions in the Approved library (downloads logged, names canonical)
function DemoFiles({ t, first }: { t: T; first: string }) {
  const [ms, setMs] = useState<any[]>([])
  useEffect(() => { api.listApproved().then(d => setMs(d.markers)).catch(() => {}) }, [])
  const pick = (w: string) => ms.find(m => m.style === 'EVM6210' && String(m.width_in) === w && m.ratio_str === 'XS1S1M3L3XL32XL23XL1')?.current
  const ws = [first, ...['72', '70'].filter(x => x !== first)]
  return <>{ws.map(w => { const v = pick(w); return v ? <div key={w} className="dl"><a className="btn" href={api.approvedFile(v.id, 'plt', '?action=print')} download={v.name + '.plt'}>⬇ {w}" · {t('dlPrint')}</a><a className="btn" href={api.approvedFile(v.id, 'dxf')} download={v.name + '.dxf'}>⬇ {w}" · {t('dlDxf')}</a><span className="muted small mono">{v.name}</span></div> : null })}</>
}

function UploadPage({ t, live, demo, lang }: { t: T; live: boolean; demo: Demo | null; lang: Lang }) {
  const [file, setFile] = useState<File | null>(null)
  const [s, setS] = useState<any>({ width_in: '', full_width_in: '', gsm: 145, rotation: '0,180', tilt_deg: '0', gap_mm: 0, seconds: 120 })
  const [job, setJob] = useState<any>(null); const [err, setErr] = useState('')
  const [w, setW] = useState('72')
  const set = (k: string, v: any) => setS((o: any) => ({ ...o, [k]: v }))
  const run = async () => {
    if (!file) return; setErr('')
    try {
      const fd = new FormData(); fd.append('file', file)
      Object.entries(s).forEach(([k, v]) => fd.append(k, String(v === '' ? 0 : v)))
      const jid = await api.postUpload(fd); await api.poll(jid, setJob)
    } catch (e: any) { setErr(String(e.message || e)) }
  }
  return <>
    <section className="card">
      <h2>{t('uploadTitle')}</h2><p className="muted">{t('uploadHelp')}</p>
      <div className="uprow">
        <label className="filebtn">📄 {t('chooseFile')}<input type="file" accept=".plt,.hpgl,.hpg,.spl,.dxf" onChange={e => setFile(e.target.files?.[0] || null)} /></label>
        <span className="fname">{file ? `${file.name} · ${(file.size / 1024).toFixed(0)} KB` : t('noFile')}</span>
      </div>
      <Settings t={t} s={s} set={set} full={false} />
      <button className="primary" disabled={!live || !file || job?.status === 'running' || job?.status === 'queued'} onClick={run} title={live ? '' : t('needEngine')}>
        {job && (job.status === 'running' || job.status === 'queued') ? t('nestorRunning') : t('optimize')}
      </button>
      {!live && <span className="muted small"> {t('needEngine')}</span>}
      {err && <div className="err">{err}</div>}
      {job && <JobLog t={t} job={job} />}
    </section>
    {job?.status === 'done' && <LiveUploadResult t={t} job={job} lang={lang} />}
    {demo && <section className="card">
      <div className="h2row"><h2>{t('demoExample')}</h2>
        <div className="seg">{['72', '70'].map(x => <button key={x} className={w === x ? 'on' : ''} onClick={() => setW(x)}>{x}"</button>)}</div></div>
      <p className="muted">{demo.style} · {t('styleRatio')}: {Object.entries(demo.ratio).map(([k, v]) => `${k}${v}`).join(' ')} · {demo.garments} {t('garments').toLowerCase()} · {demo.n_pieces} {t('pieces')}</p>
      <DemoCompare t={t} demo={demo} w={w} />
    </section>}
    {demo && <section className="card"><h2>{t('compare7072')}</h2><Compare7072 t={t} demo={demo} /></section>}
  </>
}

function JobLog({ t, job }: { t: T; job: any }) {
  return <details className="log" open={job.status !== 'done'}><summary>{t(job.status === 'done' ? 'nestorDone' : job.status === 'error' ? 'nestorErr' : job.status === 'queued' ? 'nestorQueued' : 'nestorRunning')} · {t('log')}</summary>
    <pre>{(job.log || []).join('\n')}{job.error ? '\n' + job.error : ''}</pre></details>
}

function LiveUploadResult({ t, job, lang }: { t: T; job: any; lang: Lang }) {
  const r = job.result, m = r.manual, o = r.optimized, jid = job.id
  return <section className="card">
    <div className="cmp">
      <div><h3>{t('current')}</h3>
        <div className="stats"><Stat k={t('widthIn')} v={f(m.width_mm / 25.4, 2)} /><Stat k={t('lengthIn')} v={f(m.length_in, 2)} /><Stat k={t('eff')} v={f(m.efficiency * 100) + '%'} /></div>
        <Viewer widthMm={m.width_mm} lengthMm={m.length_mm} img={api.viewUrl(jid, 'manual.png')} /></div>
      <div><h3>{t('optimized')}</h3>
        <div className="stats"><Stat k={t('widthIn')} v={f(o.width_mm / 25.4, 2)} /><Stat k={t('lengthIn')} v={f(o.length_in, 2)} /><Stat k={t('eff')} v={f(o.efficiency * 100) + '%'} cls="hi" /><Stat k={t('tilt')} v={o.tilt_deg ? `±${o.tilt_deg}°` : t('tiltOff')} /></div>
        <p className="muted small">{o.start === 'warm' ? t('startWarm') : o.start === 'cold' ? t('startCold') : ''}{o.tilt_deg ? ` · ${t('tiltMax')} ${f(o.tilt_max_abs_deg, 1)}° · ${o.tilted_pieces} ${t('tiltedPieces')}` : ''}</p>
        <Viewer widthMm={o.width_mm} lengthMm={o.length_mm} img={api.viewUrl(jid, r.files?.svg)} /></div>
    </div>
    <Saved t={t} pct={r.fabric_saved_pct} />
    <Downloads t={t} plt={api.fileUrl(jid, r.files?.plt)} dxf={api.fileUrl(jid, r.files?.dxf)} pdf={api.fileUrl(jid, 'comparison.pdf')} />
    {r.best !== 'uploaded' && o.verified && <ApproveBox lang={lang} jobId={jid} marker="optimized" widthIn={Math.round(o.width_mm / 25.4 * 100) / 100} plies={200} />}
  </section>
}

function Saved({ t, pct }: { t: T; pct: number }) {
  if (!(pct > 0)) return <><div className="saved neu"><span>{t('saved')}</span><b>0.00%</b><em>{t('noImprove')}</em></div>
    <div className="nestor"><span className="nb">NESTOR</span>{t('nestorNoImprove')}</div></>
  return <><div className="saved pos"><span>{t('saved')}</span><b>+{f(pct)}%</b></div>
    <div className="nestor"><span className="nb">NESTOR</span>{t('nestorBetter').replace('{p}', f(pct))}</div></>
}

function DemoCompare({ t, demo, w }: { t: T; demo: Demo; w: string }) {
  const d = demo.widths[w], e = d.engine_best
  const saved = e.delta_vs_tuka_pct != null ? -e.delta_vs_tuka_pct : (d.tuka.length_in - e.length_in) / d.tuka.length_in * 100
  const sizes = Object.keys(demo.ratio)
  return <>
    <div className="cmp">
      <div><h3>{t('current')} · <span className="tag">{t('benchmark')}</span></h3>
        <div className="stats"><Stat k={t('widthIn')} v={w + '.00'} /><Stat k={t('lengthIn')} v={f(d.tuka.length_in, 3)} /><Stat k={t('eff')} v={f(d.tuka.eff) + '%'} cls="hi" /><Stat k={t('ydGarment')} v={f(d.tuka.yd_per_garment, 4)} /></div>
        <Viewer widthMm={d.width_mm} lengthMm={d.tuka.length_mm} pieces={d.tuka.pieces} label={t('tukaLayout')} /></div>
      <div><h3>{t('optimized')} · <span className="tag ok">{t('verified')}</span></h3>
        <div className="stats"><Stat k={t('widthIn')} v={w + '.00'} /><Stat k={t('lengthIn')} v={f(e.length_in, 3)} /><Stat k={t('eff')} v={f(e.eff) + '%'} cls="hi" /><Stat k={t('ydGarment')} v={f(e.yd_per_garment, 4)} /></div>
        <Viewer widthMm={e.width_mm} lengthMm={e.length_mm} pieces={e.pieces} label={`${t('engineLayout')} · ${e.verified ? t('verified') : ''}`} /></div>
    </div>
    <Legend sizes={sizes} />
    <Saved t={t} pct={saved} />
    <p className="muted small">{t('bestNote').replace('{s}', f(e.run_seconds, 0)).replace('{a}', f(e.eff_extracted)).replace('{b}', f(e.tuka_eff_extracted)).replace('{L}', f(e.tuka_plotted_length_in, 3))} {t('diffLen')}: {f(e.delta_vs_tuka_in, 3)}" · {e.name}</p>
    <DemoFiles t={t} first={String(w)} />
    <p className="muted small">{t('zoomHelp')}</p>
  </>
}

function Compare7072({ t, demo }: { t: T; demo: Demo }) {
  const rows = ['70', '72'].map(w => ({ w, d: demo.widths[w] }))
  const a70 = 70 * demo.widths['70'].tuka.length_in, a72 = 72 * demo.widths['72'].tuka.length_in, dd = (a72 - a70) / a70 * 100
  return <><div className="nestor"><span className="nb">NESTOR</span>{t('nestor7072').replace('{d}', f(Math.abs(dd))).replace('{dir}', dd > 0 ? t('more') : t('less'))}</div><div className="tablewrap"><table>
    <thead><tr><th></th><th>{t('widthIn')}</th><th>{t('lengthIn')}</th><th>{t('eff')}</th><th>{t('ydGarment')}</th></tr></thead>
    <tbody>
      {rows.map(({ w, d }) => <tr key={'t' + w}><td>{t('benchmark')}</td><td>{w}"</td><td>{f(d.tuka.length_in, 3)}</td><td>{f(d.tuka.eff)}%</td><td>{f(d.tuka.yd_per_garment, 4)}</td></tr>)}
      {rows.map(({ w, d }) => <tr key={'e' + w} className="engrow"><td>{t('engine')} <span className="tag ok">{t('verified')}</span></td><td>{w}"</td><td>{f(d.engine_best.length_in, 3)}</td><td>{f(d.engine_best.eff)}%</td><td>{f(d.engine_best.yd_per_garment, 4)}</td></tr>)}
    </tbody></table></div></>
}

function DemandPage({ t, live, demo, lang }: { t: T; live: boolean; demo: Demo | null; lang: Lang }) {
  const [q, setQ] = useState<Record<string, number>>({ XS: 200, S: 600, M: 1800, L: 1800, XL: 1500, '2XL': 800, '3XL': 300, '4XL': 0, '5XL': 0, '6XL': 0 })
  const [s, setS] = useState<any>({ width_in: 72, full_width_in: 74, gsm: 145, rotation: '0,180', tilt_deg: '0', gap_mm: 0, seconds: 180, table_m: 24, marker_max_m: 11, pmax: 225, budget_s: 600, over_pct: 2, pieces: 'real' })
  const [job, setJob] = useState<any>(null); const [err, setErr] = useState('')
  const [mpo, setMpo] = useState(''); const mpoT = mpo.trim().replace(/\s+/g, ' ')
  const set = (k: string, v: any) => setS((o: any) => ({ ...o, [k]: v }))
  const total = useMemo(() => Object.values(q).reduce((a, b) => a + (+b || 0), 0), [q])
  const run = async () => {
    setErr('')
    if (!mpoT) { setErr(lang === 'es' ? 'Indique el MPO # (orden de producción) antes de calcular.' : 'Enter the MPO # (production order) first.'); return }
    try { const jid = await api.postDemand({ ...s, mpo: mpoT, tilt_deg: +s.tilt_deg, table_m: +s.table_m, marker_max_m: +s.marker_max_m, pmax: +s.pmax, budget_s: +s.budget_s, over_pct: +s.over_pct, demand: q }); await api.poll(jid, setJob) } catch (e: any) { setErr(String(e.message || e)) }
  }
  return <>
    <section className="card">
      <h2>{t('demandTitle')}</h2><p className="muted">{t('demandHelp')}</p>
      <div className="mporow"><label className="field mpo"><span>MPO # <b className="req">*</b></span>
        <input required maxLength={40} placeholder={lang === 'es' ? 'Orden de producción, ej. MPO-12345' : 'Production order, e.g. MPO-12345'} value={mpo} onChange={e => setMpo(e.target.value)} className={mpoT ? '' : 'needs'} /></label>
        <span className="muted small">{lang === 'es' ? 'Obligatorio. Queda guardado con el trabajo, en el registro de actividad y en los archivos DXF/PDF para verificarlo.' : 'Required. Saved with the job, in the activity log and in the DXF/PDF files for verification.'}</span></div>
      <div className="demandgrid">
        <table className="qty"><thead><tr><th>{t('size')}</th>{SIZES.map(z => <th key={z}>{z}</th>)}<th>{t('total')}</th></tr></thead>
          <tbody><tr><td>{t('qty')}</td>{SIZES.map(z => <td key={z}><input type="number" min={0} step={50} value={q[z]} onChange={e => setQ({ ...q, [z]: Math.max(0, +e.target.value) })} /></td>)}<td className="tot">{total.toLocaleString()}</td></tr></tbody></table>
      </div>
      <Settings t={t} s={s} set={set} noSeconds />
      <div className="grid-settings">
        <Field label={t('budget')} hint={t('budgetHelp')}><input type="number" step="30" value={s.budget_s} onChange={e => set('budget_s', e.target.value)} /></Field>
        <Field label={t('overPct')} hint={t('overPctHelp')}><input type="number" step="0.5" min="0" value={s.over_pct} onChange={e => set('over_pct', e.target.value)} /></Field>
        <Field label={t('tableLen')} hint={t('tableLenHelp')}><input type="number" step="0.5" value={s.table_m} onChange={e => set('table_m', e.target.value)} /></Field>
        <Field label={t('markerMax')} hint={t('markerMaxHelp')}><input type="number" step="0.5" value={s.marker_max_m} onChange={e => set('marker_max_m', e.target.value)} /></Field>
        <Field label={t('maxPlies')} hint={t('maxPliesHelp')}><input type="number" value={s.pmax} onChange={e => set('pmax', e.target.value)} /></Field>
        <Field label={t('pieceSet')}><select value={s.pieces} onChange={e => set('pieces', e.target.value)}><option value="real">{t('realPieces')}</option><option value="drafted">{t('draftedPieces')}</option></select></Field>
      </div>
      <button className="primary" disabled={!live || total === 0 || !mpoT || job?.status === 'running' || job?.status === 'queued'} onClick={run}>{job && (job.status === 'running' || job.status === 'queued') ? t('nestorRunning') : t('plan')}</button>
      {!live && <span className="muted small"> {t('needEngine')}</span>}
      {err && <div className="err">{err}</div>}
      {job && <JobLog t={t} job={job} />}
    </section>
    {job?.status === 'done' && <LivePlan t={t} job={job} lang={lang} />}
    {!live && demo && <DemoPlan t={t} demo={demo} />}
  </>
}

function PlanTable({ t, rows, totals }: { t: T; rows: any[]; totals: any }) {
  return <div className="tablewrap"><table>
    <thead><tr><th>{t('marker')}</th><th>{t('ratio')}</th><th>{t('plies')}</th><th>{t('spreads')}</th><th>{t('lengthM')}</th><th>{t('eff')}</th><th>{t('yards')}</th><th>{t('kg')}</th><th>{t('garments')}</th></tr></thead>
    <tbody>{rows.map((r, i) => <tr key={i}><td><b>{r.marker}</b>{r.tag && <> <span className="tag warn">{r.tag}</span></>}</td><td>{r.ratio}</td><td>{r.plies ?? '—'}</td><td>{r.spreads ?? '—'}</td><td>{f(r.length_m, 3)}</td><td>{f(r.eff)}%</td><td>{f(r.yards, 2)}</td><td>{r.kg == null ? '—' : f(r.kg, 2)}</td><td>{r.garments}</td></tr>)}</tbody>
    {totals && <tfoot><tr><td colSpan={4}>{t('total')}</td><td>{f(totals.m, 2)}</td><td>{f(totals.eff)}%</td><td>{f(totals.yd, 2)}</td><td>{totals.kg == null ? '—' : f(totals.kg, 2)}</td><td>{totals.g}</td></tr>
      <tr><td colSpan={9} className="kgg">{t('kgGarment')}: <b>{totals.kgg == null ? '—' : f(totals.kgg, 4)}</b> · {t('ydGarment')}: <b>{f(totals.yd / totals.g, 4)}</b></td></tr></tfoot>}
  </table></div>
}

function LivePlan({ t, job, lang }: { t: T; job: any; lang: Lang }) {
  const r = job.result, jid = job.id
  const rows = r.markers.map((m: any) => ({ marker: m.marker, tag: m.tilt_deg ? `${t('tiltMax')} ${f(m.tilt_max_abs_deg, 1)}°` : (m.start && m.start !== 'cold' ? (m.start === 'library' ? t('fromLibrary') : t('fromNear')) : undefined), ratio: m.ratio, plies: m.plies_total, spreads: Array.isArray(m.lays) ? m.lays.join('+') : '—', length_m: m.length_m, eff: m.efficiency_pct, yards: m.fabric_yd, kg: m.fabric_kg_full, garments: m.garments }))
  const T = r.totals
  const mpo = r.mpo || job.params?.mpo
  return <section className="card"><h2>{t('cutPlan')}{mpo && <span className="mpotag">MPO # {mpo}</span>}</h2>
    <div className="nestor"><span className="nb">NESTOR</span>{t('nestorPlan').replace('{m}', String(r.markers.length)).replace('{e}', f(T.weighted_efficiency_pct)).replace('{k}', f(T.kg_per_garment, 4))}</div>
    <div className="stats"><Stat k={t('garments')} v={T.garments.toLocaleString()} /><Stat k={t('weightedEff')} v={f(T.weighted_efficiency_pct) + '%'} cls="hi" /><Stat k={t('yards')} v={f(T.fabric_yd, 1)} /><Stat k={t('kg')} v={f(T.fabric_kg_full, 1)} /><Stat k={t('kgGarment')} v={f(T.kg_per_garment, 4)} /></div>
    <PlanTable t={t} rows={rows} totals={{ m: T.fabric_m, eff: T.weighted_efficiency_pct, yd: T.fabric_yd, kg: T.fabric_kg_full, g: T.garments, kgg: T.kg_per_garment }} />
    {r.markers.map((m: any) => <div key={m.marker} className="mk"><h3>{m.marker} · {m.ratio} · {f(m.efficiency_pct)}%</h3>
      <Viewer widthMm={r.settings.width_in * 25.4} lengthMm={m.length_m * 1000} img={api.viewUrl(jid, m.files?.svg)} height={180} />
      <Downloads t={t} plt={api.fileUrl(jid, m.files?.plt)} dxf={api.fileUrl(jid, m.files?.dxf)} pdf={api.fileUrl(jid, 'cut_plan.pdf')} />
      {m.verified && <ApproveBox lang={lang} jobId={jid} marker={m.marker} widthIn={r.settings.width_in} plies={m.plies_total}
        ratio={Object.fromEntries(String(m.ratio).split(' ').map((kv: string) => [kv.split(':')[0], +kv.split(':')[1]]))} />}</div>)}
  </section>
}

function DemoPlan({ t, demo }: { t: T; demo: Demo }) {
  const ratio = Object.entries(demo.ratio).map(([k, v]) => `${k}:${v}`).join(' ')
  return <section className="card"><h2>{t('cutPlan')} · <span className="tag warn">Demo</span></h2>
    <p className="muted">{t('demoDemandNote')}</p>
    {['72', '70'].map(w => { const d = demo.widths[w], e = d.engine_best
      const kg = (len_in: number) => len_in * 0.0254 * (+w + 2) * 0.0254 * 0.145
      const rows = [
        { marker: `TUKAmark ${w}"`, ratio, plies: 1, spreads: '1', length_m: d.tuka.length_in * 0.0254, eff: d.tuka.eff, yards: d.tuka.length_in / 36, kg: kg(d.tuka.length_in), garments: demo.garments },
        { marker: `${t('engine')} ${w}"`, ratio, plies: 1, spreads: '1', length_m: e.length_in * 0.0254, eff: e.eff, yards: e.length_in / 36, kg: kg(e.length_in), garments: demo.garments }]
      return <div key={w} className="mk"><h3>{w}" · {t('styleRatio')}: {ratio}</h3>
        <PlanTable t={t} rows={rows} totals={null} />
        <p className="muted small">{t('kgNote').replace('{w}', String(+w + 2))} · {t('kgGarment')}: TUKAmark {f(kg(d.tuka.length_in) / demo.garments, 4)} · {t('engine')} {f(kg(e.length_in) / demo.garments, 4)}</p>
        <div className="cmp"><Viewer widthMm={d.width_mm} lengthMm={d.tuka.length_mm} pieces={d.tuka.pieces} height={170} label={t('tukaLayout')} />
          <Viewer widthMm={e.width_mm} lengthMm={e.length_mm} pieces={e.pieces} height={170} label={t('engineLayout')} /></div>
        <Downloads t={t} plt={`${api.B}demo/EVM6210_${w}in_NESTOR_BEST.plt`} dxf={`${api.B}demo/EVM6210_${w}in_NESTOR_BEST.dxf`} /></div> })}
  </section>
}

function HistoryPage({ t, live, demo, lang }: { t: T; live: boolean; demo: Demo | null; lang: Lang }) {
  const [jobs, setJobs] = useState<any[]>([]); const [mq, setMq] = useState('')
  useEffect(() => { if (live) api.listJobs().then(setJobs).catch(() => {}) }, [live])
  const fmt = (s: number) => new Date(s * 1000).toLocaleString(lang === 'es' ? 'es-HN' : 'en-US', { dateStyle: 'medium', timeStyle: 'short' })
  const rows0: any[] = live ? jobs.map(j => ({ mpo: j.params?.mpo || '', when: fmt(j.created), kind: j.kind === 'upload' ? t('kindUpload') : t('kindDemand'), status: j.status, params: j.kind === 'upload' ? `${j.params.filename} · ${j.params.width_in || 'auto'}"${j.params.tilt_deg ? ` · ±${j.params.tilt_deg}°` : ''}` : `${j.params.width_in}" · ${Object.entries(j.params.demand || {}).map(([k, v]) => k + '=' + v).join(' ')}`, result: '' }))
    : demo ? [
      ...['72', '70'].map(w => ({ when: '—', kind: t('kindBench'), status: 'done', params: `TUKAmark · EVM-6210 · ${w}"`, result: `${f(demo.widths[w].tuka.length_in, 3)}" · ${f(demo.widths[w].tuka.eff)}%` })),
      ...['72', '70'].flatMap(w => demo.widths[w].engine_runs.map(r => ({ when: fmt(r.mtime), kind: t('engine'), status: 'done', params: `${r.name} · ${f(r.run_seconds, 0)} s`, result: `${f(r.length_in, 3)}" · ${f(r.eff)}% · ${r.verified ? '✓' : ''}` })))] : []
  const ql = mq.trim().toLowerCase()
  const rows = ql ? rows0.filter(r => (r.mpo || '').toLowerCase().includes(ql) || (r.params || '').toLowerCase().includes(ql)) : rows0
  return <section className="card"><h2>{t('historyTitle')}</h2>
    {live && <div className="filters"><label className="field"><span>{lang === 'es' ? 'Buscar MPO # / parámetros' : 'Search MPO # / parameters'}</span><input placeholder="MPO…" value={mq} onChange={e => setMq(e.target.value)} /></label></div>}
    <div className="tablewrap"><table><thead><tr><th>{t('when')}</th><th>MPO #</th><th>{t('kind')}</th><th>{t('params')}</th><th>{t('result')}</th><th>{t('status')}</th></tr></thead>
      <tbody>{rows.map((r, i) => <tr key={i}><td>{r.when}</td><td className="mono">{r.mpo || '—'}</td><td>{r.kind} {r.tag && <span className="tag warn">{r.tag}</span>}</td><td className="mono">{r.params}</td><td>{r.result}</td><td><span className={'st ' + r.status}>{t(r.status === 'done' ? 'done' : r.status === 'error' ? 'error' : r.status === 'queued' ? 'queued' : 'running')}</span></td></tr>)}</tbody></table></div>
  </section>
}
