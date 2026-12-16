"""Re-nest FFA's REAL TUKAcad pieces (extracted from the TUKAmark HPGL) and compare with TUKAmark.
Usage: .venv/bin/python run_real.py [seconds_primary] [seconds_secondary]"""
import sys, os, json
from concurrent.futures import ThreadPoolExecutor
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "app"))
from markeropt import marker, realpieces as rp
IN = 25.4; GSM = 145
TP = int(sys.argv[1]) if len(sys.argv) > 1 else 600
TS = int(sys.argv[2]) if len(sys.argv) > 2 else 300
PS = {w: rp.load_pieceset(f"tukamark/real_pieces_{w}.json") for w in (70, 72)}
jobs = [(w, [0, 180], "A", 0.0, TP, s) for w in (72, 70) for s in (1, 2)]
jobs += [(w, [0], "B", 0.0, TS, 1) for w in (72, 70)] + [(w, [0, 180], "A", 2.0, TS, 1) for w in (72, 70)]
os.makedirs("results/real_runs", exist_ok=True)
def go(j):
    w, rot, sc, gap, t, seed = j
    name = f"REAL_EVM6210_{w}in_rot{sc}_gap{gap:g}_s{seed}"
    res, pls = marker.run_marker(PS[w], rp.RATIO, w * IN, rot, gap, t, f"runs/{name}", name, workers=2, seed=seed)
    marker.metrics_kg(res, GSM, (w + 2) * IN)
    res.update(width_in=w, scenario=sc, seed=seed, source="TUKAcad pieces extracted from TUKAmark HPGL")
    json.dump(dict(res=res, placements=[dict(label=p["label"], size=p["size"], item=p["item"], rot=p["rot"], coords=list(p["poly"].exterior.coords)) for p in pls]),
              open(f"results/real_runs/{name}.json", "w"), default=str)
    print(name, f"len {res['length_in']:.3f}in eff {res['efficiency']*100:.3f}% verified={res['verified']} {res['verify']}", flush=True)
    return res
with ThreadPoolExecutor(4) as ex: list(ex.map(go, jobs))
