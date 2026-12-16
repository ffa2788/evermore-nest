// Canonical marker name: {STYLE}-{FABRIC}-W{WIDTH}-{RATIO}-T{TOTAL}-P{PLIES}-v{VERSION}  (same rules as the engine's nest_naming.py)
export const SIZES = ['XS', 'S', 'M', 'L', 'XL', '2XL', '3XL', '4XL', '5XL', '6XL']
const NAME_RE = /^([A-Z0-9]+)-([A-Z0-9]+)-W(\d+(?:\.\d+)?)-([A-Z0-9]+)-T(\d+)-P(\d+)-v(\d+)$/
export const code = (s: string) => String(s || '').replace(/[^A-Za-z0-9]/g, '').toUpperCase()
export function ratioStr(r: Record<string, number>) { return SIZES.filter(s => (r[s] || 0) > 0).map(s => s + r[s]).join('') }
export function ratioParses(seg: string): [string, number][][] {
  const out: [string, number][][] = []
  const go = (i: number, last: number, acc: [string, number][]) => {
    if (i === seg.length) { if (acc.length) out.push([...acc]); return }
    for (let k = last + 1; k < SIZES.length; k++) {
      const sz = SIZES[k]; if (!seg.startsWith(sz, i)) continue
      const j = i + sz.length
      for (let m = j + 1; m <= seg.length && /\d/.test(seg[m - 1]); m++) {
        const num = seg.slice(j, m); if (num[0] === '0') break
        acc.push([sz, +num]); go(m, k, acc); acc.pop()
      }
    }
  }
  go(0, -1, []); return out
}
export function parseRatio(seg: string, T: number): Record<string, number> {
  const ok = ratioParses(code(seg)).filter(p => p.reduce((a, [, c]) => a + c, 0) === T)
  if (!ok.length) throw new Error(`la proporción ${seg} no suma T${T}`)
  if (ok.length > 1) throw new Error(`proporción ambigua ${seg} para T${T}`)
  return Object.fromEntries(ok[0])
}
export function parseName(name: string) {
  const m = NAME_RE.exec(String(name || '').trim()); if (!m) throw new Error('formato inválido')
  const [, style, fabric, w, seg, T, P, v] = m
  return { style, fabric, width_in: +w, ratio: parseRatio(seg, +T), total: +T, plies: +P, version: +v }
}
export function buildName(style: string, fabric: string, width: number, ratio: Record<string, number>, plies: number, version: number | string) {
  const T = Object.values(ratio).reduce((a, b) => a + (+b || 0), 0)
  const w = Math.abs(width - Math.round(width)) < 1e-9 ? String(Math.round(width)) : String(width)
  return `${code(style)}-${code(fabric)}-W${w}-${ratioStr(ratio)}-T${T}-P${plies}-v${version}`
}
export const nameOk = (n: string) => { try { parseName(n); return true } catch { return false } }
