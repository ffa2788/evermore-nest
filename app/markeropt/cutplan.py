"""Cut-order planning (COP): choose marker size-ratios and plies to cover a production demand with minimum fabric.

Model (integer program, solved with HiGHS via PuLP):
  candidate markers r (size ratios) generated from the demand mix; x_r = total plies on marker r (integer),
  z_r = number of lays of marker r (integer, x_r <= pmax*z_r), y_r = marker used (binary).
  cut_s = sum_r r_s * x_r  within [d_s*(1-under), d_s*(1+over)]
  minimise  sum_r x_r * Lhat_r  +  lay_penalty * sum z_r  +  marker_penalty * sum y_r
  Lhat_r = estimated marker length = garment area of r / (W * e(b)), e(b) fitted from quick real nests
  (probe markers), so the plan prefers long, mixed (big + small size) markers which nest better.
  Constraint: Lhat_r <= max table length.
After solving, every chosen marker is nested for real; markers that come out longer than the table are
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

def candidates(demand, B, max_small=4):
    sizes = [s for s in demand if demand[s] > 0]
    C = set()
    def add(r):
        r = {s: v for s, v in r.items() if v > 0}
        if r and sum(r.values()) <= B: C.add(tuple(sorted(r.items())))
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
    return [dict(c) for c in C]

def solve(demand, pieceset, width_mm, lmax_mm, pmax, eff_fn, over_pct=2.0, under_pct=0.0,
          lay_penalty_mm=500.0, marker_penalty_mm=5000.0, max_bundles=None, time_limit=40, extra_ratios=(), min_plies=5, is_measured=None):
    """eff_fn(ratio dict) -> expected nesting efficiency (measured/library value or estimate).
    extra_ratios: additional candidate ratios (e.g. stored layouts and their neighbours).
    min_plies: a marker that is used must have at least this many plies (avoids tiny remainder markers); relaxed to 1 if infeasible."""
    areas = {s: garment_area(pieceset, s) for s in demand if demand[s] > 0}
    mean_a = sum(demand[s] * areas[s] for s in areas) / sum(demand[s] for s in areas)
    B = max_bundles or max(1, int(lmax_mm * width_mm * eff_fn(proportional(20, demand)) // mean_a) + 1)
    cands = []
    allr = list(candidates(demand, B)); seen = {tuple(sorted(r.items())) for r in allr}
    for r in extra_ratios:
        r = {s: v for s, v in r.items() if v > 0 and s in areas}
        if r and sum(r.values()) <= B + 4 and tuple(sorted(r.items())) not in seen: seen.add(tuple(sorted(r.items()))); allr.append(r)
    for r in allr:
        b = sum(r.values()); A = sum(areas[s] * k for s, k in r.items())
        L = A / (width_mm * eff_fn(r))
        if L <= lmax_mm * (1.0 if (is_measured and is_measured(r)) else 0.985): cands.append(dict(ratio=r, bundles=b, area=A, Lhat=L))
    D = sum(demand.values()); ZU = math.ceil(D / pmax) + 1
    for mp in ([min_plies, 1] if min_plies > 1 else [1]):
        h = highspy.Highs(); h.setOptionValue("output_flag", False); h.setOptionValue("time_limit", float(time_limit))
        h.setOptionValue("mip_rel_gap", 0.0005)
        x = [h.addIntegral(lb=0, ub=D) for _ in cands]
        z = [h.addIntegral(lb=0, ub=ZU) for _ in cands]
        y = [h.addBinary() for _ in cands]
        for i in range(len(cands)):
            h.addConstr(x[i] - pmax * z[i] <= 0)
            h.addConstr(z[i] - ZU * y[i] <= 0)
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
    if not any(v > 0.5 for v in xv):
        raise RuntimeError(f"no feasible cut plan ({st}); relax over/under-cut tolerance or plies")
    x = xv
    plan = []
    for i, c in enumerate(cands):
        xi = int(round(x[i]))
        if xi <= 0: continue
        zi = max(1, math.ceil(xi / pmax))
        plies = [xi // zi + (1 if k < xi % zi else 0) for k in range(zi)]
        plan.append(dict(ratio=c["ratio"], bundles=c["bundles"], total_plies=xi, lays=plies, Lhat_mm=c["Lhat"]))
    cut = {s: sum(p["ratio"].get(s, 0) * p["total_plies"] for p in plan) for s in demand}
    return dict(markers=plan, cut=cut, status=st, n_candidates=len(cands), bundle_cap=B, min_plies=mp)

def fit_eff(points):
    """points: [(bundles, efficiency)] from real nests -> e(b) = a - c/b (least squares), clipped to [0.5, 0.95]."""
    if len(points) == 1:
        b0, e0 = points[0]; return lambda b: max(0.5, min(0.95, e0))
    import numpy as np
    B = np.array([1.0 / p[0] for p in points]); E = np.array([p[1] for p in points])
    A = np.c_[np.ones_like(B), -B]; (a, c), *_ = np.linalg.lstsq(A, E, rcond=None)
    c = max(0.0, c)
    return lambda b: max(0.5, min(0.95, a - c / max(1, b)))
