"""Extract real piece outlines from a TUKAmark HPGL marker (PU/PD only, 1016 units/in = 40/mm).
Piece outlines = closed polylines with area > 50 cm^2; stroked label text, notches and border lines are
short/open polylines and are dropped. Pieces are classified by area clustering (same shape -> same cluster)."""
import math, json
from shapely.geometry import Polygon
from shapely import affinity
from . import export

def closed_outlines(path, min_area_mm2=5000.0, units_per_mm=40.0):
    d = export.parse_hpgl(path)
    out = []
    for pl in d["polylines"]:
        if len(pl) < 10: continue
        if math.dist(pl[0], pl[-1]) / units_per_mm > 0.5: continue
        P = Polygon([(x / units_per_mm, y / units_per_mm) for x, y in pl])
        if not P.is_valid: P = P.buffer(0)
        if P.area >= min_area_mm2: out.append(P)
    return out, d

def norm(p):
    return affinity.translate(p, -p.bounds[0], -p.bounds[1])

def shape_match(a, b):
    """symmetric-difference area (mm^2) of b vs a, best over rotation 0/180 and mirror (Y axis)."""
    best = (1e18, None)
    na = norm(a)
    for rot in (0, 180):
        for mir in (False, True):
            q = affinity.rotate(b, rot, origin="centroid")
            if mir: q = affinity.scale(q, 1, -1, origin="centroid")   # mirror across the grain (X) axis
            q = norm(q)
            best = min(best, (na.symmetric_difference(q).area, (rot, mir)), key=lambda t: t[0])
    return best

def cluster(polys, tol_mm2=None):
    """Greedy clustering by shape (0/180/mirror). tol default = 0.5% of area."""
    clusters = []
    for i, p in enumerate(polys):
        for c in clusters:
            rep = polys[c["members"][0]]
            if abs(rep.area - p.area) > 0.01 * rep.area: continue
            sd, how = shape_match(rep, p)
            if sd <= (tol_mm2 or 0.01 * rep.area):
                c["members"].append(i); c["how"].append(how); c["sd"].append(sd); break
        else:
            clusters.append(dict(members=[i], how=[(0, False)], sd=[0.0]))
    return clusters
