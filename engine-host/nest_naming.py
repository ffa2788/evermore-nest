"""Canonical marker nomenclature (FFA spec):  {STYLE}-{FABRIC}-W{WIDTH}-{RATIO}-T{TOTAL}-P{PLIES}-v{VERSION}
e.g. EVM6210-CVC-W60-S1M2L2XL1-T6-P24-v3. T = garments per ply (deliberate redundancy: the ratio digits must sum to T).
Ratio is written in canonical size order; parsing is a search over that order, and exactly one monotonic parse may sum to T."""
import re
SIZES = ["XS", "S", "M", "L", "XL", "2XL", "3XL", "4XL", "5XL", "6XL"]
NAME_RE = re.compile(r"^([A-Z0-9]+)-([A-Z0-9]+)-W(\d+(?:\.\d+)?)-([A-Z0-9]+)-T(\d+)-P(\d+)-v(\d+)$")

def norm_code(s):
    s = re.sub(r"[^A-Za-z0-9]", "", str(s or "")).upper()
    if not s: raise ValueError("empty code")
    return s

def ratio_str(ratio):
    for s in ratio:
        if s not in SIZES: raise ValueError(f"unknown size {s}")
    return "".join(f"{s}{int(ratio[s])}" for s in SIZES if int(ratio.get(s, 0) or 0) > 0)

def width_str(w):
    w = float(w); return str(int(w)) if abs(w - round(w)) < 1e-9 else f"{w:g}"

def build_name(style, fabric, width_in, ratio, plies, version):
    r = ratio_str(ratio); T = sum(int(v) for v in ratio.values() if int(v) > 0)
    if T <= 0: raise ValueError("ratio is empty")
    if int(plies) <= 0 or int(version) <= 0: raise ValueError("plies and version must be positive")
    name = f"{norm_code(style)}-{norm_code(fabric)}-W{width_str(width_in)}-{r}-T{T}-P{int(plies)}-v{int(version)}"
    back = parse_name(name)   # round-trip check: the unique T-consistent parse must be this ratio
    if back["ratio"] != {k: int(v) for k, v in ratio.items() if int(v) > 0}: raise ValueError(f"ratio {r} is ambiguous in a marker name")
    return name

def ratio_parses(seg):
    """All monotonic parses of a ratio segment: list of [(size, count), ...]. Counts are positive, no leading zeros."""
    out = []
    def go(i, last, acc):
        if i == len(seg):
            if acc: out.append(list(acc))
            return
        for k in range(last + 1, len(SIZES)):
            sz = SIZES[k]
            if not seg.startswith(sz, i): continue
            j = i + len(sz); m = j
            while m < len(seg) and seg[m].isdigit():
                m += 1
                num = seg[j:m]
                if num[0] == "0": break
                acc.append((sz, int(num))); go(m, k, acc); acc.pop()
    go(0, -1, [])
    return out

def parse_name(name):
    """Returns dict(style, fabric, width_in, ratio, total, plies, version). Raises ValueError for a corrupt name."""
    m = NAME_RE.match(str(name or "").strip())
    if not m: raise ValueError(f"name does not match STYLE-FABRIC-W##-RATIO-T#-P#-v#: {name!r}")
    style, fabric, w, seg, T, P, v = m.groups(); T = int(T)
    ok = [p for p in ratio_parses(seg) if sum(c for _, c in p) == T]
    if not ok: raise ValueError(f"corrupt marker name: ratio {seg} does not sum to T{T}")
    if len(ok) > 1: raise ValueError(f"ambiguous ratio {seg} for T{T}")
    if int(P) <= 0 or int(v) <= 0: raise ValueError("plies and version must be positive")
    return dict(style=style, fabric=fabric, width_in=float(w), ratio=dict(ok[0]), total=T, plies=int(P), version=int(v))

if __name__ == "__main__":
    for n in ["EVM6210-CVC-W60-S1M2L2XL1-T6-P24-v3", "EVM6210-CVC-W72-XS1S1M3L3XL32XL23XL1-T14-P200-v1",
              "EVM6210-CVC-W60-S1M2L2XL1-T7-P24-v3", "EVM6210-CVC-W60-M12XL1-T2-P5-v1", "EVM6210-CVC-W60-M12XL1-T13-P5-v1", "bad"]:
        try: print("OK ", n, parse_name(n))
        except ValueError as e: print("ERR", n, "->", e)
    print(build_name("EVM-6210", "cvc", 72, {"XS": 1, "S": 1, "M": 3, "L": 3, "XL": 3, "2XL": 2, "3XL": 1}, 200, 1))
