"""Evermore Marker Optimizer — local web app (FastAPI).
Run:  ../.venv/bin/python -m uvicorn server:app --host 0.0.0.0 --port 8765   (from /workspace/marker-opt/app)
"""
import re
import os, sys, json, uuid, threading, queue, traceback, time, shutil
from fastapi import FastAPI, UploadFile, File, Form, HTTPException, Request
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from markeropt import service, realpieces, drafted

BASE = os.path.dirname(os.path.abspath(__file__))
DATA = os.environ.get("MARKEROPT_DATA", os.path.join(BASE, "data"))
JOBS = os.path.join(DATA, "jobs"); os.makedirs(JOBS, exist_ok=True)
REAL72 = os.path.join(BASE, "..", "tukamark", "real_pieces_72.json")
app = FastAPI(title="Evermore Marker Optimizer")
app.mount("/static", StaticFiles(directory=os.path.join(BASE, "static")), name="static")
Q = queue.Queue(); STATE = {}
AUDIT = None   # set by the production wrapper: AUDIT(request, action, target, details)
def _audit(request, action, target, details):
    if AUDIT and request is not None: AUDIT(request, action, target, details)

def _save(jid):
    json.dump(STATE[jid], open(os.path.join(JOBS, jid, "job.json"), "w"), default=str, indent=1)

def worker():
    while True:
        jid, fn, kw = Q.get()
        st = STATE[jid]; st["status"] = "running"; st["started"] = time.time(); _save(jid)
        def log(msg): st["log"].append(f"{time.strftime('%H:%M:%S')} {msg}"); _save(jid)
        try:
            st["result"] = fn(log=log, **kw); st["status"] = "done"
        except Exception as e:
            st["status"] = "error"; st["error"] = str(e); st["trace"] = traceback.format_exc()
        st["finished"] = time.time(); _save(jid)
threading.Thread(target=worker, daemon=True).start()

def _new(kind, params):
    jid = time.strftime("%Y%m%d-%H%M%S-") + uuid.uuid4().hex[:6]
    os.makedirs(os.path.join(JOBS, jid), exist_ok=True)
    STATE[jid] = dict(id=jid, kind=kind, status="queued", params=params, log=[], created=time.time()); _save(jid)
    return jid

def _pieceset(source):
    if source == "drafted": return drafted.pieceset(), "EVM-6210 (DRAFTED from spec — fallback)"
    return realpieces.load_pieceset(REAL72), "EVM-6210 (real TUKAcad pieces from TUKAmark HPGL)"

@app.get("/", response_class=HTMLResponse)
def index(): return open(os.path.join(BASE, "static", "index.html"), encoding="utf-8").read()

@app.get("/api/piecesets")
def piecesets():
    out = {}
    for k in ("real", "drafted"):
        ps, label = _pieceset(k)
        out[k] = dict(label=label, sizes=list(ps.keys()), pieces={s: [(p["name"], p["qty"], round(p["poly"].area / 645.16, 1)) for p in v] for s, v in ps.items()})
    return out

@app.post("/api/upload")
async def upload(file: UploadFile = File(...), width_in: float = Form(0), full_width_in: float = Form(0), rotation: str = Form("0,180"),
                 gap_mm: float = Form(0), seconds: int = Form(120), gsm: float = Form(145), units: str = Form(""),
                 tilt_deg: float = Form(0), seed: str = Form(""), request: Request = None):
    ext = os.path.splitext(file.filename)[1].lower()
    if ext not in (".plt", ".hpgl", ".hpg", ".spl", ".dxf"): raise HTTPException(400, "file must be .plt/.hpgl/.hpg/.spl/.dxf")
    if tilt_deg not in (0, 1, 2): raise HTTPException(400, "tilt_deg must be 0, 1 or 2")
    params = dict(filename=file.filename, width_in=width_in, rotation=rotation, gap_mm=gap_mm, seconds=seconds, tilt_deg=tilt_deg)
    jid = _new("upload", params); d = os.path.join(JOBS, jid)
    path = os.path.join(d, "upload" + ext)
    with open(path, "wb") as fh: shutil.copyfileobj(file.file, fh)
    Q.put((jid, service.upload_compare, dict(path=path, outdir=d, width_in=width_in or None, rotations=[int(r) for r in rotation.split(",")],
                                            gap_mm=gap_mm, seconds=seconds, gsm=gsm, full_width_in=full_width_in or None, units=units or None,
                                            tilt_deg=tilt_deg, seed=int(seed) if seed.strip() else None)))
    _audit(request, "upload_marker", f"{jid} {file.filename}", dict(job=jid, filename=file.filename, width_in=width_in, rotation=rotation, tilt_deg=tilt_deg, seconds=seconds))
    return dict(job=jid)

@app.post("/api/demand")
async def demand(body: dict, request: Request = None):
    mpo = re.sub(r"\s+", " ", str(body.get("mpo") or "")).strip()
    if not mpo: raise HTTPException(400, "Indique el MPO # (orden de producción).")
    if len(mpo) > 40 or not re.match(r"^[\w#/.\- ]+$", mpo): raise HTTPException(400, "MPO # inválido (máx. 40 caracteres: letras, números, # / . - _).")
    ps, label = _pieceset(body.get("pieces", "real"))
    dem = {k: int(v) for k, v in body["demand"].items() if int(v or 0) > 0}
    kw = dict(pieceset=ps, demand=dem, width_in=float(body.get("width_in", 72)), full_width_in=float(body.get("full_width_in", 74)),
              gsm=float(body.get("gsm", 145)), lmax_m=float(body.get("marker_max_m", body.get("lmax_m", 11))), table_m=float(body.get("table_m", 24)), pmax=int(body.get("pmax", 225)), max_bundles=int(body.get("max_bundles", 30)),
              over_pct=float(body.get("over_pct", 2)), under_pct=float(body.get("under_pct", 0)),
              rotations=[int(r) for r in str(body.get("rotation", "0,180")).split(",")], gap_mm=float(body.get("gap_mm", 0)),
              seconds=int(body.get("seconds", 180)), budget_s=(float(body["budget_s"]) if body.get("budget_s") else None), min_plies=int(body.get("min_plies", 5)), probe_seconds=int(body.get("probe_seconds", 30)), target_eff=float(body.get("target_eff", 90)) / 100,
              style=label, tilt_deg=float(body.get("tilt_deg", 0) or 0), mpo=mpo)
    if kw["tilt_deg"] not in (0, 1, 2): raise HTTPException(400, "tilt_deg must be 0, 1 or 2")
    jid = _new("demand", {k: v for k, v in kw.items() if k != "pieceset"} | {"pieces": label})
    kw["outdir"] = os.path.join(JOBS, jid)
    Q.put((jid, service.demand_plan, kw))
    _audit(request, "run_demand_plan", jid, dict(job=jid, demand=dem, width_in=kw["width_in"], marker_max_m=kw["lmax_m"], pmax=kw["pmax"], over_pct=kw["over_pct"], budget_s=kw["budget_s"], style=label, mpo=mpo))
    return dict(job=jid)

@app.get("/api/jobs")
def jobs():
    allj = dict(STATE)
    for jid in os.listdir(JOBS):   # include jobs from before the last restart (durable on disk)
        if jid not in allj and os.path.exists(os.path.join(JOBS, jid, "job.json")):
            try: allj[jid] = json.load(open(os.path.join(JOBS, jid, "job.json")))
            except Exception: pass
    return sorted([{k: v for k, v in s.items() if k in ("id", "kind", "status", "params", "created")} for s in allj.values() if s.get("created")], key=lambda s: -s["created"])[:200]

@app.get("/api/jobs/{jid}")
def job(jid: str):
    if jid not in STATE:
        p = os.path.join(JOBS, jid, "job.json")
        if not os.path.exists(p): raise HTTPException(404)
        STATE[jid] = json.load(open(p))
    return JSONResponse(json.loads(json.dumps(STATE[jid], default=str)))

@app.get("/files/{jid}/{name}")
def files(jid: str, name: str):
    p = os.path.realpath(os.path.join(JOBS, jid, name))
    if not p.startswith(os.path.realpath(JOBS)) or not os.path.exists(p): raise HTTPException(404)
    return FileResponse(p, filename=name)
