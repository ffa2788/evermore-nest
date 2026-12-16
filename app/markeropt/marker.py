"""Build one marker: pieces x ratio -> sparrow -> verified placements -> metrics + files."""
import os, json, math
from shapely import affinity
from . import tilt
from . import nest, export

IN = 25.4

def normalize(p):
    return affinity.translate(p, -p.bounds[0], -p.bounds[1])

def build_items(pieceset, ratio, merge_identical=True):
    """pieceset: {size: [dict(name, poly(mm, grain=+Y), qty)]}; ratio: {size: bundles}.
    Returns item list for nest.build_instance (with label queues)."""
    items = []
    for size, nb in ratio.items():
        if nb <= 0: continue
        for pc in pieceset[size]:
            q = pc.get("qty", 1) * nb
            p = normalize(pc["poly"])
            hit = None
            if merge_identical:
                for it in items:
                    if it["size"] == size and abs(it["poly"].area - p.area) < 1 and it["poly"].symmetric_difference(p).area < 1.0:
                        hit = it; break
            if hit:
                hit["demand"] += q; hit["labels"] += [f"{size} {pc['name']}"] * q
            else:
                items.append(dict(size=size, name=pc["name"], poly=p, demand=q, labels=[f"{size} {pc['name']}"] * q))
    return items

def run_marker(pieceset, ratio, width_mm, rotations, gap_mm, seconds, workdir, name, workers=2, seed=None, warm_layout=None, warm_builder=None):
    """warm_layout: optional list of marker-frame polygons of an existing marker (same pieces) to start from."""
    items = build_items(pieceset, ratio)
    inst = nest.build_instance(name, items, width_mm, rotations, gap_mm)
    warm = None
    if warm_layout is None and warm_builder is not None:
        warm_layout = warm_builder(items)     # may raise -> caller falls back to a cold start
    if warm_layout is not None:
        from . import warmstart
        warm = warmstart.solution_from_layout(inst, items, warm_layout, width_mm)
    sol, rt = nest.run_sparrow(inst, workdir, seconds, workers=workers, seed=seed, warm_solution=warm)
    pls = nest.parse_solution(sol, items)
    expected = {i: it["demand"] for i, it in enumerate(items)}
    ok, rep, length = nest.verify(pls, width_mm, expected)
    if gap_mm > 0:  # gap check: min distance between pieces
        from shapely.strtree import STRtree
        polys = [p["poly"] for p in pls]; tree = STRtree(polys); md = 1e9
        for i, p in enumerate(polys):
            for j in tree.query(p.buffer(gap_mm * 2)):
                if j > i: md = min(md, p.distance(polys[j]))
        rep["min_gap_mm"] = md
    counters = {}
    for pl in pls:
        it = items[pl["item"]]; k = counters.get(pl["item"], 0); counters[pl["item"]] = k + 1
        tl = tilt.tilt_of(pl["rot"]); pl["tilt"] = tl
        flipped = abs((pl["rot"] % 360) - 180) < 3
        pl["label"] = it["labels"][k] + (" R180" if flipped else "") + (f" T{tl:+.1f}" if abs(tl) > 1e-6 else "")
        pl["size"] = it["size"]
    area = sum(p["poly"].area for p in pls)
    garments = sum(ratio.values())
    res = dict(name=name, ratio=ratio, garments=garments, width_mm=width_mm, rotations=rotations, gap_mm=gap_mm,
               run_seconds=round(rt, 1), verified=ok, verify=rep, length_mm=length,
               piece_area_mm2=area, efficiency=area / (width_mm * length), sparrow_strip_width=sol["solution"]["strip_width"],
               n_pieces=len(pls))
    tl = [abs(p["tilt"]) for p in pls]
    res["tilt_max_abs_deg"] = round(max(tl) if tl else 0.0, 3); res["tilted_pieces"] = sum(1 for t in tl if t > 1e-6)
    res["length_in"] = length / IN; res["length_yd"] = length / IN / 36
    res["yd_per_garment"] = res["length_yd"] / garments
    res["m2_per_garment_cut"] = width_mm * length / 1e6 / garments
    return res, pls

def metrics_kg(res, gsm, full_width_mm):
    res["kg_per_garment_cut"] = res["m2_per_garment_cut"] * gsm / 1000
    res["m2_per_garment_full"] = full_width_mm * res["length_mm"] / 1e6 / res["garments"]
    res["kg_per_garment_full"] = res["m2_per_garment_full"] * gsm / 1000
    return res

def write_outputs(res, pls, outdir, title):
    os.makedirs(outdir, exist_ok=True)
    base = os.path.join(outdir, res["name"])
    L = math.ceil(res["length_mm"] * 40) / 40  # border on the 0.025 mm plotter grid, never shorter than pieces
    res["border_length_mm"] = L
    export.hpgl(pls, res["width_mm"], L, title, base + ".plt", style="pupd")
    export.hpgl(pls, res["width_mm"], L, title, base + "_LBtext.plt", style="lb")
    export.dxf(pls, res["width_mm"], L, title, base + ".dxf")
    export.preview(pls, res["width_mm"], res["length_mm"], title, png=base + ".png", svg=base + ".svg")
    v, _ = export.verify_hpgl(base + ".plt", res["width_mm"], L)
    v2, _ = export.verify_hpgl(base + "_LBtext.plt", res["width_mm"], L); v["lb_variant_ok"] = v2["ok"]
    export.render_hpgl_png(base + ".plt", base + "_plt_render.png", res["name"])
    from . import tuka
    outl, _ = tuka.closed_outlines(base + ".plt", min_area_mm2=5000.0)
    outl = [p for p in outl if not (abs(p.area - 10000) < 1)]
    pcs = [p for p in outl if abs(p.area - res["width_mm"] * L) > 1.0]   # drop marker border if present
    v["pieces_read_back"] = len(pcs); v["piece_area_read_back_mm2"] = sum(p.area for p in pcs)
    v["piece_area_rel_err"] = abs(v["piece_area_read_back_mm2"] - res["piece_area_mm2"]) / res["piece_area_mm2"]
    v["ok"] = v["ok"] and len(pcs) == res["n_pieces"] and v["piece_area_rel_err"] < 1e-4
    res["hpgl_verify"] = v
    json.dump(dict(res=res, placements=[dict(label=p["label"], item=p["item"], rot=p["rot"], tx=p["tx"], ty=p["ty"],
                                             coords=list(p["poly"].exterior.coords)) for p in pls]),
              open(base + ".json", "w"), default=str)
    return dict(plt=base + ".plt", plt_lb=base + "_LBtext.plt", dxf=base + ".dxf", png=base + ".png", svg=base + ".svg", plt_png=base + "_plt_render.png", json=base + ".json")
