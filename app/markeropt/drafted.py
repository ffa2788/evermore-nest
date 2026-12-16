"""Piece set for EVM-6210 drafted from spec (NOT the TUKAcad pattern)."""
from . import draft
def pieceset(sizes=None, include_binding=False):
    ps = {}
    for sz in sizes or draft.SIZES:
        ps[sz] = [dict(name=n, poly=p, qty=1) for n, p in draft.garment_pieces_mm(sz, include_binding=include_binding)]
    return ps
