"""Marker export: HPGL (.plt, 1:1, 40 plotter units per mm), DXF (mm), PNG/SVG previews,
plus an independent HPGL parser used to verify scale."""
import math, re
import ezdxf
from shapely.geometry import LineString, Point

UNITS_PER_MM = 40           # HP-GL plotter unit = 0.025 mm -> 1016 per inch
CAL_MM = 100.0              # calibration square side
MARKER_X0_MM = 150.0        # marker starts 150 mm after the calibration square origin

def _grain_segment(poly):
    """Grain line along marker X (fabric length) through the piece's representative point."""
    c = poly.representative_point(); x0, _, x1, _ = poly.bounds
    ln = LineString([(x0 - 1, c.y), (x1 + 1, c.y)]).intersection(poly)
    segs = [ln] if ln.geom_type == "LineString" else list(getattr(ln, "geoms", []))
    seg = min(segs, key=lambda s: s.distance(c)) if segs else None
    if seg is None or seg.length < 1: return None
    (ax, ay), (bx, by) = seg.coords[0], seg.coords[-1]
    a, b = min(ax, bx), max(ax, bx); m = (a + b) / 2; h = (b - a) * 0.35
    return (m - h, c.y), (m + h, c.y)

def _tilted(g, deg):
    """Rotate the grain segment by the piece's tilt (same angle as the piece) about its midpoint."""
    if not g or not deg: return g
    (ax, ay), (bx, by) = g; mx, my = (ax + bx) / 2, (ay + by) / 2; c, s = math.cos(math.radians(deg)), math.sin(math.radians(deg))
    rot = lambda x, y: (mx + (x - mx) * c - (y - my) * s, my + (x - mx) * s + (y - my) * c)
    return rot(ax, ay), rot(bx, by)

def _label_point(poly):
    return poly.representative_point()

def _stroke_text(x, y, s, height_mm):
    """Text as pen strokes (outline glyphs via matplotlib TextPath) -> list of polylines in mm."""
    from matplotlib.textpath import TextPath
    from matplotlib.font_manager import FontProperties
    tp = TextPath((0, 0), s, size=height_mm, prop=FontProperties(family="DejaVu Sans"))
    return [[(x + px, y + py) for px, py in poly] for poly in tp.to_polygons() if len(poly) >= 2]

def hpgl(placements, width_mm, length_mm, title, path, style="pupd"):
    """placements: list of dict(poly, label). Coordinates mm, marker frame X=length, Y=width.
    style='pupd' (default): TUKA-like file, only PU/PD/SP/LT commands, labels drawn as pen strokes.
    style='lb': IN/SP/PA + LB text labels (for plotter software that renders HP-GL text)."""
    u = lambda v: int(round(v * UNITS_PER_MM))
    X0 = MARKER_X0_MM
    out = ["PU;", "SP1;", "LT;"] if style == "pupd" else ["IN;", "SP1;", "PA;", "DI1,0;", "DT\x03;"]
    def poly_cmd(pts):
        pts = [(u(x), u(y)) for x, y in pts]
        s = f"PU{pts[0][0]},{pts[0][1]};PD" + ",".join(f"{x},{y}" for x, y in pts[1:]) + ";"
        out.append(s)
    def text(x, y, s, size_cm=0.5):
        if style == "pupd":
            for pl in _stroke_text(x, y, s, size_cm * 10): poly_cmd(pl)
        else:
            out.append(f"SI{size_cm*0.7:.3f},{size_cm:.3f};PU{u(x)},{u(y)};LB{s}\x03")
    # calibration square 0..100 mm (exactly 4000 x 4000 units)
    poly_cmd([(0, 0), (CAL_MM, 0), (CAL_MM, CAL_MM), (0, CAL_MM), (0, 0)])
    text(10, 45, "100 mm", 0.8)
    text(5, CAL_MM + 15, title[:120], 0.6)
    # marker border
    poly_cmd([(X0, 0), (X0 + length_mm, 0), (X0 + length_mm, width_mm), (X0, width_mm), (X0, 0)])
    for pl in placements:
        p = pl["poly"]
        poly_cmd([(X0 + x, y) for x, y in p.exterior.coords])
        g = _tilted(_grain_segment(p), pl.get("tilt", 0))
        if g: poly_cmd([(X0 + g[0][0], g[0][1]), (X0 + g[1][0], g[1][1])])
        c = _label_point(p)
        text(X0 + c.x - 40, c.y + 12, pl["label"], 0.6)
    out += ["PU;", "SP0;"]
    if style == "pupd":  # TUKA style: one command per line chunk, PU/PD only
        pass
    open(path, "w", newline="\n").write("\n".join(out) + "\n")

def dxf(placements, width_mm, length_mm, title, path):
    doc = ezdxf.new("R2010"); doc.header["$INSUNITS"] = 4; doc.header["$MEASUREMENT"] = 1
    msp = doc.modelspace(); X0 = MARKER_X0_MM
    for ln, col in (("BORDER", 7), ("PIECES", 5), ("GRAIN", 1), ("TEXT", 2), ("CALIBRATION", 3)):
        doc.layers.add(ln, color=col)
    msp.add_lwpolyline([(0, 0), (CAL_MM, 0), (CAL_MM, CAL_MM), (0, CAL_MM)], close=True, dxfattribs={"layer": "CALIBRATION"})
    msp.add_text("100 mm", dxfattribs={"layer": "CALIBRATION", "height": 8}).set_placement((10, 45))
    msp.add_text(title, dxfattribs={"layer": "TEXT", "height": 6}).set_placement((5, CAL_MM + 15))
    msp.add_lwpolyline([(X0, 0), (X0 + length_mm, 0), (X0 + length_mm, width_mm), (X0, width_mm)], close=True, dxfattribs={"layer": "BORDER"})
    for pl in placements:
        p = pl["poly"]
        msp.add_lwpolyline([(X0 + x, y) for x, y in p.exterior.coords], close=True, dxfattribs={"layer": "PIECES"})
        g = _tilted(_grain_segment(p), pl.get("tilt", 0))
        if g: msp.add_line((X0 + g[0][0], g[0][1]), (X0 + g[1][0], g[1][1]), dxfattribs={"layer": "GRAIN"})
        c = _label_point(p)
        msp.add_text(pl["label"], dxfattribs={"layer": "TEXT", "height": 10}).set_placement((X0 + c.x - 40, c.y + 12))
    doc.saveas(path)

# ---------------- HPGL parsing (independent of the writer) ----------------
def parse_hpgl(path):
    """Minimal HP-GL parser: IN, SP, PU, PD, PA, PR, LB, SI, DI, DT, IP, SC.
    Returns dict(polylines=[[(x,y),...] in plotter units], labels=[(x,y,text)], scaling_cmds=[...])."""
    data = open(path, "r", errors="replace").read()
    term = "\x03"; i = 0; pen_down = False; pos = (0, 0); rel = False
    polylines = []; cur = None; labels = []; scaling = []
    n = len(data)
    while i < n:
        ch = data[i]
        if not ch.isalpha(): i += 1; continue
        cmd = data[i:i+2].upper(); i += 2
        if cmd == "LB":
            j = data.find(term, i); j = n if j < 0 else j
            labels.append((pos[0], pos[1], data[i:j])); i = j + 1; continue
        if cmd == "DT":
            if i < n and data[i] not in ";": term = data[i]; i += 1
            continue
        j = i
        while j < n and not data[j].isalpha() and data[j] != ";": j += 1
        args = data[i:j].strip(); i = j + 1 if j < n and data[j] == ";" else j
        nums = [float(v) for v in re.split(r"[,\s]+", args) if v] if args else []
        if cmd in ("IP", "SC", "IW", "RO"): scaling.append((cmd, nums))
        if cmd == "PA": rel = False
        if cmd == "PR": rel = True
        if cmd in ("PU", "PD", "PA", "PR"):
            if cmd == "PU": pen_down = False; cur = None
            if cmd == "PD": pen_down = True
            pts = list(zip(nums[0::2], nums[1::2]))
            for x, y in pts:
                np_ = (pos[0] + x, pos[1] + y) if rel else (x, y)
                if pen_down:
                    if cur is None: cur = [pos]; polylines.append(cur)
                    cur.append(np_)
                pos = np_
            if cmd == "PD" and not pts and cur is None: cur = [pos]; polylines.append(cur)
        if cmd == "IN": pen_down = False; cur = None; pos = (0, 0)
    return dict(polylines=polylines, labels=labels, scaling_cmds=scaling)

def verify_hpgl(path, width_mm, length_mm):
    d = parse_hpgl(path)
    rects = []
    for pl in d["polylines"]:
        if len(pl) == 5 and pl[0] == pl[-1]:
            xs = [p[0] for p in pl]; ys = [p[1] for p in pl]
            if all(x in (min(xs), max(xs)) for x in xs) and all(y in (min(ys), max(ys)) for y in ys):
                rects.append((min(xs), min(ys), max(xs), max(ys)))
    cal = [r for r in rects if r[0] == 0 and r[1] == 0]
    border = max(rects, key=lambda r: (r[2]-r[0]) * (r[3]-r[1]))
    exp_len_u = round(length_mm * UNITS_PER_MM); exp_w_u = round(width_mm * UNITS_PER_MM)
    res = dict(
        scaling_cmds=d["scaling_cmds"],
        cal_units=(cal[0][2]-cal[0][0], cal[0][3]-cal[0][1]) if cal else None,
        border_units=(border[2]-border[0], border[3]-border[1]),
        border_mm=((border[2]-border[0]) / UNITS_PER_MM, (border[3]-border[1]) / UNITS_PER_MM),
        expected_units=(exp_len_u, exp_w_u), n_polylines=len(d["polylines"]), n_labels=len(d["labels"]),
    )
    res["ok"] = (not d["scaling_cmds"]) and res["cal_units"] == (4000, 4000) and res["border_units"] == (exp_len_u, exp_w_u)
    return res, d

def render_hpgl_png(path, png, title=""):
    import matplotlib; matplotlib.use("Agg"); import matplotlib.pyplot as plt
    d = parse_hpgl(path)
    xs = [p[0] for pl in d["polylines"] for p in pl]; ys = [p[1] for pl in d["polylines"] for p in pl]
    W = (max(xs) - min(xs)) / UNITS_PER_MM; H = (max(ys) - min(ys)) / UNITS_PER_MM
    fig = plt.figure(figsize=(min(60, max(10, W / 120)), max(3, H / 120)))
    ax = fig.add_subplot(111)
    for pl in d["polylines"]:
        ax.plot([p[0]/UNITS_PER_MM for p in pl], [p[1]/UNITS_PER_MM for p in pl], "k-", lw=0.4)
    for x, y, t in d["labels"]:
        ax.text(x/UNITS_PER_MM, y/UNITS_PER_MM, t, fontsize=4, color="b")
    ax.set_aspect("equal"); ax.set_title(f"Re-rendered from parsed HPGL: {title}", fontsize=8)
    ax.set_xlabel("mm"); fig.tight_layout(); fig.savefig(png, dpi=110); plt.close(fig)

SIZE_COLORS = {"XS": "#e6194b", "S": "#3cb44b", "M": "#4363d8", "L": "#f58231", "XL": "#911eb4", "2XL": "#42d4f4",
               "3XL": "#f032e6", "4XL": "#bfef45", "5XL": "#469990", "6XL": "#9A6324"}

def preview(placements, width_mm, length_mm, title, png=None, svg=None):
    import matplotlib; matplotlib.use("Agg"); import matplotlib.pyplot as plt
    from matplotlib.patches import Polygon as MP
    fig = plt.figure(figsize=(max(8, min(40, length_mm / 150)), max(3, width_mm / 150) + 0.8))
    ax = fig.add_subplot(111)
    ax.add_patch(MP([(0, 0), (length_mm, 0), (length_mm, width_mm), (0, width_mm)], fill=False, ec="k", lw=1))
    for pl in placements:
        col = SIZE_COLORS.get(pl.get("size", ""), "#888888")
        ax.add_patch(MP(list(pl["poly"].exterior.coords), fc=col, alpha=0.45, ec="k", lw=0.4))
        c = pl["poly"].representative_point()
        ax.text(c.x, c.y, pl["label"], fontsize=5, ha="center", va="center")
    ax.set_xlim(-20, length_mm + 20); ax.set_ylim(-20, width_mm + 20); ax.set_aspect("equal")
    ax.set_title(title, fontsize=9); ax.set_xlabel("mm (fabric length)"); ax.set_ylabel("mm (width)")
    fig.tight_layout()
    if png: fig.savefig(png, dpi=110)
    if svg: fig.savefig(svg)
    plt.close(fig)
