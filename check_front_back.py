"""Neck-depth check of the front/back assignment on the real extracted TUKA pieces."""
import sys, json, csv
sys.path.insert(0, "app")
from shapely.geometry import LineString
from markeropt import realpieces as rp
rows = []
for w in (72, 70):
    placed, groups = rp.extract(f"tukamark/TUKA_{w}.hpg")
    for (size, name), g in sorted(groups.items(), key=lambda kv: (rp.SIZES.index(kv[0][0]), kv[0][1])):
        if name not in ("FRONT", "BACK"): continue
        p = g["poly"]; x0, y0, x1, y1 = p.bounds; yc = (y0 + y1) / 2
        seg = LineString([(x0 - 10, yc), (x1 + 10, yc)]).intersection(p)
        sx0, _, sx1, _ = seg.bounds
        d_lo, d_hi = sx0 - x0, x1 - sx1     # indentation at each end along the centre line (grain)
        rows.append(dict(width=w, size=size, assigned=name, area_in2=round(p.area / 645.16, 1),
                         neck_depth_in=round(max(d_lo, d_hi) / 25.4, 3), other_end_in=round(min(d_lo, d_hi) / 25.4, 3)))
ok = True
for w in (72, 70):
    for s in rp.SIZES:
        f = [r for r in rows if r["width"] == w and r["size"] == s and r["assigned"] == "FRONT"][0]
        b = [r for r in rows if r["width"] == w and r["size"] == s and r["assigned"] == "BACK"][0]
        f["front_deeper_than_back"] = f["neck_depth_in"] > b["neck_depth_in"]; ok &= f["front_deeper_than_back"]
with open("results/front_back_check.csv", "w", newline="") as fh:
    wr = csv.DictWriter(fh, fieldnames=["width", "size", "assigned", "area_in2", "neck_depth_in", "other_end_in", "front_deeper_than_back"]); wr.writeheader(); wr.writerows(rows)
for r in rows: print(r)
print("ALL FRONTS DEEPER THAN BACKS:", ok)
