"""Real EVM-6210 pieces extracted from FFA's TUKAmark HPGL markers (ratio XS1 S1 M3 L3 XL3 2XL2 3XL1)."""
import json, os
from shapely.geometry import Polygon
from shapely import affinity
from . import tuka

SIZES = ["XS", "S", "M", "L", "XL", "2XL", "3XL"]
RATIO = {"XS": 1, "S": 1, "M": 3, "L": 3, "XL": 3, "2XL": 2, "3XL": 1}

def extract(path):
    """Returns (placed list [dict(poly, size, type, cluster)], groups {(size,type): dict(poly_marker_frame, count)})."""
    ps, _ = tuka.closed_outlines(path)
    assert len(ps) == 56, f"expected 56 outlines, got {len(ps)}"
    cl = tuka.cluster(ps)
    sleeves = sorted([c for c in cl if ps[c["members"][0]].area < 250 * 645.16], key=lambda c: ps[c["members"][0]].area)
    bodies = sorted([c for c in cl if ps[c["members"][0]].area >= 250 * 645.16], key=lambda c: ps[c["members"][0]].area)
    assert [len(c["members"]) for c in sleeves] == [2 * RATIO[s] for s in SIZES], [len(c["members"]) for c in sleeves]
    assert [len(c["members"]) for c in bodies] == sum(([RATIO[s]] * 2 for s in SIZES), []), [len(c["members"]) for c in bodies]
    placed = []; groups = {}
    def add(c, size, typ):
        rep = ps[c["members"][0]]
        sub = {}
        for i, how in zip(c["members"], c["how"]):
            mir = how[1] if typ == "SLEEVE" else False
            sub.setdefault(mir, []).append((i, how))
            name = typ if typ != "SLEEVE" else ("SLEEVE_A" if not mir else "SLEEVE_B")
            placed.append(dict(poly=ps[i], size=size, type=name))
        for mir, mem in sub.items():
            # canonical shape: the largest-area member, transformed back to the rep orientation (conservative)
            i, how = max(mem, key=lambda t: ps[t[0]].area)
            q = affinity.rotate(ps[i], -how[0], origin="centroid")
            if how[1]: q = affinity.scale(q, 1, -1, origin="centroid")
            if mir: q = affinity.scale(q, 1, -1, origin="centroid")   # keep the mirrored (other-side) sleeve as its own shape
            name = typ if typ != "SLEEVE" else ("SLEEVE_A" if not mir else "SLEEVE_B")
            groups[(size, name)] = dict(poly=tuka.norm(q), count=len(mem))
    for k, s in enumerate(SIZES):
        add(sleeves[k], s, "SLEEVE")
        f, b = bodies[2 * k], bodies[2 * k + 1]   # smaller area = FRONT (deeper front neck scoop), larger = BACK
        add(f, s, "FRONT"); add(b, s, "BACK")
    return placed, groups

def pieceset_from_groups(groups):
    """Library convention: grain along +Y (marker frame has grain along X -> rotate +90)."""
    ps = {}
    for (size, name), g in groups.items():
        per_garment = g["count"] // RATIO[size]
        p = tuka.norm(affinity.rotate(g["poly"], 90, origin=(0, 0)))
        ps.setdefault(size, []).append(dict(name=name, poly=p, qty=per_garment))
    return ps

def save(groups, path):
    json.dump([dict(size=s, name=n, count=g["count"], coords_mm_marker_frame=list(g["poly"].exterior.coords)) for (s, n), g in groups.items()],
              open(path, "w"))

def load_pieceset(path):
    d = json.load(open(path)); groups = {(r["size"], r["name"]): dict(poly=Polygon(r["coords_mm_marker_frame"]), count=r["count"]) for r in d}
    return pieceset_from_groups(groups)
