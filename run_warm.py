"""Warm-start sparrow from TUKAmark's own layouts (same pieces, ratio, rotations 0/180), plus optional cold seeds.
Usage: .venv/bin/python run_warm.py SECONDS [--seeds 1,2] [--widths 72,70] [--cold] [--parallel 4] [--workers 2]"""
import sys, os, json, argparse
from concurrent.futures import ThreadPoolExecutor
from shapely import affinity
from shapely.ops import unary_union
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "app"))
from markeropt import marker, realpieces as rp
IN = 25.4; GSM = 145
ap = argparse.ArgumentParser(); ap.add_argument("seconds", type=int); ap.add_argument("--seeds", default="1,2")
ap.add_argument("--widths", default="72,70"); ap.add_argument("--cold", action="store_true")
ap.add_argument("--parallel", type=int, default=4); ap.add_argument("--workers", type=int, default=2)
a = ap.parse_args()
widths = [int(w) for w in a.widths.split(",")]; seeds = [int(s) for s in a.seeds.split(",")]
PS = {w: rp.load_pieceset(f"tukamark/real_pieces_{w}.json") for w in widths}
LAY = {}
for w in widths:
    placed, _ = rp.extract(f"tukamark/TUKA_{w}.hpg")
    polys = [p["poly"] for p in placed]; b = unary_union(polys).bounds
    LAY[w] = [affinity.translate(p, -b[0], -b[1]) for p in polys]
os.makedirs("results/real_runs", exist_ok=True)
mode = "cold" if a.cold else "warm"
def go(j):
    w, seed = j
    name = f"REAL_EVM6210_{w}in_rotA_gap0_{mode}{a.seconds}_s{seed}"
    res, pls = marker.run_marker(PS[w], rp.RATIO, w * IN, [0, 180], 0.0, a.seconds, f"runs/{name}", name,
                                 workers=a.workers, seed=seed, warm_layout=None if a.cold else LAY[w])
    marker.metrics_kg(res, GSM, (w + 2) * IN)
    res.update(width_in=w, scenario="A", seed=seed, start=mode, source="TUKAcad pieces extracted from TUKAmark HPGL")
    json.dump(dict(res=res, placements=[dict(label=p["label"], size=p["size"], item=p["item"], rot=p["rot"], coords=list(p["poly"].exterior.coords)) for p in pls]),
              open(f"results/real_runs/{name}.json", "w"), default=str)
    print(name, f"len {res['length_in']:.3f}in eff {res['efficiency']*100:.3f}% verified={res['verified']} {res['verify']}", flush=True)
jobs = [(w, s) for w in widths for s in seeds]
with ThreadPoolExecutor(a.parallel) as ex: list(ex.map(go, jobs))
