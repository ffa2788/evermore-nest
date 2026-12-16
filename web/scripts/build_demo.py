"""Build REAL demo data for the web front end from measured files (no invented numbers)."""
import json, os, sys, glob
sys.path.insert(0, "/workspace/marker-opt/app")
from markeropt import realpieces
from shapely.geometry import Polygon
OUT = "/workspace/marker-opt/web/public/demo"
def simp(coords, tol=1.5):
    p = Polygon(coords).simplify(tol, preserve_topology=True)
    return [[round(x, 1), round(y, 1)] for x, y in p.exterior.coords]
TUKA = {72: dict(length_in=367.903, eff=89.03, yd_per_garment=0.73), 70: dict(length_in=377.618, eff=89.21, yd_per_garment=0.7492)}
out = {}
for w in (72, 70):
    placed, _ = realpieces.extract(f"/workspace/marker-opt/tukamark/TUKA_{w}.hpg")
    minx = min(p["poly"].bounds[0] for p in placed); miny = min(p["poly"].bounds[1] for p in placed)
    pcs = [dict(size=p["size"], type=p["type"], c=[[round(x-minx,1), round(y-miny,1)] for x,y in Polygon(simp(p["poly"].exterior.coords)).exterior.coords]) for p in placed]
    runs = []
    for f in sorted(glob.glob(f"/workspace/marker-opt/results/real_runs/REAL_EVM6210_{w}in_*.json")):
        d = json.load(open(f)); r = d["res"]
        runs.append(dict(file=os.path.basename(f), name=r["name"], length_in=r["length_in"], eff=r["efficiency"]*100, yd_per_garment=r["yd_per_garment"],
                         kg_per_garment_full=r["kg_per_garment_full"], verified=r["verified"], run_seconds=r["run_seconds"], seed=r["seed"],
                         width_mm=r["width_mm"], length_mm=r["length_mm"], mtime=os.path.getmtime(f),
                         pieces=[dict(size=p["size"], type=p["label"].split(" ")[1], c=simp(p["coords"])) for p in d["placements"]]))
    # verified best markers from results/final (+ metrics from results/real_results.csv)
    import csv
    d = json.load(open(f"/workspace/marker-opt/results/final/EVM-6210_REAL_{w}in_BEST.json")); r = d["res"]
    row = next(x for x in csv.DictReader(open("/workspace/marker-opt/results/real_results.csv")) if x["width_in"] == str(w) and abs(float(x["length_in"]) - r["length_in"]) < 0.001)
    best = dict(file=f"EVM-6210_REAL_{w}in_BEST.json", name=row["run"], length_in=float(row["length_in"]), eff=float(row["eff_tuka_area_basis_pct"]),
                eff_extracted=float(row["eff_extracted_area_pct"]), tuka_plotted_length_in=float(row["tuka_plotted_length_in"]),
                tuka_eff_extracted=float(row["tuka_eff_extracted_area_pct"]), delta_vs_tuka_in=float(row["delta_vs_tuka_in"]), delta_vs_tuka_pct=float(row["delta_vs_tuka_pct"]),
                yd_per_garment=float(row["yd_per_garment"]), kg_per_garment_full=float(row["kg_per_garment_full"]), verified=r["verified"], start=row["start"],
                run_seconds=float(row["run_seconds"]), seed=int(row["seed"]), width_mm=r["width_mm"], length_mm=r["length_mm"],
                mtime=os.path.getmtime(f"/workspace/marker-opt/results/final/EVM-6210_REAL_{w}in_BEST.json"),
                pieces=[dict(size=p["label"].split(" ")[0], type=p["label"].split(" ")[1], c=simp(p["coords"])) for p in d["placements"]])
    runs.append({k: v for k, v in best.items()})
    out[w] = dict(width_in=w, width_mm=w*25.4, tuka=TUKA[w] | dict(pieces=pcs, length_mm=TUKA[w]["length_in"]*25.4),
                  engine_brief=dict(length_in={72:370.64,70:382.56}[w], eff={72:88.10,70:87.82}[w]),
                  engine_best=best, engine_runs=[{k:v for k,v in r.items() if k!="pieces"} for r in runs])
json.dump(dict(style="EVM-6210 CVC tee 60/40", ratio={"XS":1,"S":1,"M":3,"L":3,"XL":3,"2XL":2,"3XL":1}, garments=14, n_pieces=56,
               widths=out), open(f"{OUT}/evm6210.json", "w"), separators=(",", ":"))
for w in (72,70):
    b=out[w]["engine_best"]; print(w, b["file"], round(b["length_in"],2), round(b["eff"],2), len(b["pieces"]), len(out[w]["tuka"]["pieces"]))
print(os.path.getsize(f"{OUT}/evm6210.json"))
