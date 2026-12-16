"""Command-line entry points (same engine as the web app).
  python app/cli.py upload  MARKER.plt|.hpg|.dxf [--width 72] [--rot 0,180] [--gap 0] [--seconds 300] [--out DIR]
  python app/cli.py demand  --sizes "XS=200,S=600,M=1800,L=1800,XL=1500,2XL=800,3XL=300" [--width 72 --full 74 --gsm 145
                            --table 24 --marker-max 11 --plies 225 --max-bundles 30 --over 2 --under 0 --rot 0,180 --gap 0 --seconds 180] [--pieces real|drafted|FILE.json]
  python app/cli.py extract TUKA_MARKER.hpg OUT.json     # extract real pieces from a TUKAmark HPGL (ratio XS1 S1 M3 L3 XL3 2XL2 3XL1)
"""
import argparse, os, sys, json, time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from markeropt import service, realpieces, drafted
BASE = os.path.dirname(os.path.abspath(__file__))
p = argparse.ArgumentParser(); sp = p.add_subparsers(dest="cmd", required=True)
u = sp.add_parser("upload"); u.add_argument("file"); u.add_argument("--width", type=float); u.add_argument("--full", type=float)
u.add_argument("--rot", default="0,180"); u.add_argument("--tilt", type=float, default=0); u.add_argument("--gap", type=float, default=0); u.add_argument("--seconds", type=int, default=300)
u.add_argument("--gsm", type=float, default=145); u.add_argument("--units"); u.add_argument("--out")
d = sp.add_parser("demand"); d.add_argument("--sizes", required=True); d.add_argument("--width", type=float, default=72); d.add_argument("--full", type=float, default=74)
d.add_argument("--gsm", type=float, default=145); d.add_argument("--table", type=float, default=24); d.add_argument("--marker-max", type=float, default=11); d.add_argument("--plies", type=int, default=225); d.add_argument("--max-bundles", type=int, default=30); d.add_argument("--budget", type=float, default=None, help="total wall-clock budget in seconds (scaled per marker by plies)"); d.add_argument("--min-plies", type=int, default=5)
d.add_argument("--over", type=float, default=2); d.add_argument("--under", type=float, default=0); d.add_argument("--rot", default="0,180"); d.add_argument("--tilt", type=float, default=0)
d.add_argument("--gap", type=float, default=0); d.add_argument("--seconds", type=int, default=180); d.add_argument("--probe", type=int, default=30)
d.add_argument("--pieces", default="real"); d.add_argument("--out")
e = sp.add_parser("extract"); e.add_argument("hpgl"); e.add_argument("out")
a = p.parse_args()
stamp = time.strftime("%Y%m%d-%H%M%S")
if a.cmd == "upload":
    out = a.out or os.path.join(BASE, "data", "cli", f"upload-{stamp}")
    r = service.upload_compare(a.file, out, a.width, [int(x) for x in a.rot.split(",")], a.gap, a.seconds, a.gsm, a.full, a.units, tilt_deg=a.tilt)
    print(json.dumps(dict(manual_len_in=r["manual"]["length_in"], manual_eff=r["manual"]["efficiency"], opt_len_in=r["optimized"]["length_in"],
                          opt_eff=r["optimized"]["efficiency"], saved_pct=r["fabric_saved_pct"], out=out), indent=1))
elif a.cmd == "demand":
    dem = {k: int(v) for k, v in (x.split("=") for x in a.sizes.split(","))}
    ps = drafted.pieceset() if a.pieces == "drafted" else realpieces.load_pieceset(a.pieces if a.pieces.endswith(".json") else os.path.join(BASE, "..", "tukamark", "real_pieces_72.json"))
    out = a.out or os.path.join(BASE, "data", "cli", f"demand-{stamp}")
    r = service.demand_plan(ps, dem, out, a.width, a.full, a.gsm, a.marker_max, a.plies, a.over, a.under, [int(x) for x in a.rot.split(",")], a.gap, a.seconds, a.probe, tilt_deg=a.tilt, max_bundles=a.max_bundles, table_m=a.table, budget_s=a.budget, min_plies=a.min_plies)
    print(json.dumps(r["totals"], indent=1)); print("output:", out)
elif a.cmd == "extract":
    placed, groups = realpieces.extract(a.hpgl); realpieces.save(groups, a.out); print("saved", len(groups), "piece shapes to", a.out)
