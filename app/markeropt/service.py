"""High-level jobs used by the web app and CLI: upload-compare and demand (cut-order planning)."""
import os, json, math, time, uuid
from concurrent.futures import ThreadPoolExecutor
from shapely import affinity
from . import importer, marker, tuka, cutplan, export, report, tilt

IN = 25.4

def _groups_from_placed(polys):
    """Group placed marker pieces (grain along X) into identical shapes; mirror images kept separate."""
    cl = tuka.cluster(polys)
    groups = []
    for k, c in enumerate(cl):
        sub = {}
        for i, how in zip(c["members"], c["how"]): sub.setdefault(how[1], []).append((i, how))
        for mir, mem in sub.items():
            i, how = max(mem, key=lambda t: polys[t[0]].area)
            q = affinity.rotate(polys[i], -how[0], origin="centroid")
            if how[1]: q = affinity.scale(q, 1, -1, origin="centroid")
            if mir: q = affinity.scale(q, 1, -1, origin="centroid")
            groups.append(dict(name=f"P{k+1}{'m' if mir else ''}", poly=tuka.norm(q), count=len(mem)))
    return groups

def upload_compare(path, outdir, width_in=None, rotations=(0, 180), gap_mm=0.0, seconds=120, gsm=145.0,
                   full_width_in=None, units=None, log=print, tilt_deg=0, seed=None):
    os.makedirs(outdir, exist_ok=True)
    base_rotations = list(rotations); rotations = tilt.expand(base_rotations, tilt_deg)
    if tilt_deg: log(f"tilt +/-{tilt_deg} deg: rotations {rotations}")
    imp = importer.import_file(path, units=units)
    pcs = imp["pieces"]
    if not pcs: raise ValueError("no closed piece outlines found in file")
    polys = [p["poly"] for p in pcs]
    if imp["marker"]:
        ox, oy = imp["marker"]["origin"]; polys = [affinity.translate(p, -ox, -oy) for p in polys]
    from shapely.ops import unary_union
    b = unary_union(polys).bounds
    polys = [affinity.translate(p, -b[0], -b[1]) for p in polys]
    ext_len = b[2] - b[0]; ext_w = b[3] - b[1]
    W = width_in * IN if width_in else (imp["marker"]["width_mm"] if imp["marker"] else ext_w)
    if ext_w > W + 0.5: raise ValueError(f"pieces span {ext_w/IN:.2f} in across, wider than the width {W/IN:.2f} in")
    A = sum(p.area for p in polys)
    manual = dict(length_mm=ext_len, length_in=ext_len / IN, width_mm=W, efficiency=A / (W * ext_len), n_pieces=len(polys),
                  piece_area_mm2=A, units_note=imp["units_note"])
    log(f"read {len(polys)} pieces, manual marker {ext_len/IN:.3f} in, eff {manual['efficiency']*100:.2f}%")
    groups = _groups_from_placed(polys)
    ps = {"ALL": [dict(name=g["name"], poly=tuka.norm(affinity.rotate(g["poly"], 90, origin=(0, 0))), qty=g["count"]) for g in groups]}
    name = "optimized_" + os.path.splitext(os.path.basename(path))[0][:40]
    try:   # warm start from the uploaded layout itself -> result can only be as long or shorter
        res, pls = marker.run_marker(ps, {"ALL": 1}, W, list(rotations), gap_mm, seconds, os.path.join(outdir, "run"), name, warm_layout=polys, seed=seed)
        log("re-nested starting from the uploaded layout (warm start) and compressed")
        start = "warm"
    except Exception as e:
        log(f"warm start not possible ({e}); cold start")
        res, pls = marker.run_marker(ps, {"ALL": 1}, W, list(rotations), gap_mm, seconds, os.path.join(outdir, "run"), name, seed=seed)
        start = "cold"
    marker.metrics_kg(res, gsm, (full_width_in or (W / IN + 2)) * IN)
    res["tilt_deg"] = tilt_deg; res["base_rotations"] = base_rotations; res["start"] = start
    for pl in pls: pl["label"] = pl["label"].replace("ALL ", "")
    title = f"OPTIMIZED {os.path.basename(path)} | W {W/IN:.2f}in | eff {res['efficiency']*100:.2f}% | len {res['length_in']:.3f}in" + (f" | tilt +/-{tilt_deg:g}deg max {res['tilt_max_abs_deg']:.1f}" if tilt_deg else "")
    files = marker.write_outputs(res, pls, outdir, title)
    man_pl = [dict(poly=p, label="", size="") for p in polys]
    export.preview(man_pl, W, ext_len, f"UPLOADED (manual) | len {ext_len/IN:.3f} in | eff {manual['efficiency']*100:.2f}%", png=os.path.join(outdir, "manual.png"))
    saved = (ext_len - res["length_mm"]) / ext_len
    if res["length_mm"] > ext_len:   # never recommend a longer marker than the uploaded one
        log(f"NESTOR result {res['length_in']:.3f} in is longer than the uploaded marker {ext_len/IN:.3f} in: no improvement, original stays best")
    out = dict(manual=manual, optimized=res, files=files, manual_png=os.path.join(outdir, "manual.png"),
               fabric_saved_pct=saved * 100, improved=bool(res["length_mm"] < ext_len), best="optimized" if res["length_mm"] < ext_len else "uploaded", area_note="efficiency = piece area / (width x length); same piece area on both sides")
    json.dump(out, open(os.path.join(outdir, "result.json"), "w"), default=str, indent=1)
    report.upload_report(out, outdir)
    return out

def _allocate(markers, avail, parallel, floor=20.0):
    """Time per marker (s): proportional to fabric the marker will cut (plies x length), so a 200-ply marker gets far more than a 1-ply one;
    scaled so the longest-processing-time schedule on `parallel` slots fits in `avail` seconds."""
    n = len(markers)
    w = [max(1.0, m["total_plies"] * m["Lhat_mm"]) for m in markers]
    t = [max(floor, min(avail, n * avail * x / sum(w))) for x in w]
    for _ in range(8):
        slots = [0.0] * min(parallel, n)
        for i in sorted(range(n), key=lambda i: -t[i]):
            k = slots.index(min(slots)); slots[k] += t[i]
        mk = max(slots)
        if mk <= avail + 1: break
        t = [max(floor * 0.5, x * avail / mk) for x in t]
    return [int(x) for x in t]

def demand_plan(pieceset, demand, outdir, width_in, full_width_in, gsm=145.0, lmax_m=11.0, pmax=225,
                over_pct=2.0, under_pct=0.0, rotations=(0, 180), gap_mm=0.0, seconds=180, probe_seconds=30,
                parallel=4, workers=2, target_eff=0.90, log=print, style="EVM-6210", tilt_deg=0, max_bundles=30, table_m=24.0,
                budget_s=None, min_plies=5, use_library=True, mpo=None):
    """lmax_m = max MARKER length (shorter than the table so the plant can spread one lay while cutting another); table_m = info.
    pmax = max plies in one spread (tendido), not a cap on a marker: the same marker may be repeated across several spreads.
    budget_s: total wall-clock budget for the whole job (probes + planning + nesting + exports). Per-marker time is then scaled by plies.
    If None, every marker gets `seconds` (old behaviour). over_pct = overcut tolerance per size (%); min_plies avoids tiny remainder markers."""
    from . import library
    t_job = time.time()
    os.makedirs(outdir, exist_ok=True)
    base_rotations = list(rotations); rotations = tilt.expand(base_rotations, tilt_deg)
    if tilt_deg: log(f"tilt +/-{tilt_deg} deg: rotations {rotations}")
    W = width_in * IN; Lmax = lmax_m * 1000
    if lmax_m > table_m: raise ValueError(f"max marker length {lmax_m} m is longer than the table ({table_m} m)")
    demand = {s: int(v) for s, v in demand.items() if int(v) > 0}
    missing = [s for s in demand if s not in pieceset]
    if missing: raise ValueError(f"no pattern pieces for sizes {missing}")
    lib = library.load(style, width_in) if (use_library and gap_mm == 0) else []
    log(f"library: {len(lib)} proven layout(s) for {library.style_key(style)} {width_in}in: " + ", ".join(f"{library.ratio_key(e['ratio'])} {e['length_mm']/IN:.2f}in {e['efficiency']*100:.2f}%" for e in lib))
    # 1) probe efficiency vs marker size with real quick nests (baseline curve for ratios not in the library)
    probes = []
    areas = {s: cutplan.garment_area(pieceset, s) for s in demand}
    mean_a = sum(demand[s] * areas[s] for s in demand) / sum(demand.values())
    Bguess = max(2, int(Lmax * W * 0.88 // mean_a))
    if max_bundles: Bguess = max(2, min(Bguess, int(max_bundles)))   # garments per marker cap (default 30 = 2.5 dozen)
    log(f"table {table_m} m, max marker length {lmax_m} m, max plies per spread {pmax}, marker cap {Bguess} garments, overcut tolerance {over_pct}%, min plies per marker {min_plies}")
    for b in sorted({2, max(2, Bguess // 2), Bguess}):
        probes.append(cutplan.proportional(b, demand))
    red, _g = cutplan.reduced_ratio(demand)
    if red and 0 < sum(red.values()) <= Bguess and red not in probes:
        probes.append(red)   # measure the exact order ratio so a repeated single scale is scored fairly
    def nest(args):
        r, secs, nm = args[:3]
        wb = None; how = "cold"
        if lib and not tilt_deg and not (len(args) > 3 and args[3]):
            ex = library.exact(lib, r)
            if ex: wb = lambda items, ex=ex: library.exact_layout(ex); how = "library"
            else:
                nb, d = library.nearest(lib, r)
                if nb is not None and d <= library.MAX_NEAR:
                    wb = lambda items, nb=nb: library.near_layout(nb, items, W, log=log); how = f"near(d={d})"
        wd = os.path.join(outdir, "runs", nm)
        try:
            res, pls = marker.run_marker(pieceset, r, W, list(rotations), gap_mm, secs, wd, nm, workers=workers, warm_builder=wb)
        except Exception as e:
            if wb is None: raise
            log(f"{nm}: warm start failed ({str(e)[:80]}); cold start"); how = "cold"
            res, pls = marker.run_marker(pieceset, r, W, list(rotations), gap_mm, secs, wd, nm, workers=workers)
        res["start"] = how
        log(f"{nm}: {res['length_mm']/1000:.3f} m, {res['efficiency']*100:.2f}% ({how}, {res['run_seconds']:.0f}s budget {secs}s)")
        return res, pls
    log(f"probing nest efficiency with {len(probes)} quick markers ({probe_seconds}s each)")
    with ThreadPoolExecutor(parallel) as ex_:
        pr = list(ex_.map(lambda a: nest(a), [(r, probe_seconds, f"probe{i}", True) for i, r in enumerate(probes)]))
    pts = [(sum(r.values()), res["efficiency"]) for r, (res, _) in zip(probes, pr)]
    log("probe efficiencies: " + ", ".join(f"{b} bundles -> {e*100:.2f}%" for b, e in pts))
    base_fn = cutplan.fit_eff(pts)
    def eff_fn(r): return library.estimate(lib, r, base_fn(sum(r.values())))[0]
    extra = library.neighbours(lib, list(demand), Bguess + 4) if lib else []
    maxb = Bguess; final = None; cache = {}      # cache: ratio key -> (res, pls): nests are never repeated or thrown away when re-planning
    for it in range(3):
        lib = library.load(style, width_in) if (use_library and gap_mm == 0) else []     # includes layouts measured so far in this job
        def eff_fn(r): return library.estimate(lib, r, base_fn(sum(r.values())))[0]
        def measured(r): return library.exact(lib, r) is not None
        extra = library.neighbours(lib, list(demand), Bguess + 4) if lib else []
        sol = cutplan.solve(demand, pieceset, W, Lmax, pmax, eff_fn, over_pct, under_pct, max_bundles=maxb, extra_ratios=extra, min_plies=min_plies, is_measured=measured)
        log(f"plan iteration {it+1}: {len(sol['markers'])} markers, cut {sol['cut']} ({sol['status']}, {sol['n_candidates']} candidates, min plies {sol['min_plies']})")
        alt = sol.get("single_scale")
        plans = [sol["markers"]]
        if alt and [library.ratio_key(m["ratio"]) for m in alt] != [library.ratio_key(m["ratio"]) for m in sol["markers"]]:
            plans.append(alt)
            log(f"  also evaluating single repeated scale {library.ratio_key(alt[0]['ratio'])} x {alt[0]['total_plies']} plies in spreads {'+'.join(map(str, alt[0]['lays']))}")
        # Nest every marker that either plan needs, then keep the plan with lower real fabric (ties: fewer markers).
        need = []
        seen_keys = set()
        for plan in plans:
            for m in plan:
                k = library.ratio_key(m["ratio"])
                if k not in seen_keys:
                    seen_keys.add(k); need.append(m)
        new_ms = [m for m in need if library.ratio_key(m["ratio"]) not in cache or cache[library.ratio_key(m["ratio"])][0]["length_mm"] > Lmax]
        secs_list = []
        if budget_s:
            avail = budget_s - (time.time() - t_job) - (25 + 10 * len(need))
            avail *= 0.8 if it == 0 else 1.0
            secs_list = _allocate(new_ms, max(45.0, avail), parallel) if new_ms else []
        else:
            secs_list = [seconds] * len(new_ms)
        jobs = []
        for m, t_ in zip(new_ms, secs_list):
            e_, src = library.estimate(lib, m["ratio"], base_fn(m["bundles"])); m["planned_eff"] = e_; m["planned_src"] = src; m["secs"] = t_
            log(f"  nest {library.ratio_key(m['ratio'])}: {m['bundles']} garments x {m['total_plies']} plies in {len(m['lays'])} spread(s) {'+'.join(map(str, m['lays']))}, planned eff {e_*100:.2f}% ({src}), time {t_}s")
            jobs.append((m["ratio"], t_, f"i{it}-{library.ratio_key(m['ratio'])}"))
        order = sorted(range(len(jobs)), key=lambda i: -jobs[i][1])
        with ThreadPoolExecutor(parallel) as ex_:
            done = list(ex_.map(lambda i: nest(jobs[i]), order))
        for i, rr in zip(order, done):
            cache[library.ratio_key(new_ms[i]["ratio"])] = rr
            try: library.save(style, width_in, new_ms[i]["ratio"], rr[0], rr[1], rotations, gap_mm, tilt_deg)
            except Exception as e: log(f"library save failed: {e}")
        def realise(plan):
            nested = []
            for k, m in enumerate(plan):
                res, pls = cache[library.ratio_key(m["ratio"])]
                res = dict(res); res["name"] = f"M{k+1}"; nested.append((res, pls))
            fabric = sum(nested[k][0]["length_mm"] * plan[k]["total_plies"] for k in range(len(plan)))
            eff = sum(nested[k][0]["efficiency"] * nested[k][0]["length_mm"] * plan[k]["total_plies"] for k in range(len(plan))) / max(fabric, 1e-9)
            return nested, fabric, eff
        best_plan, best_nested, best_fab, best_eff = None, None, None, None
        for plan in plans:
            nested, fabric, eff = realise(plan)
            too_long = any(res["length_mm"] > Lmax for res, _ in nested)
            log(f"  candidate plan: {len(plan)} marker(s), real fabric {fabric/1000:.3f} m, weighted eff {eff*100:.2f}%" + (" [marker longer than limit]" if too_long else ""))
            if too_long and best_plan is not None: continue
            if best_plan is None or cutplan.prefer_real_plan(fabric, plan, eff, best_fab, best_plan, best_eff, demand, min_plies):
                best_plan, best_nested, best_fab, best_eff = plan, nested, fabric, eff
        sol = dict(sol, markers=best_plan, cut={s: sum(m["ratio"].get(s, 0) * m["total_plies"] for m in best_plan) for s in demand})
        nested = best_nested
        log(f"  selected {len(best_plan)} marker(s), real fabric {best_fab/1000:.3f} m, weighted eff {best_eff*100:.2f}%")
        too_long = [res for res, _ in nested if res["length_mm"] > Lmax]
        final = (sol, nested)
        if not too_long: break
        if budget_s and budget_s - (time.time() - t_job) < 150:
            log(f"{len(too_long)} marker(s) longer than the max marker length and no time left to re-plan: reported as outside the limit"); break
        maxb = Bguess
        log(f"{len(too_long)} marker(s) longer than the max marker length ({Lmax/1000:.2f} m); measured efficiencies stored, re-planning")
    sol, nested = final
    rows = []
    for k, (m, (res, pls)) in enumerate(zip(sol["markers"], nested)):
        marker.metrics_kg(res, gsm, full_width_in * IN)
        ratio_s = " ".join(f"{s}:{v}" for s, v in m["ratio"].items())
        title = f"{style} M{k+1} | {ratio_s} | W {width_in}in | eff {res['efficiency']*100:.2f}% | plies {m['total_plies']} in {len(m['lays'])} spread(s) {'+'.join(map(str, m['lays']))}"
        files = marker.write_outputs(res, pls, outdir, title)
        if mpo and files.get("dxf"):   # MPO as DXF header metadata only (custom drawing property); nothing added to the .plt
            try:
                import ezdxf
                _p = files["dxf"] if os.path.isabs(files["dxf"]) else os.path.join(outdir, files["dxf"])
                _d = ezdxf.readfile(_p); _d.header.custom_vars.append("MPO", str(mpo)); _d.header.custom_vars.append("NEST_MARKER", f"M{k+1}"); _d.saveas(_p)
            except Exception as e: log(f"MPO metadata not written to DXF: {e}")
        tot_len_m = res["length_mm"] / 1000 * m["total_plies"]
        rows.append(dict(marker=f"M{k+1}", ratio=ratio_s, bundles=m["bundles"], plies_total=m["total_plies"], lays=m["lays"],
                         length_m=res["length_mm"] / 1000, length_yd=res["length_yd"], efficiency_pct=res["efficiency"] * 100,
                         meets_target=res["efficiency"] >= target_eff, within_table=res["length_mm"] <= Lmax,
                         fabric_m=tot_len_m, fabric_yd=tot_len_m / 0.9144, fabric_m2_cut=tot_len_m * W / 1000,
                         fabric_m2_full=tot_len_m * full_width_in * IN / 1000,
                         fabric_kg_full=tot_len_m * full_width_in * IN / 1000 * gsm / 1000,
                         garments=m["bundles"] * m["total_plies"], verified=res["verified"] and res["hpgl_verify"]["ok"], files=files,
                         run_seconds=res["run_seconds"], start=res.get("start"), planned_eff_pct=m.get("planned_eff", 0) * 100, planned_src=m.get("planned_src"), budget_s_marker=m.get("secs"), tilt_deg=tilt_deg, tilt_max_abs_deg=res.get("tilt_max_abs_deg", 0)))
    G = sum(r["garments"] for r in rows)
    tot = dict(garments=G, demand=sum(demand.values()), fabric_m=sum(r["fabric_m"] for r in rows),
               fabric_yd=sum(r["fabric_yd"] for r in rows), fabric_m2_full=sum(r["fabric_m2_full"] for r in rows),
               fabric_kg_full=sum(r["fabric_kg_full"] for r in rows))
    tot["kg_per_garment"] = tot["fabric_kg_full"] / G; tot["yd_per_garment"] = tot["fabric_yd"] / G
    tot["weighted_efficiency_pct"] = sum(r["efficiency_pct"] * r["fabric_m"] for r in rows) / tot["fabric_m"]
    tot["wall_seconds"] = round(time.time() - t_job)
    out = dict(mpo=mpo, demand=demand, cut=sol["cut"], markers=rows, totals=tot, probes=pts,
               settings=dict(width_in=width_in, full_width_in=full_width_in, gsm=gsm, table_m=table_m, lmax_m=lmax_m, marker_max_m=lmax_m, pmax=pmax, over_pct=over_pct,
                             under_pct=under_pct, rotations=list(rotations), base_rotations=base_rotations, tilt_deg=tilt_deg, max_bundles=Bguess, gap_mm=gap_mm, seconds=seconds, budget_s=budget_s, min_plies=min_plies, use_library=bool(lib), target_eff=target_eff, mpo=mpo))
    json.dump(out, open(os.path.join(outdir, "result.json"), "w"), default=str, indent=1)
    report.cutplan_report(out, outdir, f"{style} · MPO # {mpo}" if mpo else style)
    return out
