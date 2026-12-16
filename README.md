# Evermore Marker Optimizer (EVM-6210 benchmark + cutting-room app)

Everything lives in `/workspace/marker-opt` (no build/dist/out/target folders are used for durable files;
the only `target/` is the Rust engine build cache in `engine-src/sparrow/target`, which is rebuildable).

## Engine
* Nesting: **sparrow** (Gardeyn & Wauters, state-of-the-art 2D irregular strip packing, on `jagua-rs`), cloned to
  `engine-src/sparrow` (commit 6186a79), built with `cargo build --release --features=only_final_svg` (Rust ≥ 1.90,
  installed with rustup in `~/.cargo`).
* Every nested marker is **independently re-verified** in Python/shapely: piece count, all pieces inside
  0..width, zero pairwise overlap (tolerance 1 mm²), and for gap runs the minimum gap.
* Efficiency = total piece area ÷ (cuttable width × marker length) — the TUKAmark convention.

## One-command re-runs
```bash
cd /workspace/marker-opt
# real TUKAcad pieces (extracted from the TUKAmark HPGL) vs TUKAmark, 70" and 72":
.venv/bin/python run_real.py 600 300          # cold-start runs
.venv/bin/python run_warm.py 900              # warm-start from TUKAmark's own layout, then compress
.venv/bin/python make_report.py               # results CSV + final .plt/.dxf/.png for the best marker per width
# drafted-from-spec fallback pieces:
.venv/bin/python run_benchmark.py
# any new marker or pattern file (TUKAcad / TUKAmark HPGL .plt/.hpg/.spl, or DXF/AAMA):
.venv/bin/python app/cli.py upload path/to/marker.hpg --width 72 --seconds 600
# production demand -> cut plan + markers:
.venv/bin/python app/cli.py demand --sizes "XS=200,S=600,M=1800,L=1800,XL=1500,2XL=800,3XL=300" --width 72 --full 74
# extract the real piece set from a TUKAmark HPGL of this ratio:
.venv/bin/python app/cli.py extract tukamark/TUKA_72.hpg tukamark/real_pieces_72.json
```

## Web app (local)
```bash
cd /workspace/marker-opt/app && ../.venv/bin/python -m uvicorn server:app --host 0.0.0.0 --port 8765
```
Open http://localhost:8765 . Two tabs: **Upload marker** (reads the pieces + width, measures the manual marker,
re-nests the same pieces, shows both side by side with % fabric saved) and **Production demand** (cut-order plan:
ratios + plies via an integer program solved with HiGHS, each marker nested and verified). Downloads: 1:1 HPGL
(`.plt`, PU/PD only like TUKAmark, 40 units/mm = 1016/in, X = length, plus an `_LBtext.plt` variant with HP-GL text),
DXF (mm, `$INSUNITS=4`), PNG/SVG previews, CSV + bilingual (ES/EN) PDF reports. Jobs are stored in `app/data/jobs/`.

### File conventions
* HPGL in: PU/PD/PA/PR, 40 units per mm (1016/in). Files with IP/SC scaling are refused unless `units_per_mm` is given.
* Marker frame: X = fabric length (grain), Y = width. Pattern pieces: grain along Y.
* Piece outlines = closed polylines ≥ 50 cm²; label text strokes, notches, drill holes and border lines are ignored.
* Output .plt has a 100 × 100 mm calibration square (exactly 4000 × 4000 units) at the origin; the marker border
  starts at X = 150 mm. Check it with a tape before cutting.

## Packaging for the plotter PC (Windows) — documented, not built yet
1. On a Windows machine with Rust (MSVC toolchain) and Python 3.11+: `cargo build --release --features=only_final_svg`
   in `engine-src/sparrow` → `target\release\sparrow.exe`.
2. `pip install fastapi uvicorn python-multipart shapely ezdxf matplotlib numpy reportlab highspy pillow pyinstaller`.
3. Add a small `launcher.py` that sets `SPARROW_BIN` to the bundled `sparrow.exe`, sets
   `MARKEROPT_DATA=C:\Users\Plotter\OneDrive\Desktop\Marcadores`, starts uvicorn on 127.0.0.1:8765 and opens the browser.
4. `pyinstaller --onedir --add-data "static;static" --add-data "..\tukamark\real_pieces_72.json;tukamark" --add-binary "sparrow.exe;." launcher.py`
   (adjust the real-pieces path in `server.py` to the bundle dir). Optionally wrap the folder with Inno Setup for an installer.
5. The plotter software opens the `.plt` directly (HPGL *.plt/*.hpgl/*.spl) or the `.dxf`.

## Caveats
* The real piece set was reverse-engineered from the plotted HPGL (polyline outlines), so curves are chorded exactly
  as the plotter draws them. Size/type were identified by area clustering and confirmed by the grading steps
  (body width +1.5/+1.5/+1.5/+2/+2/+2 in, body length +1 in per size). Front = the smaller-area body of each size.
* TUKAmark's reported efficiencies (89.03 % / 89.21 %) imply ~0.3 % more piece area than the plotted outlines
  contain; comparisons are therefore made on **marker length** and on efficiencies recomputed with the same areas.
