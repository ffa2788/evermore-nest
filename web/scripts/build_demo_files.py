"""Write 1:1 HPGL/DXF of the engine's best verified real-piece markers into web/public/demo (real data)."""
import json, glob, sys, os
sys.path.insert(0, "/workspace/marker-opt/app")
from markeropt import export
from shapely.geometry import Polygon
OUT = "/workspace/marker-opt/web/public/demo"
for w in (72, 70):
    runs = [json.load(open(f)) for f in glob.glob(f"/workspace/marker-opt/results/real_runs/REAL_EVM6210_{w}in_*.json")]
    d = min(runs, key=lambda d: d["res"]["length_mm"]); r = d["res"]
    pls = [dict(poly=Polygon(p["coords"]), label=p["label"], size=p["size"]) for p in d["placements"]]
    import math
    L = math.ceil(r["length_mm"] * 40) / 40
    title = f"EVM-6210 DEMO {w}in | eff {r['efficiency']*100:.2f}% | len {r['length_in']:.3f}in | EN PROGRESO"
    export.hpgl(pls, r["width_mm"], L, title, f"{OUT}/EVM6210_{w}in_motor.plt", style="pupd")
    export.dxf(pls, r["width_mm"], L, title, f"{OUT}/EVM6210_{w}in_motor.dxf")
    v, _ = export.verify_hpgl(f"{OUT}/EVM6210_{w}in_motor.plt", r["width_mm"], L)
    print(w, r["name"], v.get("ok"))
