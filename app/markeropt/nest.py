"""Sparrow (jagua-rs) strip-packing wrapper + independent shapely verification.
Marker frame (mm): X = along fabric length (grain), Y = across width (0..W).
Pieces arrive with grain along their local +Y; we rotate -90deg so grain -> +X before nesting.
"""
import json, os, subprocess, time, math, sys
from shapely.geometry import Polygon
from shapely import affinity
from shapely.strtree import STRtree

SPARROW = os.environ.get("SPARROW_BIN", os.path.join(os.path.dirname(__file__), "..", "..", "engine-src", "sparrow", "target", "release", "sparrow"))

def grain_to_x(p):
    return affinity.rotate(p, -90, origin=(0, 0))

def build_instance(name, items, width_mm, rotations, gap_mm=0.0):
    """items: list of dict(key, poly(grain along +Y, mm), demand)."""
    inst = {"name": name, "strip_height": width_mm, "min_item_separation": gap_mm, "items": []}
    for i, it in enumerate(items):
        p = grain_to_x(it["poly"]).buffer(0)
        p = affinity.translate(p, -p.bounds[0], -p.bounds[1])
        coords = [list(map(float, c)) for c in p.exterior.coords]
        if Polygon(coords).exterior.is_ccw is False:
            coords = coords[::-1]
        inst["items"].append({"id": i, "demand": int(it["demand"]),
                              "orientation": {"rotation": {"mode": "discrete", "angles": rotations}},
                              "shape": {"type": "simple_polygon", "data": coords}})
        it["_nest_poly"] = Polygon(coords)
    return inst

def run_sparrow(inst, workdir, seconds, workers=2, seed=None, warm_solution=None):
    os.makedirs(workdir, exist_ok=True)
    ip = os.path.join(workdir, inst["name"] + ".json")
    json.dump(dict(inst, solution=warm_solution) if warm_solution else inst, open(ip, "w"))
    cmd = [os.path.abspath(SPARROW), "-i", os.path.abspath(ip), "-t", str(int(seconds)), "--workers", str(workers)]
    if seed is not None: cmd += ["-s", str(seed)]
    t0 = time.time()
    with open(os.path.join(workdir, "sparrow.log"), "w") as log:
        subprocess.run(cmd, cwd=workdir, stdout=log, stderr=subprocess.STDOUT, check=True)
    return json.load(open(os.path.join(workdir, "output", f"final_{inst['name']}.json"))), time.time() - t0

def parse_solution(sol, items):
    """Returns list of placements: (item_index, rotation_deg, tx, ty, placed_polygon)."""
    out = []
    layout = sol["solution"]["layout"] if "solution" in sol else sol["layout"]
    for pi in layout["placed_items"]:
        idx = pi["item_id"]; tr = pi["transformation"]
        rot = float(tr["rotation"]); tx, ty = tr["translation"]
        p = affinity.rotate(items[idx]["_nest_poly"], rot, origin=(0, 0))
        p = affinity.translate(p, tx, ty)
        out.append(dict(item=idx, rot=round(rot, 6), tx=tx, ty=ty, poly=p))
    return out

def verify(placements, width_mm, expected_counts, tol_mm=0.05, overlap_tol_mm2=1.0):
    """Independent check: count, containment in strip, pairwise overlap. Returns (ok, report, length)."""
    rep = {}
    cnt = {}
    for pl in placements: cnt[pl["item"]] = cnt.get(pl["item"], 0) + 1
    rep["counts_ok"] = cnt == expected_counts
    ys = [pl["poly"].bounds for pl in placements]
    rep["min_y"] = min(b[1] for b in ys); rep["max_y"] = max(b[3] for b in ys); rep["min_x"] = min(b[0] for b in ys)
    length = max(b[2] for b in ys)
    rep["inside_ok"] = rep["min_y"] >= -tol_mm and rep["max_y"] <= width_mm + tol_mm and rep["min_x"] >= -tol_mm
    polys = [pl["poly"] for pl in placements]
    tree = STRtree(polys); worst = 0.0; total_ov = 0.0
    for i, p in enumerate(polys):
        for j in tree.query(p):
            if j <= i: continue
            a = p.intersection(polys[j]).area
            total_ov += a; worst = max(worst, a)
    rep["worst_pair_overlap_mm2"] = worst; rep["total_overlap_mm2"] = total_ov
    rep["overlap_ok"] = worst <= overlap_tol_mm2
    ok = rep["counts_ok"] and rep["inside_ok"] and rep["overlap_ok"]
    return ok, rep, length
