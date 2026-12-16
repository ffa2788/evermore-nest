"""NEST platform layer: @evermore.hn sign-in (magic link + 6-digit code), sessions, audit log ("Registro de Actividad")
and the Approved Markers library ("Biblioteca de Aprobados") with immutable versions. SQLite on the droplet, outside the
swapped code directory (NEST_DB, default /opt/evermore/data/nest.db; files in /opt/evermore/data/approved/).

Config (environment, from /etc/evermore/nest.env):
  NEST_AUTH_REQUIRED=1        enforce sign-in on everything except /healthz and /api/auth/*  (0 = open, as before)
  RESEND_API_KEY + MAIL_FROM  send login mail through Resend, or
  SMTP_HOST SMTP_PORT SMTP_USER SMTP_PASS MAIL_FROM   send through SMTP (STARTTLS on 587, SSL on 465)
  NEST_MAIL_OUTBOX=1          test only: write login mails to a root-only file instead of sending (never used for real sign-in)
  NEST_SECRET_FILE            HMAC pepper for token hashes (created on first start)
"""
import os, re, json, time, hmac, hashlib, secrets, sqlite3, shutil, csv, io, threading, smtplib, ssl, urllib.request
from email.message import EmailMessage
from datetime import datetime, timezone, timedelta
from fastapi import APIRouter, Request, HTTPException
from fastapi.responses import JSONResponse, FileResponse, Response
import nest_naming as naming
try:
    from argon2 import PasswordHasher
    from argon2.exceptions import VerifyMismatchError, InvalidHashError, VerificationError
    _PH = PasswordHasher()   # argon2id, library defaults (t=3, m=64 MiB, p=4)
except ImportError:          # engine refuses password logins rather than storing weak hashes
    _PH = None
PW_MIN = 8
PW_FAIL_EMAIL = 5     # failed password attempts per email per 15 min
PW_FAIL_IP = 20       # failed password attempts per IP per 15 min

DATA = os.environ.get("NEST_DATA", "/opt/evermore/data")
DB = os.environ.get("NEST_DB", os.path.join(DATA, "nest.db"))
APPROVED = os.environ.get("NEST_APPROVED_DIR", os.path.join(DATA, "approved"))
SEED = os.path.join(os.path.dirname(os.path.abspath(__file__)), "seed")
DOMAIN = "evermore.hn"
COOKIE = "nest_session"
SESSION_DAYS = 7
TOKEN_MIN = 15
LINK_ORIGINS = [o for o in os.environ.get("NEST_LINK_ORIGINS", "https://evermore.hn,https://www.evermore.hn,https://evermore-marcadores.vercel.app").split(",") if o]
HN = timezone(timedelta(hours=-6))
router = APIRouter()
_lock = threading.Lock()

def auth_required(): return os.environ.get("NEST_AUTH_REQUIRED", "0") == "1"

def _secret():
    p = os.environ.get("NEST_SECRET_FILE", os.path.join(DATA, ".nest_secret"))
    if not os.path.exists(p):
        os.makedirs(os.path.dirname(p), exist_ok=True)
        fd = os.open(p, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        os.write(fd, secrets.token_hex(32).encode()); os.close(fd)
    return open(p).read().strip().encode()

def _h(v): return hmac.new(_SECRET, v.encode(), hashlib.sha256).hexdigest()
def now(): return datetime.now(timezone.utc)
def iso(dt=None): return (dt or now()).strftime("%Y-%m-%dT%H:%M:%SZ")

def db():
    c = sqlite3.connect(DB, timeout=30); c.row_factory = sqlite3.Row
    c.execute("PRAGMA foreign_keys=ON"); return c

SCHEMA = """
PRAGMA journal_mode=WAL;
CREATE TABLE IF NOT EXISTS users(email TEXT PRIMARY KEY, created_at TEXT, last_login_at TEXT, login_count INTEGER DEFAULT 0);
CREATE TABLE IF NOT EXISTS sessions(id_hash TEXT PRIMARY KEY, email TEXT, created_at TEXT, expires_at TEXT, ip TEXT, user_agent TEXT);
CREATE TABLE IF NOT EXISTS login_tokens(id INTEGER PRIMARY KEY, email TEXT, token_hash TEXT, code_hash TEXT, created_at TEXT, expires_at TEXT,
  used_at TEXT, attempts INTEGER DEFAULT 0, ip TEXT);
CREATE INDEX IF NOT EXISTS ix_tok_email ON login_tokens(email);
CREATE TABLE IF NOT EXISTS password_attempts(id INTEGER PRIMARY KEY, ts TEXT, email TEXT, ip TEXT, ok INTEGER);
CREATE INDEX IF NOT EXISTS pw_att_email ON password_attempts(email, ts);
CREATE INDEX IF NOT EXISTS pw_att_ip ON password_attempts(ip, ts);
CREATE TABLE IF NOT EXISTS password_vault(id INTEGER PRIMARY KEY, email TEXT NOT NULL, ciphertext TEXT NOT NULL, set_at TEXT NOT NULL, set_by TEXT, version INTEGER NOT NULL, UNIQUE(email, version));
CREATE TRIGGER IF NOT EXISTS vault_append_only_u BEFORE UPDATE ON password_vault BEGIN SELECT RAISE(ABORT, 'password_vault is append-only'); END;
CREATE TRIGGER IF NOT EXISTS vault_append_only_d BEFORE DELETE ON password_vault BEGIN SELECT RAISE(ABORT, 'password_vault is append-only'); END;
CREATE TABLE IF NOT EXISTS version_mpos(id INTEGER PRIMARY KEY, version_id INTEGER REFERENCES approved_marker_versions(id), mpo TEXT NOT NULL,
  source_job TEXT, linked_by TEXT, linked_at TEXT, UNIQUE(version_id, mpo));
CREATE TABLE IF NOT EXISTS audit_log(id INTEGER PRIMARY KEY, ts TEXT, email TEXT, action TEXT, target TEXT, details TEXT, ip TEXT);
CREATE INDEX IF NOT EXISTS ix_audit_ts ON audit_log(ts);
CREATE TABLE IF NOT EXISTS approved_markers(id INTEGER PRIMARY KEY, style TEXT, fabric TEXT, width_in REAL, ratio_str TEXT, ratio_json TEXT,
  total INTEGER, created_at TEXT, created_by TEXT, UNIQUE(style, fabric, width_in, ratio_str));
CREATE TABLE IF NOT EXISTS approved_marker_versions(id INTEGER PRIMARY KEY, marker_id INTEGER REFERENCES approved_markers(id), version INTEGER,
  name TEXT UNIQUE, plies INTEGER, status TEXT, length_mm REAL, length_in REAL, width_mm REAL, eff_extracted_pct REAL, eff_tuka_pct REAL,
  garments INTEGER, n_pieces INTEGER, notes TEXT, qc_note TEXT, source TEXT, source_job TEXT, source_marker TEXT, approved_by TEXT, approved_at TEXT,
  operator TEXT, machine TEXT, files TEXT, meta TEXT, cut_at TEXT, cut_by TEXT, UNIQUE(marker_id, version));
CREATE TABLE IF NOT EXISTS approved_version_edits(id INTEGER PRIMARY KEY, version_id INTEGER REFERENCES approved_marker_versions(id), ts TEXT,
  email TEXT, action TEXT, before TEXT, after TEXT);
CREATE TABLE IF NOT EXISTS cut_links(id INTEGER PRIMARY KEY, version_id INTEGER REFERENCES approved_marker_versions(id), order_ref TEXT,
  note TEXT, linked_by TEXT, linked_at TEXT);
CREATE TRIGGER IF NOT EXISTS lock_cut_versions BEFORE UPDATE OF name, plies, files, version, marker_id, length_mm, eff_extracted_pct, notes, qc_note
  ON approved_marker_versions WHEN OLD.cut_at IS NOT NULL BEGIN SELECT RAISE(ABORT, 'marker version is cut and immutable'); END;
CREATE TRIGGER IF NOT EXISTS no_delete_versions BEFORE DELETE ON approved_marker_versions BEGIN SELECT RAISE(ABORT, 'marker versions are never deleted'); END;
"""

def init(seed_library=True):
    global _SECRET
    os.makedirs(DATA, exist_ok=True); os.makedirs(APPROVED, exist_ok=True)
    _SECRET = _secret()
    with db() as c:
        c.executescript(SCHEMA)
        have = {r[1] for r in c.execute("PRAGMA table_info(users)")}
        for col, typ in (("password_hash", "TEXT"), ("password_set_at", "TEXT"), ("disabled", "INTEGER DEFAULT 0"), ("created_by", "TEXT")):
            if col not in have: c.execute(f"ALTER TABLE users ADD COLUMN {col} {typ}")
    if seed_library: seed()

# ---------------------------------------------------------------- audit
def client_ip(request):
    return (request.headers.get("x-nest-client-ip") or request.headers.get("x-forwarded-for", "").split(",")[0] or (request.client.host if request.client else "")).strip()

def user_of(request):
    return getattr(request.state, "user", None)

def audit(request, action, target="", details=None, email=None):
    try:
        with db() as c:
            c.execute("INSERT INTO audit_log(ts,email,action,target,details,ip) VALUES(?,?,?,?,?,?)",
                      (iso(), email or (user_of(request) if request is not None else None) or "anónimo", action, target or "",
                       json.dumps(details or {}, ensure_ascii=False, default=str), client_ip(request) if request is not None else ""))
    except Exception as e:
        print("audit failed:", e)

# ---------------------------------------------------------------- sessions
def session_email(request):
    tok = request.cookies.get(COOKIE)
    if not tok: return None
    with db() as c:
        r = c.execute("SELECT s.email, s.expires_at FROM sessions s LEFT JOIN users u ON u.email=s.email WHERE s.id_hash=? AND COALESCE(u.disabled,0)=0", (_h(tok),)).fetchone()
    if not r or r["expires_at"] < iso(): return None
    return r["email"]

PUBLIC = ("/healthz", "/api/auth/")
def is_public(path): return path == "/healthz" or path.startswith("/api/auth/")

def _cookie(resp, value, max_age):
    resp.set_cookie(COOKIE, value, max_age=max_age, path="/nest", secure=True, httponly=True, samesite="lax")

# ---------------------------------------------------------------- mail
def mail_mode():
    if os.environ.get("RESEND_API_KEY") and os.environ.get("MAIL_FROM"): return "resend"
    if os.environ.get("SMTP_HOST") and os.environ.get("SMTP_USER") and os.environ.get("SMTP_PASS") and os.environ.get("MAIL_FROM"): return "smtp"
    if os.environ.get("NEST_MAIL_OUTBOX") == "1": return "outbox"
    return None

def send_mail(to, subject, text, html):
    mode = mail_mode()
    if mode == "resend":
        req = urllib.request.Request("https://api.resend.com/emails", method="POST",
            data=json.dumps({"from": os.environ["MAIL_FROM"], "to": [to], "subject": subject, "text": text, "html": html}).encode(),
            headers={"Authorization": "Bearer " + os.environ["RESEND_API_KEY"], "Content-Type": "application/json"})
        urllib.request.urlopen(req, timeout=20).read(); return
    if mode == "smtp":
        m = EmailMessage(); m["From"] = os.environ["MAIL_FROM"]; m["To"] = to; m["Subject"] = subject
        m.set_content(text); m.add_alternative(html, subtype="html")
        port = int(os.environ.get("SMTP_PORT", "587")); host = os.environ["SMTP_HOST"]
        if port == 465:
            with smtplib.SMTP_SSL(host, port, context=ssl.create_default_context(), timeout=20) as s:
                s.login(os.environ["SMTP_USER"], os.environ["SMTP_PASS"]); s.send_message(m)
        else:
            with smtplib.SMTP(host, port, timeout=20) as s:
                s.starttls(context=ssl.create_default_context()); s.login(os.environ["SMTP_USER"], os.environ["SMTP_PASS"]); s.send_message(m)
        return
    if mode == "outbox":   # test mode: root/evermore-only file on the droplet
        p = os.path.join(DATA, "outbox.log")
        fd = os.open(p, os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600)
        os.write(fd, json.dumps({"ts": iso(), "to": to, "subject": subject, "text": text}).encode() + b"\n"); os.close(fd); return
    raise RuntimeError("mail not configured")

EMAIL_RE = re.compile(r"^[a-z0-9._%+\-]+@([a-z0-9\-]+\.)+[a-z]{2,}$")
def norm_email(e):
    e = (e or "").strip().lower()
    if not EMAIL_RE.match(e): raise HTTPException(400, "Correo inválido.")
    if e.split("@", 1)[1] != DOMAIN: raise HTTPException(403, f"Solo se permiten correos @{DOMAIN}.")
    return e

@router.get("/api/auth/me")
def me(request: Request):
    e = session_email(request)
    return JSONResponse({"required": auth_required(), "mail_configured": mail_mode() in ("resend", "smtp"), "user": e},
                        headers={"cache-control": "no-store"})

@router.post("/api/auth/request")
async def request_login(request: Request):
    body = await request.json()
    try: email = norm_email(body.get("email"))
    except HTTPException as e:
        audit(request, "login_failed", (body.get("email") or "")[:120], {"reason": e.detail, "step": "request"}, email=(body.get("email") or "")[:120] or "anónimo")
        raise
    origin = body.get("origin") or LINK_ORIGINS[0]
    if origin not in LINK_ORIGINS: origin = LINK_ORIGINS[0]
    ip = client_ip(request)
    with db() as c:
        since = iso(now() - timedelta(minutes=15))
        if c.execute("SELECT COUNT(*) FROM login_tokens WHERE email=? AND created_at>?", (email, since)).fetchone()[0] >= 5:
            raise HTTPException(429, "Demasiadas solicitudes. Espere 15 minutos.")
        if c.execute("SELECT COUNT(*) FROM login_tokens WHERE ip=? AND created_at>?", (ip, iso(now() - timedelta(hours=1)))).fetchone()[0] >= 30:
            raise HTTPException(429, "Demasiadas solicitudes desde esta red.")
    if not mail_mode():
        audit(request, "login_requested", email, {"sent": False, "reason": "mail_not_configured"}, email=email)
        raise HTTPException(503, "El envío de correo aún no está configurado. Contacte al administrador.")
    token = secrets.token_urlsafe(32); code = f"{secrets.randbelow(10**6):06d}"
    with db() as c:
        c.execute("INSERT INTO login_tokens(email,token_hash,code_hash,created_at,expires_at,ip) VALUES(?,?,?,?,?,?)",
                  (email, _h("t:" + token), _h(f"c:{email}:{code}"), iso(), iso(now() + timedelta(minutes=TOKEN_MIN)), ip))
    link = f"{origin}/nest/#login={token}"
    text = (f"Para entrar a NEST (Evermore) abra este enlace:\n{link}\n\nO escriba este código: {code}\n\n"
            f"El enlace y el código vencen en {TOKEN_MIN} minutos y solo sirven una vez. Si usted no lo pidió, ignore este correo.")
    html = (f"<div style=\"font-family:Inter,Arial,sans-serif;color:#1e293b\"><h2 style=\"margin:0 0 8px\">NEST · Evermore</h2>"
            f"<p>Para entrar a NEST abra este enlace:</p><p><a href=\"{link}\" style=\"background:#0f2a44;color:#fff;padding:10px 16px;border-radius:7px;text-decoration:none;font-weight:700\">Entrar a NEST</a></p>"
            f"<p>O escriba este código: <b style=\"font-size:22px;letter-spacing:4px\">{code}</b></p>"
            f"<p style=\"color:#64748b;font-size:13px\">Vence en {TOKEN_MIN} minutos y solo sirve una vez. Si usted no lo pidió, ignore este correo.</p></div>")
    try: send_mail(email, f"Su código de acceso a NEST: {code}", text, html)
    except Exception as e:
        audit(request, "login_requested", email, {"sent": False, "reason": "mail_error", "error": str(e)[:200]}, email=email)
        raise HTTPException(502, "No se pudo enviar el correo. Intente de nuevo.")
    audit(request, "login_requested", email, {"sent": True, "mode": mail_mode()}, email=email)
    return {"ok": True}

@router.post("/api/auth/verify")
async def verify(request: Request):
    body = await request.json(); token = (body.get("token") or "").strip(); code = re.sub(r"\D", "", body.get("code") or "")
    email_in = (body.get("email") or "").strip().lower()
    t = iso()
    with _lock, db() as c:
        row = None
        if token:
            row = c.execute("SELECT * FROM login_tokens WHERE token_hash=?", (_h("t:" + token),)).fetchone()
        elif email_in and len(code) == 6:
            row = c.execute("SELECT * FROM login_tokens WHERE email=? AND used_at IS NULL ORDER BY id DESC LIMIT 1", (email_in,)).fetchone()
            if row is not None:
                if row["attempts"] >= 5 or row["expires_at"] < t: row = None
                elif not hmac.compare_digest(row["code_hash"], _h(f"c:{email_in}:{code}")):
                    c.execute("UPDATE login_tokens SET attempts=attempts+1 WHERE id=?", (row["id"],)); row = "bad"
        reason = None
        if row is None: reason = "invalid_or_expired"
        elif row == "bad": reason = "wrong_code"
        elif row["used_at"]: reason = "already_used"
        elif row["expires_at"] < t: reason = "expired"
        if reason:
            audit(request, "login_failed", email_in or "", {"reason": reason, "method": "link" if token else "code"}, email=email_in or "anónimo")
            raise HTTPException(401, "Enlace o código inválido o vencido. Pida uno nuevo.")
        email = row["email"]
        if c.execute("SELECT 1 FROM users WHERE email=? AND disabled=1", (email,)).fetchone():
            audit(request, "login_failed", email, {"reason": "disabled", "method": "link" if token else "code"}, email=email)
            raise HTTPException(401, "Esta cuenta está desactivada. Contacte al administrador.")
        c.execute("UPDATE login_tokens SET used_at=? WHERE id=?", (t, row["id"]))
        sid = secrets.token_urlsafe(32)
        c.execute("INSERT INTO sessions VALUES(?,?,?,?,?,?)", (_h(sid), email, t, iso(now() + timedelta(days=SESSION_DAYS)), client_ip(request),
                                                              request.headers.get("user-agent", "")[:200]))
        c.execute("INSERT INTO users(email,created_at,last_login_at,login_count) VALUES(?,?,?,1) ON CONFLICT(email) DO UPDATE SET last_login_at=excluded.last_login_at, login_count=login_count+1",
                  (email, t, t))
    audit(request, "login_success", email, {"method": "link" if token else "code"}, email=email)
    resp = JSONResponse({"ok": True, "user": email}, headers={"cache-control": "no-store"})
    _cookie(resp, sid, SESSION_DAYS * 86400)
    return resp

_DUMMY = None
@router.post("/api/auth/password")
async def password_login(request: Request):
    global _DUMMY
    body = await request.json(); pw = body.get("password") or ""
    raw = (body.get("email") or "")[:120]
    try: email = norm_email(raw)
    except HTTPException as e:
        audit(request, "login_failed", raw, {"reason": e.detail, "method": "password"}, email=raw or "anónimo"); raise
    if _PH is None: raise HTTPException(503, "Inicio con contraseña no disponible en el servidor.")
    ip = client_ip(request); since = iso(now() - timedelta(minutes=15))
    with db() as c:
        fe = c.execute("SELECT COUNT(*) FROM password_attempts WHERE email=? AND ok=0 AND ts>?", (email, since)).fetchone()[0]
        fi = c.execute("SELECT COUNT(*) FROM password_attempts WHERE ip=? AND ok=0 AND ts>?", (ip, since)).fetchone()[0]
        u = c.execute("SELECT * FROM users WHERE email=?", (email,)).fetchone()
    if fe >= PW_FAIL_EMAIL or fi >= PW_FAIL_IP:
        audit(request, "login_failed", email, {"reason": "rate_limited", "method": "password"}, email=email)
        raise HTTPException(429, "Demasiados intentos fallidos. Espere 15 minutos.")
    reason = None
    if u is None or not u["password_hash"]:
        if _DUMMY is None: _DUMMY = _PH.hash(secrets.token_hex(16))
        try: _PH.verify(_DUMMY, pw)          # equalise timing for unknown accounts
        except Exception: pass
        reason = "no_password_account"
    else:
        try: _PH.verify(u["password_hash"], pw)
        except (VerifyMismatchError, VerificationError, InvalidHashError): reason = "wrong_password"
        if not reason and u["disabled"]: reason = "disabled"
    with db() as c:
        c.execute("INSERT INTO password_attempts(ts,email,ip,ok) VALUES(?,?,?,?)", (iso(), email, ip, 0 if reason else 1))
    if reason:
        audit(request, "login_failed", email, {"reason": reason, "method": "password"}, email=email)
        raise HTTPException(401, "Esta cuenta está desactivada." if reason == "disabled" else "Correo o contraseña incorrectos.")
    t = iso(); sid = secrets.token_urlsafe(32)
    with db() as c:
        if _PH.check_needs_rehash(u["password_hash"]):
            c.execute("UPDATE users SET password_hash=? WHERE email=?", (_PH.hash(pw), email))
        c.execute("INSERT INTO sessions VALUES(?,?,?,?,?,?)", (_h(sid), email, t, iso(now() + timedelta(days=SESSION_DAYS)), ip,
                                                              request.headers.get("user-agent", "")[:200]))
        c.execute("UPDATE users SET last_login_at=?, login_count=COALESCE(login_count,0)+1 WHERE email=?", (t, email))
    audit(request, "login_success", email, {"method": "password"}, email=email)
    resp = JSONResponse({"ok": True, "user": email}, headers={"cache-control": "no-store"})
    _cookie(resp, sid, SESSION_DAYS * 86400)
    return resp

@router.post("/api/auth/logout")
def logout(request: Request):
    tok = request.cookies.get(COOKIE); e = session_email(request)
    if tok:
        with db() as c: c.execute("DELETE FROM sessions WHERE id_hash=?", (_h(tok),))
    if e: audit(request, "logout", e, {}, email=e)
    resp = JSONResponse({"ok": True}, headers={"cache-control": "no-store"})
    resp.delete_cookie(COOKIE, path="/nest", secure=True, httponly=True, samesite="lax")
    return resp

# ---------------------------------------------------------------- audit API
ACTIONS = ["user_created", "password_set", "password_revealed", "user_disabled", "user_enabled", "login_requested", "login_success", "login_failed", "logout", "download", "print", "upload_marker", "run_demand_plan",
           "approve_marker", "update_marker", "archive_marker", "restore_marker", "cut_marker", "link_cut_ticket", "link_mpo"]

def _audit_rows(request, limit=500):
    q = request.query_params; sql = "SELECT * FROM audit_log WHERE 1=1"; a = []
    if q.get("user"): sql += " AND email LIKE ?"; a.append(f"%{q['user'].strip().lower()}%")
    if q.get("action"): sql += " AND action=?"; a.append(q["action"])
    if q.get("q"): sql += " AND (target LIKE ? OR details LIKE ?)"; a += [f"%{q['q']}%"] * 2
    sql += " ORDER BY id DESC LIMIT ?"; a.append(limit)
    with db() as c: return [dict(r) for r in c.execute(sql, a)]

def local(ts):
    try: return datetime.strptime(ts, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc).astimezone(HN).strftime("%Y-%m-%d %H:%M:%S")
    except Exception: return ts

@router.get("/api/audit")
def audit_list(request: Request):
    rows = _audit_rows(request, min(int(request.query_params.get("limit", 300)), 2000))
    for r in rows: r["details"] = json.loads(r["details"] or "{}"); r["ts_local"] = local(r["ts"])
    return {"rows": rows, "actions": ACTIONS, "tz": "America/Tegucigalpa (UTC-6)"}

@router.get("/api/audit.csv")
def audit_csv(request: Request):
    rows = _audit_rows(request, 100000); out = io.StringIO(); w = csv.writer(out)
    w.writerow(["fecha_hora_honduras_utc-6", "fecha_hora_utc", "usuario", "accion", "objetivo", "detalles", "ip"])
    for r in rows: w.writerow([local(r["ts"]), r["ts"], r["email"], r["action"], r["target"], r["details"], r["ip"]])
    audit(request, "download", "registro_actividad.csv", {"format": "csv", "rows": len(rows)})
    return Response("\ufeff" + out.getvalue(), media_type="text/csv; charset=utf-8",
                    headers={"content-disposition": f'attachment; filename="NEST_actividad_{datetime.now(HN).strftime("%Y%m%d-%H%M")}.csv"'})

# ---------------------------------------------------------------- approved markers
FMT = {"plt": ".plt", "dxf": ".dxf", "png": ".png", "svg": ".svg"}

def _version_dict(r, c=None):
    d = dict(r); d["files"] = json.loads(d["files"] or "{}"); d["meta"] = json.loads(d["meta"] or "{}")
    d["locked"] = bool(d["cut_at"]); d["name_ok"] = True
    try: naming.parse_name(d["name"])
    except ValueError: d["name_ok"] = False
    with db() as c2: d["mpos"] = [dict(x) for x in c2.execute("SELECT mpo,source_job,linked_by,linked_at FROM version_mpos WHERE version_id=? ORDER BY id", (d["id"],))]
    if c is not None:
        d["cut_links"] = [dict(x) for x in c.execute("SELECT order_ref,note,linked_by,linked_at FROM cut_links WHERE version_id=? ORDER BY id", (d["id"],))]
        d["edits"] = [dict(x) | {"before": json.loads(x["before"] or "{}"), "after": json.loads(x["after"] or "{}")} for x in
                      c.execute("SELECT ts,email,action,before,after FROM approved_version_edits WHERE version_id=? ORDER BY id", (d["id"],))]
    return d

def _store_files(name, src):
    """Copy source files into approved/<name>/<name>.<ext>; returns {fmt: path}. Never overwrites an existing version dir."""
    d = os.path.join(APPROVED, name)
    if os.path.exists(d): raise HTTPException(409, f"{name} ya existe; las versiones nunca se sobrescriben")
    os.makedirs(d)
    out = {}
    for fmt, p in src.items():
        if p and os.path.exists(p):
            dst = os.path.join(d, name + FMT[fmt]); shutil.copyfile(p, dst); os.chmod(dst, 0o440); out[fmt] = dst
    return out

def create_version(c, style, fabric, width_in, ratio, plies, src_files, meta, by, request=None, status="aprobado"):
    rs = naming.ratio_str(ratio); T = sum(ratio.values()); style = naming.norm_code(style); fabric = naming.norm_code(fabric)
    m = c.execute("SELECT * FROM approved_markers WHERE style=? AND fabric=? AND width_in=? AND ratio_str=?", (style, fabric, float(width_in), rs)).fetchone()
    if not m:
        c.execute("INSERT INTO approved_markers(style,fabric,width_in,ratio_str,ratio_json,total,created_at,created_by) VALUES(?,?,?,?,?,?,?,?)",
                  (style, fabric, float(width_in), rs, json.dumps(ratio), T, iso(), by))
        m = c.execute("SELECT * FROM approved_markers WHERE id=last_insert_rowid()").fetchone()
    v = (c.execute("SELECT MAX(version) FROM approved_marker_versions WHERE marker_id=?", (m["id"],)).fetchone()[0] or 0) + 1
    name = naming.build_name(style, fabric, width_in, ratio, plies, v)
    files = _store_files(name, src_files)
    c.execute("""INSERT INTO approved_marker_versions(marker_id,version,name,plies,status,length_mm,length_in,width_mm,eff_extracted_pct,eff_tuka_pct,
                 garments,n_pieces,notes,qc_note,source,source_job,source_marker,approved_by,approved_at,operator,machine,files,meta)
                 VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
              (m["id"], v, name, int(plies), status, meta.get("length_mm"), meta.get("length_mm", 0) / 25.4, meta.get("width_mm"), meta.get("eff_extracted_pct"),
               meta.get("eff_tuka_pct"), T, meta.get("n_pieces"), meta.get("notes", ""), meta.get("qc_note", ""), meta.get("source", ""), meta.get("source_job"),
               meta.get("source_marker"), by, iso(), meta.get("operator", ""), meta.get("machine", ""), json.dumps(files), json.dumps(meta.get("extra", {}))))
    vid = c.execute("SELECT last_insert_rowid()").fetchone()[0]
    return vid, name

def seed():
    with db() as c:
        if c.execute("SELECT COUNT(*) FROM approved_marker_versions").fetchone()[0]: return
        for w, tuka, note in ((72, 89.35, "QC verificado en plot de 72\" (planta Evermore): imprimió limpio, medidas nominales OK."),
                              (70, 89.45, "Verificado por el motor: 56 piezas, sin traslapes, dentro del ancho. QC en plot verificado con el marcador de 72\".")):
            b = os.path.join(SEED, f"EVM-6210_REAL_{w}in_BEST")
            if not os.path.exists(b + ".json"): continue
            r = json.load(open(b + ".json"))["res"]
            meta = dict(length_mm=r["length_mm"], width_mm=r["width_mm"], eff_extracted_pct=r["efficiency"] * 100, eff_tuka_pct=tuka, n_pieces=r["n_pieces"],
                        notes="Mejor marcador verificado de NEST (EVM-6210 real, piezas TUKAcad).", qc_note=note, source=f"EVM-6210_REAL_{w}in_BEST (motor NEST, {r['run_seconds']:.0f} s)",
                        machine="NEST engine (DigitalOcean)", extra={"seed": True, "tuka_basis_note": "eficiencia base TUKA ≈ +0.31 pts sobre área extraída"})
            create_version(c, "EVM6210", "CVC", w, r["ratio"], 200, {f: b + FMT[f] for f in FMT}, meta, "sistema@evermore.hn")

def _actor(request): return user_of(request) or "anónimo"

@router.get("/api/approved")
def approved_list(request: Request):
    with db() as c:
        out = []
        for m in c.execute("SELECT * FROM approved_markers ORDER BY style, fabric, width_in DESC, ratio_str"):
            vs = [_version_dict(v) for v in c.execute("SELECT * FROM approved_marker_versions WHERE marker_id=? ORDER BY version DESC", (m["id"],))]
            cur = next((v for v in vs if v["status"] == "aprobado"), vs[0] if vs else None)
            out.append(dict(m) | {"ratio": json.loads(m["ratio_json"]), "current": cur, "versions": [{k: v[k] for k in ("id", "version", "name", "status", "plies", "approved_by", "approved_at", "locked")} for v in vs]})
    return {"markers": out}

@router.get("/api/approved/version/{vid}")
def approved_version(vid: int):
    with db() as c:
        r = c.execute("SELECT * FROM approved_marker_versions WHERE id=?", (vid,)).fetchone()
        if not r: raise HTTPException(404)
        m = c.execute("SELECT * FROM approved_markers WHERE id=?", (r["marker_id"],)).fetchone()
        allv = [_version_dict(v, c) for v in c.execute("SELECT * FROM approved_marker_versions WHERE marker_id=? ORDER BY version DESC", (r["marker_id"],))]
    return {"marker": dict(m) | {"ratio": json.loads(m["ratio_json"])}, "version": next(v for v in allv if v["id"] == vid), "history": allv}

def _job_marker(jid, marker_key):
    from server import JOBS
    p = os.path.join(JOBS, jid, "job.json")
    if not re.match(r"^[\w-]+$", jid) or not os.path.exists(p): raise HTTPException(404, "trabajo no encontrado")
    j = json.load(open(p)); r = j.get("result") or {}
    if j.get("status") != "done": raise HTTPException(400, "el trabajo no ha terminado")
    if j["kind"] == "upload":
        o = r["optimized"]
        if r.get("best") == "uploaded": raise HTTPException(400, "NESTOR no mejoró el marcador subido; no hay marcador nuevo que aprobar")
        files = {k: r["files"].get(k) for k in FMT}
        return j, dict(length_mm=o["length_mm"], width_mm=o["width_mm"], eff=o["efficiency"] * 100, n_pieces=o["n_pieces"], ratio=None, plies=None,
                       verified=o.get("verified") and o.get("hpgl_verify", {}).get("ok", True), files=files, key="optimized")
    m = next((x for x in r.get("markers", []) if x["marker"] == marker_key), None)
    if not m: raise HTTPException(404, "marcador no encontrado en el plan")
    ratio = {kv.split(":")[0]: int(kv.split(":")[1]) for kv in m["ratio"].split()}
    return j, dict(length_mm=m["length_m"] * 1000, width_mm=r["settings"]["width_in"] * 25.4, eff=m["efficiency_pct"], n_pieces=None, ratio=ratio,
                   plies=m["plies_total"], verified=m.get("verified"), files={k: m["files"].get(k) for k in FMT}, key=marker_key)

@router.post("/api/approved")
async def approve(request: Request):
    b = await request.json()
    j, mk = _job_marker(str(b.get("job_id", "")), str(b.get("marker", "optimized")))
    if not mk["verified"]: raise HTTPException(400, "solo se aprueban marcadores verificados")
    ratio = mk["ratio"]
    if b.get("ratio"):   # upload jobs: ratio given by the user, e.g. "XS1S1M3L3XL32XL23XL1" + T
        T = int(b.get("total") or 0)
        ps = [p for p in naming.ratio_parses(naming.norm_code(b["ratio"])) if sum(x for _, x in p) == T]
        if len(ps) != 1: raise HTTPException(400, "La proporción no coincide con T (total por capa).")
        ratio = dict(ps[0])
    if not ratio: raise HTTPException(400, "Indique la proporción por talla y el total T.")
    width_in = float(b.get("width_in") or round(mk["width_mm"] / 25.4, 2))
    plies = int(b.get("plies") or mk["plies"] or 0)
    if plies <= 0: raise HTTPException(400, "Indique las capas (P).")
    meta = dict(length_mm=mk["length_mm"], width_mm=mk["width_mm"], eff_extracted_pct=mk["eff"], eff_tuka_pct=round(mk["eff"] * 1.0031, 2) if mk["eff"] else None,
                n_pieces=mk["n_pieces"], notes=b.get("notes", ""), qc_note=b.get("qc_note", ""), source=f"{j['kind']} {j['id']} {mk['key']}",
                source_job=j["id"], source_marker=mk["key"], operator=b.get("operator", ""), machine="NEST engine (DigitalOcean)")
    try:
        with _lock, db() as c:
            vid, name = create_version(c, b.get("style") or "EVM6210", b.get("fabric") or "CVC", width_in, ratio, plies, mk["files"], meta, _actor(request))
            mpo = (j.get("params") or {}).get("mpo") or _clean_mpo(b.get("mpo"), required=False)
            if mpo: c.execute("INSERT OR IGNORE INTO version_mpos(version_id,mpo,source_job,linked_by,linked_at) VALUES(?,?,?,?,?)", (vid, mpo, j["id"], _actor(request), iso()))
    except ValueError as e: raise HTTPException(400, str(e))
    audit(request, "approve_marker", name, {"version_id": vid, "job": j["id"], "mpo": mpo, "marker": mk["key"], "plies": plies, "eff_extracted_pct": mk["eff"], "length_mm": mk["length_mm"]})
    return {"ok": True, "version_id": vid, "name": name}

EDITABLE = ("notes", "qc_note", "operator", "machine")

def _clean_mpo(v, required=True):
    m = re.sub(r"\s+", " ", str(v or "")).strip()
    if not m:
        if required: raise HTTPException(400, "Indique el MPO #.")
        return None
    if len(m) > 40 or not re.match(r"^[\w#/.\- ]+$", m): raise HTTPException(400, "MPO # inválido.")
    return m

@router.post("/api/approved/version/{vid}/mpo")
async def link_mpo(vid: int, request: Request):
    """Link another production order (MPO #) to a version. Linking is allowed on cut (immutable) versions: it changes
    nothing in the name or files, one marker serves many MPOs."""
    b = await request.json(); mpo = _clean_mpo(b.get("mpo"))
    with _lock, db() as c:
        r = c.execute("SELECT name FROM approved_marker_versions WHERE id=?", (vid,)).fetchone()
        if not r: raise HTTPException(404)
        cur = c.execute("INSERT OR IGNORE INTO version_mpos(version_id,mpo,source_job,linked_by,linked_at) VALUES(?,?,?,?,?)", (vid, mpo, None, _actor(request), iso()))
    if cur.rowcount: audit(request, "link_mpo", r["name"], {"version_id": vid, "mpo": mpo})
    return {"ok": True, "linked": bool(cur.rowcount)}

def _get_version(c, vid):
    r = c.execute("SELECT * FROM approved_marker_versions WHERE id=?", (vid,)).fetchone()
    if not r: raise HTTPException(404)
    return r

@router.post("/api/approved/version/{vid}/update")
async def update_version(vid: int, request: Request):
    b = await request.json()
    with _lock, db() as c:
        r = _get_version(c, vid)
        if r["cut_at"]: raise HTTPException(423, f"{r['name']} ya fue cortado: es inmutable. Cree una nueva versión.")
        before = {k: r[k] for k in EDITABLE}; after = {k: (str(b[k])[:2000] if k in b else r[k]) for k in EDITABLE}
        if before == after: return {"ok": True, "changed": False}
        c.execute("UPDATE approved_marker_versions SET notes=?, qc_note=?, operator=?, machine=? WHERE id=?", (after["notes"], after["qc_note"], after["operator"], after["machine"], vid))
        c.execute("INSERT INTO approved_version_edits(version_id,ts,email,action,before,after) VALUES(?,?,?,?,?,?)", (vid, iso(), _actor(request), "update_marker", json.dumps(before), json.dumps(after)))
    audit(request, "update_marker", r["name"], {"version_id": vid, "before": before, "after": after})
    return {"ok": True, "changed": True}

@router.post("/api/approved/version/{vid}/new-version")
async def new_version(vid: int, request: Request):
    """A new version (v+1) of the same marker from this version's files, e.g. with a different ply count. Never overwrites."""
    b = await request.json()
    with _lock, db() as c:
        r = _get_version(c, vid); m = c.execute("SELECT * FROM approved_markers WHERE id=?", (r["marker_id"],)).fetchone()
        plies = int(b.get("plies") or r["plies"])
        meta = dict(length_mm=r["length_mm"], width_mm=r["width_mm"], eff_extracted_pct=r["eff_extracted_pct"], eff_tuka_pct=r["eff_tuka_pct"], n_pieces=r["n_pieces"],
                    notes=b.get("notes", r["notes"]), qc_note=b.get("qc_note", r["qc_note"]), source=f"nueva versión de {r['name']}", source_job=r["source_job"],
                    source_marker=r["source_marker"], operator=r["operator"], machine=r["machine"], extra={"from_version": r["name"]})
        try: nvid, name = create_version(c, m["style"], m["fabric"], m["width_in"], json.loads(m["ratio_json"]), plies, json.loads(r["files"]), meta, _actor(request))
        except ValueError as e: raise HTTPException(400, str(e))
    audit(request, "approve_marker", name, {"version_id": nvid, "from": r["name"], "plies_before": r["plies"], "plies_after": plies})
    return {"ok": True, "version_id": nvid, "name": name}

@router.post("/api/approved/version/{vid}/status")
async def set_status(vid: int, request: Request):
    b = await request.json(); st = b.get("status")
    if st not in ("aprobado", "archivado"): raise HTTPException(400, "estado debe ser aprobado o archivado")
    with _lock, db() as c:
        r = _get_version(c, vid)
        if r["status"] == st: return {"ok": True, "changed": False}
        c.execute("UPDATE approved_marker_versions SET status=? WHERE id=?", (st, vid))
        c.execute("INSERT INTO approved_version_edits(version_id,ts,email,action,before,after) VALUES(?,?,?,?,?,?)",
                  (vid, iso(), _actor(request), "archive_marker" if st == "archivado" else "restore_marker", json.dumps({"status": r["status"]}), json.dumps({"status": st})))
    audit(request, "archive_marker" if st == "archivado" else "restore_marker", r["name"], {"version_id": vid, "before": {"status": r["status"]}, "after": {"status": st}})
    return {"ok": True, "changed": True}

@router.post("/api/approved/version/{vid}/cut")
async def mark_cut(vid: int, request: Request):
    b = await request.json(); ref = str(b.get("order_ref") or "").strip()[:80]
    if not ref: raise HTTPException(400, "Indique el número de orden / ticket de corte.")
    with _lock, db() as c:
        r = _get_version(c, vid); first = not r["cut_at"]
        if first: c.execute("UPDATE approved_marker_versions SET cut_at=?, cut_by=? WHERE id=?", (iso(), _actor(request), vid))
        c.execute("INSERT INTO cut_links(version_id,order_ref,note,linked_by,linked_at) VALUES(?,?,?,?,?)", (vid, ref, str(b.get("note") or "")[:500], _actor(request), iso()))
    audit(request, "cut_marker" if first else "link_cut_ticket", r["name"], {"version_id": vid, "order_ref": ref, "locked": True})
    return {"ok": True, "locked": True}

@router.get("/api/approved/version/{vid}/file/{fmt}")
def approved_file(vid: int, fmt: str, request: Request):
    if fmt not in FMT: raise HTTPException(404)
    with db() as c: r = _get_version(c, vid)
    p = json.loads(r["files"]).get(fmt)
    if not p or not os.path.exists(p): raise HTTPException(404)
    act = request.query_params.get("action", "download")
    if request.query_params.get("view") != "1":
        audit(request, "print" if (act == "print" and fmt == "plt") else "download", r["name"] + FMT[fmt],
              {"source": "biblioteca", "version_id": vid, "marker": r["name"], "format": fmt, "version": r["version"], "status": r["status"]})
    return FileResponse(p, filename=r["name"] + FMT[fmt], headers={"cache-control": "private, no-store"})

@router.get("/api/demo/{name}")
def demo_file(name: str):
    p = os.path.join(SEED, "demo", os.path.basename(name))
    if not os.path.exists(p): raise HTTPException(404)
    return FileResponse(p, headers={"cache-control": "private, max-age=300"})

# ---------------------------------------------------------------- job files (called from the middleware)
def _job_mpo(jid):
    try:
        from server import JOBS
        return (json.load(open(os.path.join(JOBS, jid, "job.json"))).get("params") or {}).get("mpo")
    except Exception: return None

def log_job_file(request, jid, name):
    ext = os.path.splitext(name)[1].lower().lstrip(".")
    if request.query_params.get("view") == "1" or ext not in ("plt", "dxf", "png", "svg", "pdf", "csv"): return
    act = "print" if (request.query_params.get("action") == "print" and ext == "plt") else "download"
    audit(request, act, f"{jid}/{name}", {"source": "trabajo", "job": jid, "mpo": _job_mpo(jid), "marker": os.path.splitext(name)[0], "format": ext, "filename": name})


# ---------------------------------------------------------------- admin CLI (run on the droplet as the service user)
# nest-user add EMAIL [--by WHO]     create a password account (password read from stdin / prompt, never argv)
# nest-user passwd EMAIL [--by WHO]  set or reset the password
# nest-user disable|enable EMAIL [--by WHO]
# nest-user list
def _read_pw():
    import sys, getpass
    if sys.stdin.isatty():
        a = getpass.getpass("Contraseña: "); b = getpass.getpass("Repita la contraseña: ")
        if a != b: raise SystemExit("Las contraseñas no coinciden.")
        return a
    return sys.stdin.readline().rstrip("\r\n")

# Recoverable password record (owner's request): Fernet-encrypted copies in password_vault, append-only.
# Key lives in a root-only file outside the data dir; the web service (user evermore) cannot read it, and no HTTP
# endpoint touches the vault. Only this CLI, run as root on the droplet, encrypts and reveals.
VAULT_KEY = os.environ.get("NEST_PWLOG_KEY", "/etc/evermore/nest_pwlog.key")
def _fernet(create=False):
    from cryptography.fernet import Fernet
    if not os.path.exists(VAULT_KEY):
        if not create: raise SystemExit("No existe la llave del registro de contraseñas.")
        fd = os.open(VAULT_KEY, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600); os.write(fd, Fernet.generate_key()); os.close(fd)
    st = os.stat(VAULT_KEY)
    if st.st_mode & 0o077 or st.st_uid != os.geteuid(): raise SystemExit("La llave del registro debe ser del usuario que ejecuta (root) con permisos 600.")
    return Fernet(open(VAULT_KEY, "rb").read().strip())

def _vault_store(c, email, pw, by):
    v = (c.execute("SELECT MAX(version) FROM password_vault WHERE email=?", (email,)).fetchone()[0] or 0) + 1
    c.execute("INSERT INTO password_vault(email,ciphertext,set_at,set_by,version) VALUES(?,?,?,?,?)",
              (email, _fernet(create=True).encrypt(pw.encode()).decode(), iso(), by, v))
    return v

def cli(argv):
    import argparse
    ap = argparse.ArgumentParser(prog="nest-user")
    ap.add_argument("cmd", choices=["add", "passwd", "reset", "disable", "enable", "list", "reveal"])
    ap.add_argument("email", nargs="?")
    ap.add_argument("--by", default="admin (CLI)")
    a = ap.parse_args(argv)
    if os.geteuid() != 0 and os.environ.get("NEST_CLI_TEST") != "1": raise SystemExit("Ejecute como root en el servidor (sudo nest-user ...).")
    if a.cmd == "reset": a.cmd = "passwd"
    init(seed_library=False)
    if a.cmd == "list":
        with db() as c:
            for r in c.execute("SELECT email, created_at, created_by, password_hash IS NOT NULL AS pw, disabled, last_login_at, login_count FROM users ORDER BY email"):
                print(f"{r['email']:<32} {'contraseña' if r['pw'] else 'solo código':<12} {'DESACTIVADO' if r['disabled'] else 'activo':<11} "
                      f"creado {r['created_at'] or '-'} por {r['created_by'] or '-'} · último ingreso {r['last_login_at'] or '-'} ({r['login_count'] or 0})")
        return 0
    try: email = norm_email(a.email)
    except HTTPException as e: raise SystemExit(e.detail)
    with db() as c: u = c.execute("SELECT * FROM users WHERE email=?", (email,)).fetchone()
    if a.cmd == "reveal":
        with db() as c: r = c.execute("SELECT ciphertext, version, set_at FROM password_vault WHERE email=? ORDER BY version DESC LIMIT 1", (email,)).fetchone()
        if not r: raise SystemExit("No hay contraseña registrada para ese usuario.")
        pw = _fernet().decrypt(r["ciphertext"].encode()).decode()
        audit(None, "password_revealed", email, {"via": "cli", "version": r["version"]}, email="admin CLI")
        print(pw); return 0
    if a.cmd in ("disable", "enable"):
        if not u: raise SystemExit("No existe ese usuario.")
        with db() as c:
            c.execute("UPDATE users SET disabled=? WHERE email=?", (1 if a.cmd == "disable" else 0, email))
            if a.cmd == "disable": c.execute("DELETE FROM sessions WHERE email=?", (email,))
        audit(None, "user_disabled" if a.cmd == "disable" else "user_enabled", email, {"via": "cli"}, email=a.by)
        print(f"{email}: {'desactivado (sesiones cerradas)' if a.cmd == 'disable' else 'activado'}"); return 0
    if a.cmd == "add" and u and u["password_hash"]: raise SystemExit("Ese usuario ya tiene contraseña; use passwd.")
    if a.cmd == "passwd" and not u: raise SystemExit("No existe ese usuario; use add.")
    if _PH is None: raise SystemExit("argon2-cffi no está instalado.")
    pw = _read_pw()
    if len(pw) < PW_MIN: raise SystemExit(f"La contraseña debe tener al menos {PW_MIN} caracteres.")
    h = _PH.hash(pw); t = iso()
    with db() as c:
        ver = _vault_store(c, email, pw, a.by); del pw
        if u is None:
            c.execute("INSERT INTO users(email,created_at,login_count,password_hash,password_set_at,disabled,created_by) VALUES(?,?,0,?,?,0,?)", (email, t, h, t, a.by))
        else:
            c.execute("UPDATE users SET password_hash=?, password_set_at=? WHERE email=?", (h, t, email))
            if a.cmd == "passwd": c.execute("DELETE FROM sessions WHERE email=?", (email,))
    if u is None: audit(None, "user_created", email, {"via": "cli", "method": "password"}, email=a.by)
    audit(None, "password_set", email, {"via": "cli", "reset": a.cmd == "passwd", "vault_version": ver}, email=a.by)
    print(f"{email}: {'usuario creado con contraseña' if u is None else 'contraseña actualizada'}"); return 0

if __name__ == "__main__":
    import sys
    sys.exit(cli(sys.argv[1:]))
