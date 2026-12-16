"""Tilt / 2-dozen experiments, warm-started from results/final BEST layouts.
Usage: run_exp.py STAGE   (A = 14-garment tilt runs, B = 2-dozen runs)"""
import sys, os, json, csv, time
from concurrent.futures import ThreadPoolExecutor
from shapely.geometry import Polygon
from shapely import affinity
sys.path.insert(0, "app")
from markeropt import marker, realpieces as rp
IN = 25.4; GSM = 145
TUKA = json.load(open("tukamark/analysis/tuka_recomputed.json"))
TUKA_YD = {72: 0.73, 70: 0.7492}
stage = sys.argv[1]
def best_layout(w):
    d = json.load(open(f"results/final/EVM-6210_REAL_{w}in_BEST.json"))
    return [Polygon(p["coords"]) for p in d["placements"]], d["res"]["length_mm"]
def angles(tilt):
    if tilt == 0: return [0, 180]
    n = int(round(tilt / 0.5)); offs = [k * 0.5 for k in range(-n, n + 1)]
    return sorted({b + o for b in (0, 180) for o in offs})
def go(j):
    w, dozens, tilt, secs = j
    ratio = {k: v * dozens for k, v in rp.RATIO.items()}
    lay, L = best_layout(w)
    if dozens == 2: lay = lay + [affinity.translate(p, L, 0) for p in lay]
    ps = rp.load_pieceset(f"tukamark/real_pieces_{w}.json")
    name = f"EXP_{w}in_{dozens*14}g_tilt{tilt:g}_{secs}s"
    t0 = time.time()
    res, pls = marker.run_marker(ps, ratio, w * IN, angles(tilt), 0.0, secs, f"runs/{name}", name, workers=2, seed=1, warm_layout=lay)
    G = res["garments"]; Lin = res["length_mm"] / IN; t = TUKA[str(w)]; k = G / 14
    tilted = sum(1 for p in pls if min(abs(p["rot"] % 180), abs(p["rot"] % 180 - 180)) > 1e-6)
    row = dict(run=name, width_in=w, garments=G, pieces=res["n_pieces"], tilt_deg=tilt, seconds=secs, verified=res["verified"],
               worst_overlap_mm2=res["verify"]["worst_pair_overlap_mm2"], pieces_tilted=tilted, length_in=round(Lin, 3), length_m=round(Lin * IN / 1000, 3),
               tuka_len_in_scaled=round(t["piece_x_extent_in"] * k, 3), delta_in=round(Lin - t["piece_x_extent_in"] * k, 3),
               delta_pct=round((Lin / (t["piece_x_extent_in"] * k) - 1) * 100, 3),
               eff_extracted_pct=round(t["piece_area_in2"] * k / (w * Lin) * 100, 3), eff_tuka_basis_pct=round(t["implied_tuka_area_in2"] * k / (w * Lin) * 100, 3),
               yd_per_garment=round(Lin / 36 / G, 4), tuka_yd_per_garment=TUKA_YD[w], passes_90_tuka_basis=t["implied_tuka_area_in2"] * k / (w * Lin) > 0.9,
               needs_table_m=round(Lin * IN / 1000, 2), exceeds_11m_table=Lin * IN / 1000 > 11)
    os.makedirs("results", exist_ok=True)
    new = not os.path.exists("results/experiments.csv")
    with open("results/experiments.csv", "a", newline="") as fh:
        wr = csv.DictWriter(fh, fieldnames=list(row)); 
        if new: wr.writeheader()
        wr.writerow(row)
    json.dump(dict(res=res, placements=[dict(label=p["label"], rot=p["rot"], coords=list(p["poly"].exterior.coords)) for p in pls]), open(f"results/real_runs/{name}.json", "w"), default=str)
    print(row, flush=True)
jobs = {"A": [(w, 1, t, 1200) for w in (72, 70) for t in (1, 2)],
        "B": [(72, 2, 0, 1500), (70, 2, 0, 1500), (72, 2, 1, 1500)]}[stage]
with ThreadPoolExecutor(len(jobs)) as ex: list(ex.map(go, jobs))
