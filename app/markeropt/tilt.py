"""Optional small off-grain tilt (knits, only if the plant's QA allows it).
tilt_deg = 0 -> exactly the base rotation set (today's behaviour).
tilt_deg = 1 -> base +/-0.5, +/-1.0 ; tilt_deg = 2 -> base +/-0.5 ... +/-2.0 (0.5 deg steps)."""
STEP = 0.5
ALLOWED = (0, 1, 2)

def expand(base, tilt_deg=0):
    base = [float(b) for b in base]
    t = float(tilt_deg or 0)
    if t <= 0: return [int(b) if float(b).is_integer() else b for b in base]
    if t not in ALLOWED: raise ValueError(f"tilt must be one of {ALLOWED} degrees")
    n = int(round(t / STEP)); out = []
    for b in base:
        for k in range(-n, n + 1):
            a = round((b + k * STEP) % 360, 6)
            if a not in out: out.append(a)
    return out

def tilt_of(rot):
    """Signed deviation (deg) of a placement rotation from the nearest grain direction (0 or 180)."""
    r = float(rot) % 360
    d = min((r - g for g in (0, 180, 360)), key=abs)
    return round(d, 6)
