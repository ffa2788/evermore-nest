"""Build a sparrow warm-start solution from an existing (e.g. TUKAmark) marker layout.
Each placed piece is matched to its item (same shape), its rotation (0/180) and translation are recovered
exactly, and sparrow then continues the search/compression from that layout."""
from shapely import affinity
from . import tuka

def solution_from_layout(inst, items, placed_polys, width_mm):
    """inst: sparrow instance (built by nest.build_instance); items: same list (with _nest_poly);
    placed_polys: marker-frame polygons (grain along X), y in [0, width]."""
    cands = []
    for k, P in enumerate(placed_polys):
        for i, it in enumerate(items):
            if abs(it["_nest_poly"].area - P.area) > 0.01 * P.area: continue
            for rot in inst["items"][i]["orientation"]["rotation"]["angles"]:
                q = affinity.rotate(it["_nest_poly"], rot, origin=(0, 0))
                c1, c2 = P.centroid, q.centroid
                q2 = affinity.translate(q, c1.x - c2.x, c1.y - c2.y)
                cands.append((q2.symmetric_difference(P).area / P.area, k, i, rot, c1.x - c2.x, c1.y - c2.y))
    cands.sort()
    left = {i: it["demand"] for i, it in enumerate(items)}; done = {}
    for rel, k, i, rot, tx, ty in cands:      # greedy best-match assignment that respects each item's demand
        if k in done or left[i] == 0 or rel > 0.01: continue
        done[k] = (i, rot, tx, ty); left[i] -= 1
    if len(done) != len(placed_polys) or any(left.values()):
        raise ValueError(f"could not match layout to items ({len(done)}/{len(placed_polys)} matched)")
    placed_items = [{"item_id": i, "transformation": {"rotation": float(rot), "translation": [float(tx), float(ty)]}}
                    for k, (i, rot, tx, ty) in sorted(done.items())]
    L = max(p.bounds[2] for p in placed_polys)
    dens = sum(p.area for p in placed_polys) / (L * width_mm)
    return {"strip_width": L, "layout": {"container_id": 0, "placed_items": placed_items, "density": dens}, "density": dens, "run_time_sec": 0}
