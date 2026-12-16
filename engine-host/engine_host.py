"""Production wrapper for the Evermore engine.
Adds: API-key header check (only the Vercel proxy has the key), NEST sign-in/session enforcement, audit log,
approved-markers library (nest_platform), CORS restricted to the NEST sites, and /healthz."""
import os, sys, hmac, re
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE); sys.path.insert(0, os.path.join(HERE, "app"))
os.chdir(os.path.join(HERE, "app"))
from starlette.middleware.cors import CORSMiddleware
from starlette.responses import JSONResponse
import server
import nest_platform as nest
app = server.app
KEY = open(os.environ.get("ENGINE_API_KEY_FILE", "/etc/evermore/api_key")).read().strip()
ORIGINS = [o for o in os.environ.get("ALLOWED_ORIGINS", "https://evermore-marcadores.vercel.app").split(",") if o]
nest.init()
server.AUDIT = nest.audit
app.include_router(nest.router)
FILES = re.compile(r"^/files/([\w-]+)/([\w.\-]+)$")

@app.get("/healthz")
def healthz(): return {"ok": True}

@app.middleware("http")
async def gate(request, call_next):
    path = request.url.path
    if request.method == "OPTIONS" or path == "/healthz":
        return await call_next(request)
    if not hmac.compare_digest(request.headers.get("x-api-key", ""), KEY):
        return JSONResponse({"error": "unauthorized"}, status_code=401)
    request.state.user = nest.session_email(request)
    if nest.auth_required() and not request.state.user and not nest.is_public(path):
        return JSONResponse({"error": "login_required", "detail": "Inicie sesión con su correo @evermore.hn."}, status_code=401, headers={"cache-control": "no-store"})
    resp = await call_next(request)
    m = FILES.match(path)
    if m and resp.status_code == 200: nest.log_job_file(request, m.group(1), m.group(2))
    return resp

app.add_middleware(CORSMiddleware, allow_origins=ORIGINS, allow_origin_regex=r"https://evermore-marcadores(-[a-z0-9-]+)?\.vercel\.app",
                   allow_methods=["GET", "POST", "OPTIONS"], allow_headers=["x-api-key", "content-type"], allow_credentials=True)
