"""Library of proven marker layouts per style and width.

An entry is a verified marker (ratio -> piece placements in the marker frame, grain along X). The planner uses it three ways:
  * exact ratio  -> warm-start sparrow from the stored layout (never starts cold; result can only be as long or shorter),
  * near ratio   -> take the nearest stored layout, drop pieces of sizes that are in surplus, append the missing pieces
                    at the end of the strip, and let sparrow compress,
  * cost model   -> measured efficiency of stored ratios, and an estimate for their neighbours.
Seed entries ship with the code (markeropt/library/); layouts found by later runs are saved under $MARKEROPT_DATA/library
when they are verified and shorter than what is stored for the same ratio.
"""
import os, json, glob, math
from shapely.geometry import Polygon
from shapely import affinity

IN = 25.4
SEED_DIR = os.path.join(os.path.dirname(__file__), "library")
DATA_DIR = os.path.join(os.environ.get("MARKEROPT_DATA", os.path.join(os.path.dirname(__file__), "..", "data")), "library")
NEIGHBOUR_PENALTY = 0.011   # planning estimate: efficiency lost per garment of difference from a stored layout (calibrated on measured runs; always verified after nesting)
CURVE_PENALTY = 0.015       # unmeasured ratios far from any stored layout: the quick-probe curve is optimistic by about this much
MAX_NEAR = 5                # warm-start from a stored layout only when at most this many garments differ (farther is no better than cold)

def style_key(label):
    s = (label or "EVM-6210").split()[0]
    low = (label or "").lower()
    return s + ("-drafted" if "drafted" in low else "-real")

def ratio_key(r):
    return "-".join(f"{s}{v}" for s, v in sorted(r.items()) if v > 0)

def _files():
    return sorted(glob.glob(os.path.join(SEED_DIR, "*.json")) + glob.glob(os.path.join(DATA_DIR, "*.json")))

def load(style, width_in):
    """Best (shortest) entry per ratio for this style and width."""
    k = style_key(style); best = {}
    for f in _files():
        try: e = json.load(open(f))
        except Exception: continue
        if e.get("style") != k or abs(e.get("width_in", 0) - width_in) > 0.01: continue
        rk = ratio_key(e["ratio"])
        if rk not in best or e["length_mm"] < best[rk]["length_mm"]: best[rk] = e
    return list(best.values())

def distance(r1, r2):
    return sum(abs(r1.get(s, 0) - r2.get(s, 0)) for s in set(r1) | set(r2))

def nearest(lib, ratio):
    if not lib: return None, None
    e = min(lib, key=lambda e: (distance(ratio, e["ratio"]), e["length_mm"] / max(1, e["garments"])))
    return e, distance(ratio, e["ratio"])

def exact(lib, ratio):
    for e in lib:
        if {s: v for s, v in e["ratio"].items() if v} == {s: v for s, v in ratio.items() if v}: return e

def estimate(lib, ratio, base_eff):
    """Planning efficiency for a ratio: measured if stored; neighbours of a stored layout; otherwise the probe-curve estimate."""
    e = exact(lib, ratio)
    if e: return e["efficiency"], "library"
    n, d = nearest(lib, ratio)
    if n is not None and d <= MAX_NEAR:
        est = n["efficiency"] - NEIGHBOUR_PENALTY * d
        if est > base_eff - CURVE_PENALTY: return est, f"near(d={d})"
    return base_eff - CURVE_PENALTY, "curve"

def neighbours(lib, sizes, max_garments, steps=2):
    """Candidate markers for the planner: stored ratios and everything within `steps` single-garment edits of them
    (add one garment, remove one, or swap one size for another)."""
    def edits(r0):
        for a in sizes:
            r = dict(r0); r[a] = r.get(a, 0) + 1; yield r
            if r0.get(a, 0) > 0:
                r = dict(r0); r[a] -= 1; yield r
                for c in sizes:
                    if c != a: r = dict(r0); r[a] -= 1; r[c] = r.get(c, 0) + 1; yield r
    res = {}; frontier = [{s: v for s, v in e["ratio"].items() if v > 0} for e in lib]
    for r in frontier: res[ratio_key(r)] = r
    for _ in range(steps):
        nxt = []
        for r0 in frontier:
            for r in edits(r0):
                r = {s: v for s, v in r.items() if v > 0}
                if not r or sum(r.values()) > max_garments or any(s not in sizes for s in r): continue
                k = ratio_key(r)
                if k not in res: res[k] = r; nxt.append(r)
        frontier = nxt
    return list(res.values())

def _entry_polys(e):
    return [(p["size"], p["name"], Polygon(p["coords"])) for p in e["pieces"]]

def exact_layout(e):
    return [Polygon(p["coords"]) for p in e["pieces"]]

def near_layout(e, items, width_mm, log=print):
    """Marker-frame polygons for the items of a new ratio, built from stored entry e: surplus pieces dropped (rightmost first),
    missing pieces appended after the stored layout's end in shelf columns (sparrow compresses them into the layout)."""
    from collections import Counter, defaultdict
    need = Counter(); proto = {}
    for it in items:
        for lab in it["labels"]:
            need[lab] += 1; proto[lab] = it["_nest_poly"]
    have = defaultdict(list)
    for size, name, poly in _entry_polys(e): have[f"{size} {name}"].append(poly)
    keep = []; extra = []
    for lab in set(need) | set(have):
        pl = sorted(have.get(lab, []), key=lambda p: p.bounds[0])     # leftmost kept first
        n = need.get(lab, 0)
        keep += pl[:n]
        extra += [lab] * max(0, n - len(pl))
    x0 = max([p.bounds[2] for p in keep], default=0.0) + 1.0
    x = x0; y = 0.0; colw = 0.0; placed = []
    for lab in sorted(extra, key=lambda l: -proto[l].area):
        q = proto[lab]; b = q.bounds; w, h = b[2] - b[0], b[3] - b[1]
        if y + h > width_mm + 1e-6: x += colw + 1.0; y = 0.0; colw = 0.0
        placed.append(affinity.translate(q, x - b[0], y - b[1])); y += h + 0.5; colw = max(colw, w)
    log(f"near-library warm start from {ratio_key(e['ratio'])}: kept {len(keep)} pieces, appended {len(placed)}")
    return keep + placed

def save(style, width_in, ratio, res, pls, rotations, gap_mm, tilt_deg, source="NEST demand run"):
    """Store a verified layout if it is shorter than what the library has for this ratio. Returns True if stored."""
    if not res.get("verified") or gap_mm or tilt_deg or not set(rotations) <= {0, 180} or not res.get("hpgl_verify", {}).get("ok", True): return False
    old = exact(load(style, width_in), ratio)
    if old and old["length_mm"] <= res["length_mm"]: return False
    os.makedirs(DATA_DIR, exist_ok=True)
    k = style_key(style)
    e = dict(style=k, width_in=round(width_in, 2), ratio={s: v for s, v in ratio.items() if v > 0}, garments=res["garments"], length_mm=res["length_mm"],
             efficiency=res["efficiency"], n_pieces=res["n_pieces"], rotations=sorted(set(rotations)), source=source,
             pieces=[dict(size=p["size"], name=p["label"].split(" ")[1], coords=[list(map(float, c)) for c in p["poly"].exterior.coords]) for p in pls])
    json.dump(e, open(os.path.join(DATA_DIR, f"{k}_{round(width_in)}in_{ratio_key(ratio)}.json"), "w"))
    return True

def seed_from_best(path, style, width_in):
    """Create a seed entry from results/final/*_BEST.json (res + placements with labels)."""
    d = json.load(open(path)); r = d["res"]
    e = dict(style=style, width_in=width_in, ratio=r["ratio"], garments=r["garments"], length_mm=r["length_mm"], efficiency=r["efficiency"],
             n_pieces=r["n_pieces"], rotations=r["rotations"], source=f"{os.path.basename(path)} (verified, {r['run_seconds']:.0f} s, seed {r.get('seed')})",
             pieces=[dict(size=p["label"].split(" ")[0], name=p["label"].split(" ")[1], coords=p["coords"]) for p in d["placements"]])
    os.makedirs(SEED_DIR, exist_ok=True)
    out = os.path.join(SEED_DIR, f"{style}_{width_in}in_{ratio_key(r['ratio'])}.json"); json.dump(e, open(out, "w")); return out
