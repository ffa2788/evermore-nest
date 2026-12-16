"""Draft EVM-6210 tee pattern pieces from the graded spec.
DRAFTED FROM SPEC — NOT THE TUKAcad PATTERN.
All internal units: inches. Output pieces in mm (1 in = 25.4 mm).
Coordinate convention per piece: x across, y = grain (up). Grain line is vertical (y).
"""
import math, json, csv, os, sys
import numpy as np
from shapely.geometry import Polygon, LineString
from shapely import affinity
from shapely.ops import unary_union

IN = 25.4
SIZES = ["XS","S","M","L","XL","2XL","3XL","4XL","5XL","6XL"]
def f(s):
    s=s.strip(); tot=0
    for p in s.split():
        if "/" in p: a,b=p.split("/"); tot+=float(a)/float(b)
        else: tot+=float(p)
    return tot
RAW = {  # page 2 graded spec, inches
 "H2":"27|28|29|30|31|32|33|34|35|36",
 "C1":"17 1/2|19|20 1/2|22|24|26|28|30|32|34",
 "S1":"17 1/2|19|20 1/2|22|24|26|28|30|32|34",
 "S12":"1 5/8|1 5/8|1 5/8|1 5/8|1 5/8|1 5/8|1 5/8|1 5/8|1 5/8|1 5/8",
 "A2":"16 1/4|17 1/4|18 1/4|19 1/4|20 3/4|22 1/4|23 3/4|25 1/4|26 3/4|28 1/4",
 "A3":"15 1/4|16 1/4|17 1/4|18 1/4|19 3/4|21 1/4|22 3/4|24 1/4|25 3/4|27 1/4",
 "A5":"15 1/4|16 1/4|17 1/4|18 1/4|19 3/4|21 1/4|22 3/4|24 1/4|25 3/4|27 1/4",
 "A7":"8 3/4|9 1/4|9 3/4|10 1/4|10 3/4|11 1/4|11 3/4|12 1/4|12 3/4|13 1/4",
 "N2":"5 3/4|6|6 1/4|6 1/2|6 3/4|7|7 1/4|7 1/2|7 3/4|8",
 "N4":"4 1/8|4 1/4|4 3/8|4 1/2|4 5/8|4 3/4|4 7/8|5|5 1/8|5 1/4",
 "N6":"3/4|3/4|3/4|3/4|3/4|3/4|3/4|3/4|3/4|3/4",
 "S3":"7 1/8|7 5/8|8 1/8|8 5/8|9 1/8|9 5/8|10 1/8|10 5/8|11 1/8|11 5/8",
 "U1":"3 1/2|3 7/8|4 1/4|4 5/8|5|5 3/8|5 3/4|6 1/8|6 1/2|6 7/8",
 "S6":"6|6 1/4|6 1/2|6 3/4|7|7 1/4|7 1/2|7 3/4|8|8 1/4",
}
SPEC = {sz:{k:f(v.split("|")[i]) for k,v in RAW.items()} for i,sz in enumerate(SIZES)}

SA = 3/8          # shoulders, sides, armholes, sleeve seams/cap, neckline
HEM = 1.0         # coverstitch hem: 7/8" fold + 1/8" margin, no turn-under (coverstitch covers raw edge)
N = 60            # points per curve

def hermite(p0,p1,t0,t1,n=N):
    p0,p1,t0,t1=map(np.array,(p0,p1,t0,t1)); s=np.linspace(0,1,n)[:,None]
    h00=2*s**3-3*s**2+1; h10=s**3-2*s**2+s; h01=-2*s**3+3*s**2; h11=s**3-s**2
    return h00*p0+h10*t0+h01*p1+h11*t1
def bez(P,n=N):
    P=np.array(P); s=np.linspace(0,1,n)[:,None]
    return (1-s)**3*P[0]+3*(1-s)**2*s*P[1]+3*(1-s)*s**2*P[2]+s**3*P[3]
def plen(a): return float(np.sum(np.hypot(*np.diff(a,axis=0).T)))

def body_half(m, back=False):
    """Finished (seam-line) half body, CF/CB at x=0, hem at y=0, HPS at y=L. Returns dict of curves."""
    L=m["H2"]; hc=m["C1"]/2; hs=m["S1"]/2; nw=m["N2"]/2; sx=m["A2"]/2
    cross=(m["A5"] if back else m["A3"])/2; drop=m["N6"] if back else m["N4"]
    sp=(sx, L-m["S12"])
    dx=hc-sx; dy=math.sqrt(m["A7"]**2-dx**2); ua=(hc, sp[1]-dy)   # armhole straight = SP->underarm
    cr=(cross, L-5.0)
    # shoulder direction & perpendicular (armhole leaves shoulder at ~90 deg)
    sh=np.array(sp)-np.array((nw,L)); sh/=np.linalg.norm(sh); perp=np.array([sh[1],-sh[0]])  # pointing down/in
    if perp[1]>0: perp=-perp
    k1=np.hypot(sp[0]-cr[0],sp[1]-cr[1])
    a1=hermite(sp,cr,perp*k1*1.1,(0,-k1*1.1))
    k2=np.hypot(ua[0]-cr[0],ua[1]-cr[1])
    a2=hermite(cr,ua,(0,-k2*1.0),(k2*1.0,0))
    arm=np.vstack([a1,a2[1:]])
    t=np.linspace(0,math.pi/2,N); neck=np.c_[nw*np.sin(t), L-drop*np.cos(t)]  # CF -> HPS
    side=np.array([ua,(hs,0.0)])
    return dict(L=L,neck=neck,hps=(nw,L),sp=sp,arm=arm,ua=ua,side=side,hem=np.array([(hs,0),(0,0)]),cr=cr)

def body_finished_poly(c):
    half=np.vstack([c["neck"], [c["sp"]], c["arm"][1:], [(c["side"][1])], [(0,0)]])
    full=np.vstack([half, (half[::-1]*[-1,1])[1:]])
    return Polygon(full).buffer(0)

def sleeve(m, arm_len):
    """Finished sleeve, centre line x=0, hem y=0, cap top y=S3. Cap half length == armhole seam length (0 ease, knit)."""
    S3=m["S3"]; U1=m["U1"]; ho=m["S6"]  # half opening flat -> full sleeve hem width = 2*S6
    def build(B):
        yu=math.sqrt(max(U1**2-(B-ho)**2,1e-9))
        h=S3-yu
        cap=bez([(B,yu),(B-0.15*B,yu+0.40*h),(0.55*B,S3),(0,S3)])  # S-curve cap; bicep not in spec -> derived
        return yu,cap
    lo,hi=ho+0.01, ho+U1-0.01
    for _ in range(80):
        B=(lo+hi)/2; yu,cap=build(B)
        if plen(cap)<arm_len: lo=B
        else: hi=B
    yu,cap=build(B)
    return dict(B=B,yu=yu,cap=cap,ho=ho,S3=S3)

def sleeve_finished_poly(s):
    half=np.vstack([[(0,0),(s["ho"],0)], s["cap"]])
    full=np.vstack([half, (half[::-1]*[-1,1])[1:]])
    return Polygon(full).buffer(0)

def add_sa(fin, hem_mirror_line_y=0.0):
    """Seam allowance: extend below hem by mirroring (HEM-SA) then mitred buffer SA.
    Hem edge ends at y = -HEM; mirrored hem extension keeps fold correct for tapered seams."""
    ext=HEM-SA
    below=affinity.scale(fin,1,-1,origin=(0,0)).intersection(Polygon([(-1e3,0),(1e3,0),(1e3,-ext),(-1e3,-ext)]))
    p=unary_union([fin,below]).buffer(0)
    cut=p.buffer(SA,join_style="mitre",mitre_limit=2.0,quad_segs=8)
    cut=cut.simplify(0.005)   # 0.13 mm
    return cut

def draft(sz):
    m=SPEC[sz]
    fr=body_half(m,False); bk=body_half(m,True)
    armF=plen(fr["arm"]); armB=plen(bk["arm"])
    sl=sleeve(m,(armF+armB)/2)
    pf=body_finished_poly(fr); pb=body_finished_poly(bk); ps=sleeve_finished_poly(sl)
    cuts={"FRONT":add_sa(pf),"BACK":add_sa(pb),"SLEEVE":add_sa(ps)}
    # check table (finished values from drafted seam lines)
    def width_at(poly,y):  # outer extent (armhole-to-armhole / seam-to-seam)
        l=LineString([(-1e3,y),(1e3,y)]).intersection(poly); b=l.bounds; return b[2]-b[0]
    chk=[]
    def row(code,desc,spec,got): chk.append(dict(size=sz,code=code,desc=desc,spec_in=round(spec,4),drafted_in=round(got,4),diff_in=round(got-spec,4)))
    L=fr["L"]
    row("H2","HPS length",m["H2"],fr["hps"][1]-0)
    row("C1","Chest 1in below armhole (flat, = front panel width)",m["C1"],width_at(pf,fr["ua"][1]-1))
    row("S1","Sweep straight across (flat)",m["S1"],width_at(pf,0.001))
    row("S12","Shoulder slope",m["S12"],L-fr["sp"][1])
    row("A2","Across shoulder",m["A2"],2*fr["sp"][0])
    row("A3","Front cross 5in from HPS",m["A3"],width_at(pf,L-5))
    row("A5","Back cross 5in from HPS",m["A5"],width_at(pb,L-5))
    row("A7","Armhole straight",m["A7"],math.dist(fr["sp"],fr["ua"]))
    row("N2","Neck width",m["N2"],2*fr["hps"][0])
    row("N4","Front neck drop",m["N4"],L-fr["neck"][0][1])
    row("N6","Back neck drop",m["N6"],L-bk["neck"][0][1])
    row("S3","Sleeve length from shoulder seam",m["S3"],sl["S3"])
    row("U1","Underarm seam",m["U1"],math.dist((sl["B"],sl["yu"]),(sl["ho"],0)))
    row("S6","Sleeve opening (half)",m["S6"],width_at(ps,0.001)/2)
    row("CAP","Sleeve cap half vs armhole seam (ease)",(armF+armB)/2,plen(sl["cap"]))
    # cut-minus-SA checks
    def bbox(p): x0,y0,x1,y1=p.bounds; return x1-x0,y1-y0
    for name,fin,cut in (("FRONT",pf,cuts["FRONT"]),("BACK",pb,cuts["BACK"]),("SLEEVE",ps,cuts["SLEEVE"])):
        wf,hf=bbox(fin); wc,hc=bbox(cut)
        top_sa = cut.bounds[3]-fin.bounds[3]
        row(f"{name}_CUTLEN","cut length - SA(top) - hem = finished length",hf,hc-top_sa-HEM)
        # every cut-line point must be >= SA from the seam line; hem edge exactly HEM below hem line
        pts=[cut.exterior.interpolate(d) for d in np.linspace(0,cut.exterior.length,4000)]
        dmin=min(fin.exterior.distance(p) for p in pts)
        row(f"{name}_SAMIN","min distance cut line -> seam line (= SA 3/8)",SA,dmin)
        row(f"{name}_HEM","hem allowance (cut hem edge below finished hem)",HEM,fin.bounds[1]-cut.bounds[1])
    info=dict(size=sz,armhole_front_in=armF,armhole_back_in=armB,bicep_half_in=sl["B"],cap_height_in=sl["S3"]-sl["yu"],
              area_in2={k:v.area for k,v in cuts.items()})
    return cuts,dict(front=pf,back=pb,sleeve=ps),chk,info,(fr,bk,sl)

def to_mm(p): return affinity.scale(p,IN,IN,origin=(0,0))

# Piece list per garment for the self marker (binding excluded per TUKAmark apples-to-apples).
# Sleeve L/R: drafted front/back armholes are identical, so the sleeve is symmetric and L == mirrored R.
PIECES_PER_GARMENT=[("FRONT",1,False),("BACK",1,False),("SLEEVE_L",1,False),("SLEEVE_R",1,True)]

def garment_pieces_mm(sz, include_binding=False, binding_w_in=1.0, binding_l_in=30.0):
    cuts,_,_,_,_=draft(sz)
    out=[]
    for name,q,mir in PIECES_PER_GARMENT:
        base=cuts[name.split("_")[0]]
        p=affinity.scale(base,-1,1,origin=(0,0)) if mir else base
        out.append((name,to_mm(p)))
    if include_binding:  # cross-cut strip: long side ACROSS grain
        out.append(("BINDING",Polygon([(0,0),(binding_l_in*IN,0),(binding_l_in*IN,binding_w_in*IN),(0,binding_w_in*IN)])))
    return out

if __name__=="__main__":
    import ezdxf
    outdir=sys.argv[1] if len(sys.argv)>1 else "patterns"
    os.makedirs(outdir,exist_ok=True)
    allchk=[]; infos=[]
    for sz in SIZES:
        cuts,fins,chk,info,_=draft(sz); allchk+=chk; infos.append(info)
        doc=ezdxf.new("R2010"); doc.header["$INSUNITS"]=4; msp=doc.modelspace()
        for ln,col in (("CUT",7),("SEW",3),("GRAIN",1),("TEXT",2)): doc.layers.add(ln,color=col)
        xoff=0
        for name in ("FRONT","BACK","SLEEVE"):
            c=to_mm(cuts[name]); s=to_mm(fins[name.lower()])
            c=affinity.translate(c,xoff-c.bounds[0]+0,0); s=affinity.translate(s,xoff-to_mm(cuts[name]).bounds[0],0)
            msp.add_lwpolyline(list(c.exterior.coords),close=True,dxfattribs={"layer":"CUT"})
            msp.add_lwpolyline(list(s.exterior.coords),close=True,dxfattribs={"layer":"SEW"})
            cx=(c.bounds[0]+c.bounds[2])/2; y0,y1=c.bounds[1],c.bounds[3]; gl=(y1-y0)*0.6
            msp.add_line((cx,(y0+y1)/2-gl/2),(cx,(y0+y1)/2+gl/2),dxfattribs={"layer":"GRAIN"})
            q={"FRONT":"CUT 1","BACK":"CUT 1","SLEEVE":"CUT 2 (L+R)"}[name]
            t=msp.add_text(f"EVM-6210 {sz} {name} {q} - DRAFTED FROM SPEC, NOT TUKACAD",dxfattribs={"layer":"TEXT","height":8,"rotation":90})
            t.set_placement((cx-12,(y0+y1)/2-gl/2))
            xoff=c.bounds[2]+50
        doc.saveas(f"{outdir}/EVM-6210_{sz}_drafted.dxf")
    with open(f"{outdir}/spec_check.csv","w",newline="") as fh:
        w=csv.DictWriter(fh,fieldnames=list(allchk[0].keys())); w.writeheader(); w.writerows(allchk)
    json.dump(infos,open(f"{outdir}/draft_info.json","w"),indent=1)
    bad=[r for r in allchk if abs(r["diff_in"])>1/32]
    print("checks:",len(allchk),"outside 1/32in:",len(bad))
    for r in bad: print(r)
    for i in infos: print(i["size"],{k:round(v,1) for k,v in i["area_in2"].items()},"cap h %.2f bicep %.2f arm %.2f"%(i["cap_height_in"],2*i["bicep_half_in"],i["armhole_front_in"]))
