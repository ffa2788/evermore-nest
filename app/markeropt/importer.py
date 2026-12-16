"""Import pattern pieces or a finished marker from HPGL (.plt/.hpgl/.spl) or DXF / AAMA-DXF.

Result (all mm):
  dict(source, units_note, pieces=[dict(poly, label, size, name)], marker=dict(border, width_mm, length_mm) or None)
Conventions:
  * HPGL: 40 plotter units per mm unless IP/SC scaling is present (then refused unless units_per_mm is given).
  * DXF: $INSUNITS (1=in, 4=mm, 5=cm); override with units='in'|'mm'|'cm'.
  * Marker files: X = fabric length (grain), Y = width. Pattern files: grain along Y unless grain_axis='x'.
"""
import re, math
from shapely.geometry import Polygon, LineString, Point, box
from shapely.ops import polygonize, unary_union
from shapely import affinity
from . import export

SIZE_RE = re.compile(r"(?<![A-Z0-9])(XXS|XS|S|M|L|XL|XXL|XXXL|[2-6]XL|[2-6]X)(?![A-Z0-9])", re.I)
NORMALIZE = {"XXL": "2XL", "XXXL": "3XL", "2X": "2XL", "3X": "3XL", "4X": "4XL", "5X": "5XL", "6X": "6XL"}

def _chain_rings(lines, tol):
    """Join open polylines end-to-end into closed rings (tolerance in output units)."""
    segs = [list(l) for l in lines if len(l) >= 2]
    rings = []
    closed = [s for s in segs if math.dist(s[0], s[-1]) <= tol and len(s) >= 4]
    open_ = [s for s in segs if not (math.dist(s[0], s[-1]) <= tol and len(s) >= 4)]
    rings += closed
    while open_:
        cur = open_.pop(0); changed = True
        while changed and math.dist(cur[0], cur[-1]) > tol:
            changed = False
            for k, s in enumerate(open_):
                if math.dist(cur[-1], s[0]) <= tol: cur += s[1:]
                elif math.dist(cur[-1], s[-1]) <= tol: cur += s[::-1][1:]
                elif math.dist(cur[0], s[-1]) <= tol: cur = s[:-1] + cur
                elif math.dist(cur[0], s[0]) <= tol: cur = s[::-1][:-1] + cur
                else: continue
                open_.pop(k); changed = True; break
        if math.dist(cur[0], cur[-1]) <= tol and len(cur) >= 4: rings.append(cur)
    return rings

def _is_rect(p, tol=0.5):
    return abs(p.area - p.minimum_rotated_rectangle.area) < tol * p.length and abs(p.area - p.envelope.area) < tol * p.length

def _classify(rings_mm, labels_mm):
    polys = []
    for r in rings_mm:
        p = Polygon(r).buffer(0)
        if p.geom_type == "MultiPolygon": p = max(p.geoms, key=lambda g: g.area)
        if p.area > 5000: polys.append(p)         # pieces >= 50 cm^2; drops label glyphs, notches, drill circles
    if not polys:  # fallback: polygonize everything
        polys = [p for p in polygonize(unary_union([LineString(r) for r in rings_mm])) if p.area > 5000]
    polys.sort(key=lambda p: -p.area)
    marker = None
    # calibration square 100x100 mm (our own files)
    polys = [p for p in polys if not (_is_rect(p) and abs(p.area - 10000) < 50 and abs(p.length - 400) < 2)]
    if polys and _is_rect(polys[0]):
        inner = [p for p in polys[1:] if polys[0].buffer(1).contains(p)]
        if len(inner) >= 2:
            b = polys[0].bounds
            marker = dict(border=b, length_mm=b[2] - b[0], width_mm=b[3] - b[1], origin=(b[0], b[1]))
            polys = polys[1:]
    # drop thin annotation bars (e.g. TUKAmark's 20 mm band markers under the marker) that lie outside the pieces' area
    def thin(p):
        r = p.minimum_rotated_rectangle; xs, ys = r.exterior.xy
        e = sorted({round(((xs[i+1]-xs[i])**2 + (ys[i+1]-ys[i])**2) ** 0.5, 3) for i in range(4)})
        return e[0] <= 20.5
    core = [p for p in polys if not thin(p)]
    if core:
        cb = box(*unary_union(core).bounds)
        polys = [p for p in polys if not (thin(p) and not cb.intersects(p.buffer(-0.5)))]
    # keep outermost rings only (drop sew lines / internal shapes)
    outer = []
    for p in polys:
        if any(o.buffer(0.5).contains(p) for o in outer): continue
        outer.append(p)
    pieces = []
    for p in outer:
        txt = [t for (x, y, t) in labels_mm if p.contains(Point(x, y))]
        lab = " ".join(txt).strip()
        m = SIZE_RE.search(lab.upper())
        size = NORMALIZE.get(m.group(1).upper(), m.group(1).upper()) if m else ""
        name = re.sub(r"\s+", " ", SIZE_RE.sub("", lab.upper())).strip() or "PIECE"
        pieces.append(dict(poly=p, label=lab, size=size, name=name[:30]))
    return pieces, marker

def read_hpgl(path, units_per_mm=None):
    d = export.parse_hpgl(path)
    if d["scaling_cmds"] and units_per_mm is None:
        raise ValueError(f"HPGL uses scaling commands {d['scaling_cmds']}; pass units_per_mm explicitly")
    k = 1.0 / (units_per_mm or export.UNITS_PER_MM)
    lines = [[(x * k, y * k) for x, y in pl] for pl in d["polylines"]]
    labels = [(x * k, y * k, t) for x, y, t in d["labels"]]
    return lines, labels, f"HPGL {units_per_mm or 40} units/mm"

def read_dxf(path, units=None):
    import ezdxf
    from ezdxf import path as ezpath
    doc = ezdxf.readfile(path)
    code = doc.header.get("$INSUNITS", 0)
    u = units or {1: "in", 4: "mm", 5: "cm"}.get(code)
    if u is None: u = "mm"; note = f"DXF $INSUNITS={code} unknown -> assumed mm (override with units=)"
    else: note = f"DXF units {u}"
    k = {"in": 25.4, "mm": 1.0, "cm": 10.0}[u]
    lines, labels = [], []
    def walk(ents):
        for e in ents:
            t = e.dxftype()
            if t == "INSERT":
                try: walk(e.virtual_entities())
                except Exception: pass
            elif t in ("TEXT", "MTEXT", "ATTRIB"):
                try:
                    ins = e.dxf.insert; s = e.plain_text() if t == "MTEXT" else e.dxf.text
                    labels.append((ins[0] * k, ins[1] * k, s))
                except Exception: pass
            elif t in ("LWPOLYLINE", "POLYLINE", "LINE", "ARC", "CIRCLE", "SPLINE", "ELLIPSE"):
                try:
                    pts = [(v.x * k, v.y * k) for v in ezpath.make_path(e).flattening(0.05 / k)]
                    if len(pts) >= 2: lines.append(pts)
                except Exception: pass
    walk(doc.modelspace())
    return lines, labels, note

def import_file(path, units=None, units_per_mm=None, grain_axis="y"):
    ext = path.lower().rsplit(".", 1)[-1]
    if ext in ("plt", "hpgl", "hpg", "spl", "hgl"): lines, labels, note = read_hpgl(path, units_per_mm)
    elif ext == "dxf": lines, labels, note = read_dxf(path, units)
    else: raise ValueError("unsupported file type: " + ext)
    # 1) pieces = polylines that are already closed (how CAD/TUKA plot outlines); 2) only if none are found,
    #    chain open segments into rings (DXF exports made of separate LINE/ARC entities).
    closed = [l for l in lines if len(l) >= 4 and math.dist(l[0], l[-1]) <= 0.5]
    pieces, marker = _classify(closed, labels)
    if not pieces:
        pieces, marker = _classify(_chain_rings(lines, tol=0.2), labels)
    if marker is None and pieces:
        # a marker without border: pieces laid out along X. Decide later with user width.
        pass
    return dict(source=path, units_note=note, pieces=pieces, marker=marker, grain_axis=grain_axis)

def marker_pieces_to_grain_y(pieces):
    """Pieces placed in a marker have grain along X; rotate to library convention (grain +Y)."""
    return [dict(p, poly=affinity.rotate(p["poly"], 90, origin=(0, 0))) for p in pieces]

def same_shape(a, b, tol_mm2=2.0):
    na = affinity.translate(a, -a.bounds[0], -a.bounds[1]); nb = affinity.translate(b, -b.bounds[0], -b.bounds[1])
    if abs(na.area - nb.area) > tol_mm2: return False
    if na.symmetric_difference(nb).area < tol_mm2: return True
    rb = affinity.rotate(b, 180, origin=(0, 0)); rb = affinity.translate(rb, -rb.bounds[0], -rb.bounds[1])
    return na.symmetric_difference(rb).area < tol_mm2
