"""Collect every verified real-piece run, pick the best marker per width, write final 1:1 files + CSV/JSON.
Usage: .venv/bin/python make_report.py"""
import sys, os, json, glob, csv, math
sys.path.insert(0, "app")
from shapely.geometry import Polygon
from markeropt import marker
IN = 25.4
TUKA = json.load(open("tukamark/analysis/tuka_recomputed.json"))
TUKA_YD = {72: 0.73, 70: 0.7492}
rows = []; best = {}
for f in sorted(glob.glob("results/real_runs/*.json")):
    d = json.load(open(f)); r = d["res"]; w = int(r["width_in"])
    t = TUKA[str(w)]
    L = r["length_mm"] / IN
    row = dict(run=r["name"], width_in=w, rotation=str(r["rotations"]), gap_mm=r["gap_mm"], start=r.get("start", "cold"), seed=r.get("seed"),
               run_seconds=r["run_seconds"], verified=r["verified"], worst_overlap_mm2=r["verify"]["worst_pair_overlap_mm2"],
               length_in=round(L, 3), tuka_plotted_length_in=round(t["piece_x_extent_in"], 3), tuka_reported_length_in=t["tuka_reported_length_in"],
               delta_vs_tuka_in=round(L - t["piece_x_extent_in"], 3), delta_vs_tuka_pct=round((L / t["piece_x_extent_in"] - 1) * 100, 3),
               eff_our_area_pct=round(r["efficiency"] * 100, 3),
               eff_extracted_area_pct=round(t["piece_area_in2"] / (w * L) * 100, 3),
               eff_tuka_area_basis_pct=round(t["implied_tuka_area_in2"] / (w * L) * 100, 3), tuka_reported_eff_pct=t["tuka_reported_eff"],
               tuka_eff_extracted_area_pct=round(t["eff_recomputed_with_extent"], 3),
               yd_per_garment=round(L / 36 / 14, 4), tuka_yd_per_garment=TUKA_YD[w],
               kg_per_garment_cut=round(r["kg_per_garment_cut"], 4), kg_per_garment_full=round(r["kg_per_garment_full"], 4))
    rows.append(row)
    if r["verified"] and r["gap_mm"] == 0 and r["rotations"] == [0, 180]:
        if w not in best or L < best[w][0]["length_in"]: best[w] = (row, d)
os.makedirs("results/final", exist_ok=True)
summary = dict(tuka=TUKA, runs=rows, best={})
for w, (row, d) in sorted(best.items()):
    r = d["res"]
    pls = [dict(poly=Polygon(p["coords"]), label=p["label"], size=p["size"], item=p["item"], rot=p["rot"], tx=0, ty=0) for p in d["placements"]]
    r = dict(r, name=f"EVM-6210_REAL_{w}in_BEST")
    title = f"EVM-6210 XS1 S1 M3 L3 XL3 2XL2 3XL1 | {w}in | len {row['length_in']:.3f}in | eff {row['eff_tuka_area_basis_pct']:.2f}% (TUKA area basis) | TUKAmark {row['tuka_plotted_length_in']:.3f}in"
    files = marker.write_outputs(r, pls, "results/final", title)
    v = r["hpgl_verify"]
    row.update(final_files=files, hpgl_verify=v)
    summary["best"][w] = row
    print(w, row["run"], row["length_in"], "vs TUKA", row["tuka_plotted_length_in"], "delta", row["delta_vs_tuka_in"], "in",
          "eff(TUKA basis)", row["eff_tuka_area_basis_pct"], "HPGL ok", v["ok"], v["border_units"], v["expected_units"], v["cal_units"], v["pieces_read_back"])
keys = [k for k in rows[0] if k not in ("final_files", "hpgl_verify")]
with open("results/real_results.csv", "w", newline="") as fh:
    wr = csv.DictWriter(fh, fieldnames=keys, extrasaction="ignore"); wr.writeheader(); wr.writerows(sorted(rows, key=lambda r: (r["width_in"], r["length_in"])))
json.dump(summary, open("results/summary.json", "w"), indent=1, default=str)
