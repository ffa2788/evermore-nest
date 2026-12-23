"""Cut-order planning (COP): choose marker size-ratios and plies to cover a production demand with minimum fabric.

Model (integer program, solved with HiGHS):
  candidate markers r (size ratios) generated from the demand mix; x_r = total plies on marker r (integer),
  z_r = number of spreads/lays of marker r (integer). pmax is the maximum plies in ONE spread, not a cap
  on the marker: x_r <= pmax * z_r, so the same marker may be repeated across several spreads
  (example: 269 plies -> spreads of 135 + 134 when pmax = 225).
  y_r = marker used (binary).
  cut_s = sum_r r_s * x_r  within [d_s*(1-under), d_s*(1+over)]
  minimise  sum_r x_r * Lhat_r  +  lay_penalty * sum z_r  +  marker_penalty * sum y_r
  Lhat_r = estimated marker length = garment area of r / (W * e(b)), e(b) fitted from quick real nests
  (probe markers), so the plan prefers long, mixed (big + small size) markers which nest better.
  Constraint: Lhat_r <= max marker length.
After the MIP, the planner also scores every candidate as a single scale repeated across spreads and
keeps that plan when it uses less fabric, or the same fabric with fewer distinct markers / no tiny residual.
After solving, every chosen marker is nested for real; markers that come out longer than the limit are
re-planned with a tighter capacity.
"""
import math, itertools
import highspy

def garment_area(pieceset, s):
    return sum(pc["poly"].area * pc.get("qty", 1) for pc in pieceset[s])

def proportional(b, weights):
    tot = sum(weights.values())
    raw = {s: b * w / tot for s, w in weights.items()}
    r = {s: int(math.floor(v)) for s, v in raw.items()}
    for s in sorted(raw, key=lambda s: raw[s] - r[s], reverse=True)[: b - sum(r.values())]: r[s] += 1
    return {s: v for s, v in r.items() if v > 0}

def split_spreads(total_plies, pmax):
    """Split a marker's total plies into spreads of at most pmax. 269 @ 225 -> [135, 134]; 200 @ 225 -> [200]."""
    pmax = max(1, int(pmax)); total_plies = int(total_plies)
    if total_plies <= 0: return []
    n = max(1, math.ceil(total_plies / pmax))
    return [total_plies // n + (1 if k < total_plies % n else 0) for k in range(n)]

def reduced_ratio(demand):
    """Smallest integer size mix proportional to the order, plus the ply count of that mix (GCD of quantities)."""
    vals = [int(v) for v in demand.values() if int(v) > 0]
    if not vals: return {}, 0
    g = vals[0]
    for v in vals[1:]: g = math.gcd(g, v)
    return {s: int(demand[s]) // g for s in demand if int(demand[s]) > 0}, g

def plies_to_cover(ratio, demand, over_pct=2.0, under_pct=0.0):
    """Fewest plies of one ratio that cover every demanded size within under/over tolerance. None if impossible."""
    sizes = [s for s, d in demand.items() if int(d) > 0]
    if not sizes or any(int(ratio.get(s, 0)) <= 0 for s in sizes): return None
    lo, hi = 1, None
    for s in sizes:
        r = int(ratio[s]); d = int(demand[s])
        min_cut = math.ceil(d * (1 - under_pct / 100.0) - 1e-12)
        max_cut = math.floor(d * (1 + over_pct / 100.0) + 1e-12)
        lo = max(lo, math.ceil(min_cut / r) if r else 10**9)
        hi_s = max_cut // r
        hi = hi_s if hi is None else min(hi, hi_s)
    if hi is None or lo > hi: return None
    return int(lo)

def candidates(demand, B, max_small=4):
    sizes = [s for s in demand if demand[s] > 0]
    C = set()
    def add(r):
        r = {s: v for s, v in r.items() if v > 0}
        if r and sum(r.values()) <= B: C.add(tuple(sorted(r.items())))
    for b in range(1, B + 1):                                 # demand mix at every marker size that fits
        add(proportional(b, {s: demand[s] for s in sizes}))
    for b in range(max(1, B - 5), B + 1):
        base = proportional(b, {s: demand[s] for s in sizes}); add(base)
        for a, c in itertools.permutations(sizes, 2):     # move one bundle a -> c
            r = dict(base); 
            if r.get(a, 0) > 0: r[a] -= 1; r[c] = r.get(c, 0) + 1; add(r)
        for k in (2, 3, 4):                                # subsets (mix of big and small sizes)
            for sub in itertools.combinations(sizes, k):
                add(proportional(b, {s: demand[s] for s in sub}))
                add(proportional(b, {s: 1 for s in sub}))
    for b in range(1, min(max_small, B) + 1):              # small markers for exact remainders
        for combo in itertools.combinations_with_replacement(sizes, b):
            r = {}
            for s in combo: r[s] = r.get(s, 0) + 1
            add(r)
    red, _g = reduced_ratio(demand)
    if red:
        k = 1
        while sum(red.values()) * k <= B:                 # exact order ratio and integer multiples (5:4:2:1, 10:8:4:2, ...)
            add({s: v * k for s, v in red.items()}); k += 1
    return [dict(c) for c in C]

def _marker_row(c, plies, pmax):
    lays = split_spreads(plies, pmax)
    return dict(ratio=c["ratio"], bundles=c["bundles"], total_plies=int(plies), lays=lays, Lhat_mm=c["Lhat"])

def _plan_score(markers, demand, min_plies):
    """Lower is better: fabric first, then distinct markers, tiny residuals, overcut, spreads."""
    fabric = sum(m["total_plies"] * m["Lhat_mm"] for m in markers)
    n_mark = len(markers)
    tiny = sum(1 for m in markers if m["total_plies"] < max(min_plies, 10))
    cut = {s: sum(m["ratio"].get(s, 0) * m["total_plies"] for m in markers) for s in demand}
    over = sum(max(0, cut.get(s, 0) - demand[s]) for s in demand)
    spreads = sum(len(m["lays"]) for m in markers)
    return (fabric, n_mark, tiny, over, spreads)

def prefer_real_plan(fabric_a, markers_a, eff_a, fabric_b, markers_b, eff_b, demand, min_plies=5, fabric_tie_pct=0.25):
    """True if plan A is better than plan B after real nesting.
    Lower fabric wins. When fabric differs by at most fabric_tie_pct, prefer fewer markers,
    then fewer tiny residual markers, then higher efficiency, then less overcut."""
    def stats(markers):
        n_mark = len(markers)
        tiny = sum(1 for m in markers if m["total_plies"] < max(min_plies, 10))
        cut = {s: sum(m["ratio"].get(s, 0) * m["total_plies"] for m in markers) for s in demand}
        over = sum(max(0, cut.get(s, 0) - demand[s]) for s in demand)
        return n_mark, tiny, over
    if fabric_a < fabric_b * (1 - fabric_tie_pct / 100.0): return True
    if fabric_b < fabric_a * (1 - fabric_tie_pct / 100.0): return False
    na, ta, oa = stats(markers_a); nb, tb, ob = stats(markers_b)
    if na != nb: return na < nb
    if ta != tb: return ta < tb
    if abs(eff_a - eff_b) > 1e-9: return eff_a > eff_b
    if oa != ob: return oa < ob
    return fabric_a < fabric_b

def _single_scale_plans(cands, demand, pmax, over_pct, under_pct):
    plans = []
    for c in cands:
        plies = plies_to_cover(c["ratio"], demand, over_pct, under_pct)
        if plies is None: continue
        plans.append([_marker_row(c, plies, pmax)])
    return plans

def solve(demand, pieceset, width_mm, lmax_mm, pmax, eff_fn, over_pct=2.0, under_pct=0.0,
          lay_penalty_mm=500.0, marker_penalty_mm=5000.0, max_bundles=None, time_limit=40, extra_ratios=(), min_plies=5, is_measured=None):
    """eff_fn(ratio dict) -> expected nesting efficiency (measured/library value or estimate).
    extra_ratios: additional candidate ratios (e.g. stored layouts and their neighbours).
    pmax: maximum plies in one spread (tendido). A marker may use more plies than pmax by repeating across spreads.
    min_plies: a marker that is used must have at least this many plies (avoids tiny remainder markers); relaxed to 1 if infeasible."""
    pmax = max(1, int(pmax))
    areas = {s: garment_area(pieceset, s) for s in demand if demand[s] > 0}
    mean_a = sum(demand[s] * areas[s] for s in areas) / sum(demand[s] for s in areas)
    B = max_bundles or max(1, int(lmax_mm * width_mm * eff_fn(proportional(20, demand)) // mean_a) + 1)
    cands = []
    allr = list(candidates(demand, B)); seen = {tuple(sorted(r.items())) for r in allr}
    red, _g = reduced_ratio(demand)
    if red and tuple(sorted(red.items())) not in seen:
        seen.add(tuple(sorted(red.items()))); allr.append(red)
    for r in extra_ratios:
        r = {s: v for s, v in r.items() if v > 0 and s in areas}
        if r and sum(r.values()) <= B + 4 and tuple(sorted(r.items())) not in seen: seen.add(tuple(sorted(r.items()))); allr.append(r)
    for r in allr:
        b = sum(r.values()); A = sum(areas[s] * k for s, k in r.items())
        L = A / (width_mm * eff_fn(r))
        if L <= lmax_mm * (1.0 if (is_measured and is_measured(r)) else 0.985): cands.append(dict(ratio=r, bundles=b, area=A, Lhat=L))
    D = sum(demand.values()); ZU = math.ceil(D / pmax) + 1
    # x_r is total plies of the marker and may exceed pmax; z_r spreads absorb the physical per-spread cap.
    x_ub = max(D, max((plies_to_cover(c["ratio"], demand, over_pct, under_pct) or 0) for c in cands) if cands else D)
    for mp in ([min_plies, 1] if min_plies > 1 else [1]):
        h = highspy.Highs(); h.setOptionValue("output_flag", False); h.setOptionValue("time_limit", float(time_limit))
        h.setOptionValue("mip_rel_gap", 0.0005)
        x = [h.addIntegral(lb=0, ub=x_ub) for _ in cands]
        z = [h.addIntegral(lb=0, ub=max(ZU, math.ceil(x_ub / pmax) + 1)) for _ in cands]
        y = [h.addBinary() for _ in cands]
        for i in range(len(cands)):
            h.addConstr(x[i] - pmax * z[i] <= 0)          # per spread, not per marker
            h.addConstr(z[i] - max(ZU, math.ceil(x_ub / pmax) + 1) * y[i] <= 0)
            h.addConstr(x[i] - mp * y[i] >= 0)
        for s in areas:
            cut = sum(c["ratio"].get(s, 0) * x[i] for i, c in enumerate(cands) if c["ratio"].get(s, 0))
            h.addConstr(cut >= math.ceil(demand[s] * (1 - under_pct / 100.0)))
            h.addConstr(cut <= math.floor(demand[s] * (1 + over_pct / 100.0)))
        obj = sum(c["Lhat"] * x[i] for i, c in enumerate(cands)) + lay_penalty_mm * sum(z) + marker_penalty_mm * sum(y)
        h.minimize(obj)
        st = str(h.getModelStatus())
        xv = [h.val(v) for v in x]
        if any(v > 0.5 for v in xv) and "nfeasible" not in st: break
    plan = []
    if any(v > 0.5 for v in xv) and "nfeasible" not in st:
        for i, c in enumerate(cands):
            xi = int(round(xv[i]))
            if xi <= 0: continue
            plan.append(_marker_row(c, xi, pmax))
    # Compare the MIP split against every feasible single scale repeated across spreads.
    best = plan
    best_score = _plan_score(best, demand, min_plies) if best else None
    singles = _single_scale_plans(cands, demand, pmax, over_pct, under_pct)
    best_single = None; best_single_score = None
    for alt in singles:
        sc = _plan_score(alt, demand, min_plies)
        if best_single_score is None or sc < best_single_score:
            best_single, best_single_score = alt, sc
        if best_score is None or sc < best_score:
            best, best_score = alt, sc
    if not best:
        raise RuntimeError(f"no feasible cut plan ({st}); relax over/under-cut tolerance or plies")
    cut = {s: sum(p["ratio"].get(s, 0) * p["total_plies"] for p in best) for s in demand}
    return dict(markers=best, cut=cut, status=st, n_candidates=len(cands), bundle_cap=B, min_plies=mp, pmax=pmax,
                single_scale=best_single)

def fit_eff(points):
    """points: [(bundles, efficiency)] from real nests -> e(b) = a - c/b (least squares), clipped to [0.5, 0.95]."""
    if len(points) == 1:
        b0, e0 = points[0]; return lambda b: max(0.5, min(0.95, e0))
    import numpy as np
    B = np.array([1.0 / p[0] for p in points]); E = np.array([p[1] for p in points])
    A = np.c_[np.ones_like(B), -B]; (a, c), *_ = np.linalg.lstsq(A, E, rcond=None)
    c = max(0.0, c)
    return lambda b: max(0.5, min(0.95, a - c / max(1, b)))
