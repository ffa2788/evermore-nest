import { useRef, useState, useEffect } from 'react'
import type { Pc } from './api'
const COL: Record<string, string> = { XS: '#7aa6c2', S: '#5b8fb9', M: '#3f7cac', L: '#f2a900', XL: '#e07a2f', '2XL': '#5a9e6f', '3XL': '#8f6bb3', '4XL': '#b35a6b', '5XL': '#6b8f8f', '6XL': '#9e8f5a' }
export const sizeColor = (s: string) => COL[s] || '#7f8c99'
type Props = { widthMm: number; lengthMm: number; pieces?: Pc[]; img?: string; height?: number; label?: string }
export default function Viewer({ widthMm, lengthMm, pieces, img, height = 230, label }: Props) {
  const [z, setZ] = useState(1); const [p, setP] = useState({ x: 0, y: 0 })
  const drag = useRef<{ x: number; y: number; px: number; py: number } | null>(null)
  const box = useRef<HTMLDivElement>(null)
  useEffect(() => {
    const el = box.current; if (!el) return
    const h = (e: WheelEvent) => {
      e.preventDefault(); const r = el.getBoundingClientRect(); const mx = e.clientX - r.left, my = e.clientY - r.top
      setZ(z0 => { const z1 = Math.min(20, Math.max(1, z0 * (e.deltaY < 0 ? 1.2 : 1 / 1.2))); setP(p0 => ({ x: mx - (mx - p0.x) * z1 / z0, y: my - (my - p0.y) * z1 / z0 })); return z1 })
    }
    el.addEventListener('wheel', h, { passive: false }); return () => el.removeEventListener('wheel', h)
  }, [])
  const L = lengthMm, W = widthMm, pad = 8
  const zoom = (f: number) => { const el = box.current!; const cx = el.clientWidth / 2, cy = el.clientHeight / 2; const z1 = Math.min(20, Math.max(1, z * f)); setP({ x: cx - (cx - p.x) * z1 / z, y: cy - (cy - p.y) * z1 / z }); setZ(z1) }
  return (
    <div className="viewer">
      <div className="vtools">
        {label && <span className="vlabel">{label}</span>}
        <button onClick={() => zoom(1.4)} aria-label="zoom in">＋</button>
        <button onClick={() => zoom(1 / 1.4)} aria-label="zoom out">－</button>
        <button onClick={() => { setZ(1); setP({ x: 0, y: 0 }) }} aria-label="reset">⟲</button>
        <span className="vz">{Math.round(z * 100)}%</span>
      </div>
      <div ref={box} className="vbox" style={{ height }}
        onMouseDown={e => { drag.current = { x: e.clientX, y: e.clientY, px: p.x, py: p.y } }}
        onMouseMove={e => { const d = drag.current; if (d) setP({ x: d.px + e.clientX - d.x, y: d.py + e.clientY - d.y }) }}
        onMouseUp={() => (drag.current = null)} onMouseLeave={() => (drag.current = null)}
        onDoubleClick={() => { setZ(1); setP({ x: 0, y: 0 }) }}>
        <div style={{ transform: `translate(${p.x}px,${p.y}px) scale(${z})`, transformOrigin: '0 0', width: '100%', height: '100%' }}>
          {img ? <img src={img} alt="" draggable={false} style={{ width: '100%', height: '100%', objectFit: 'contain' }} /> :
            <svg viewBox={`${-pad} ${-pad} ${L + 2 * pad} ${W + 2 * pad}`} preserveAspectRatio="xMidYMid meet" width="100%" height="100%">
              <rect x={0} y={0} width={L} height={W} fill="#fbfaf6" stroke="#0f2a44" strokeWidth={3} />
              {(pieces || []).map((q, i) => (
                <polygon key={i} points={q.c.map(v => v.join(',')).join(' ')} fill={sizeColor(q.size)} fillOpacity={0.55} stroke="#0f2a44" strokeWidth={1.6}>
                  <title>{q.size} {q.type}</title>
                </polygon>))}
            </svg>}
        </div>
      </div>
    </div>)
}
export function Legend({ sizes }: { sizes: string[] }) {
  return <div className="legend">{sizes.map(s => <span key={s}><i style={{ background: sizeColor(s) }} />{s}</span>)}</div>
}
