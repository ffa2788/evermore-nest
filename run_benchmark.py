"""EVM-6210 benchmark vs TUKAmark. Usage: .venv/bin/python run_benchmark.py [--quick]"""
import sys, os, csv, json, itertools
from concurrent.futures import ThreadPoolExecutor
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "app"))
from markeropt import marker, drafted
IN = 25.4; GSM = 145
Q = "--quick" in sys.argv
T_PRI, T_SEC = (60, 30) if Q else (600, 240)
PRIMARY = {"XS": 1, "S": 1, "M": 3, "L": 3, "XL": 3, "2XL": 2, "3XL": 1}
SECONDARY = {"R1_S2M3L3XL2_2XL1_3XL1": {"S": 2, "M": 3, "L": 3, "XL": 2, "2XL": 1, "3XL": 1},
             "R2_S1M2L2XL1": {"S": 1, "M": 2, "L": 2, "XL": 1},
             "R3_M4L4XL4": {"M": 4, "L": 4, "XL": 4}}
ROT = {"A": [0, 180], "B": [0]}
jobs = []
for w in (70, 72):
    for seed in (1, 2): jobs.append(("PRI", PRIMARY, w, "A", 0.0, T_PRI, seed, False))
    jobs.append(("PRI", PRIMARY, w, "B", 0.0, T_PRI, 1, False))
    jobs.append(("PRI", PRIMARY, w, "A", 2.0, T_SEC, 1, False))
    jobs.append(("PRI+BIND", PRIMARY, w, "A", 0.0, T_SEC, 1, True))
    for rn, r in SECONDARY.items():
        for sc in ("A", "B"): jobs.append((rn, r, w, sc, 0.0, T_SEC, 1, False))
PS = {False: drafted.pieceset(), True: drafted.pieceset(include_binding=True)}
os.makedirs("results/markers", exist_ok=True)
def go(j):
    tag, r, w, sc, gap, t, seed, bind = j
    name = f"EVM6210_{tag.replace('+','_')}_{w}in_rot{sc}_gap{gap:g}_s{seed}"
    res, pls = marker.run_marker(PS[bind], r, w * IN, ROT[sc], gap, t, f"runs/{name}", name, workers=2, seed=seed)
    marker.metrics_kg(res, GSM, (w + 2) * IN)
    res.update(tag=tag, width_in=w, scenario=sc, seed=seed, binding=bind)
    title = f"EVM-6210 DRAFTED-FROM-SPEC (not TUKAcad) | {tag} {r} | W {w}in cuttable | rot {ROT[sc]} | gap {gap}mm | eff {res['efficiency']*100:.2f}%"
    res["files"] = marker.write_outputs(res, pls, "results/markers", title)
    print(name, f"{res['length_in']:.3f}in eff {res['efficiency']*100:.2f}% verified={res['verified']} hpgl={res['hpgl_verify']['ok']}", flush=True)
    return res
with ThreadPoolExecutor(4) as ex: results = list(ex.map(go, jobs))
json.dump(results, open("results/results.json", "w"), indent=1, default=str)
