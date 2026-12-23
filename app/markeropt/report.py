"""Bilingual (Español / English) CSV + printable PDF reports."""
import csv, os, datetime
from reportlab.lib.pagesizes import letter, landscape
from reportlab.lib import colors
from reportlab.lib.units import inch
from reportlab.platypus import SimpleDocTemplate, Paragraph, Table, TableStyle, Spacer, Image, PageBreak
from reportlab.lib.styles import getSampleStyleSheet

ST = getSampleStyleSheet()

def _tbl(rows, widths=None):
    t = Table(rows, colWidths=widths, repeatRows=1)
    t.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#1f3a5f")), ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                           ("FONTSIZE", (0, 0), (-1, -1), 7.5), ("GRID", (0, 0), (-1, -1), 0.3, colors.grey),
                           ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#eef2f7")])]))
    return t

def _img(path, maxw=9.6 * inch, maxh=3.2 * inch):
    from PIL import Image as PI
    w, h = PI.open(path).size; s = min(maxw / w, maxh / h)
    return Image(path, w * s, h * s)

def cutplan_report(out, outdir, style):
    rows = out["markers"]; t = out["totals"]; st = out["settings"]
    hdr = ["Marcador / Marker", "Proporción / Ratio", "Prendas por capa / Garments per ply", "Capas total / Total plies", "Tendidos / Lays",
           "Largo / Length (m)", "Largo / Length (yd)", "Eficiencia / Efficiency %", "Tela / Fabric (yd)", "Tela / Fabric (m²) ancho total/full width",
           "Tela / Fabric (kg)", "Prendas / Garments", "Verificado / Verified"]
    with open(os.path.join(outdir, "cut_plan.csv"), "w", newline="", encoding="utf-8-sig") as fh:
        w = csv.writer(fh); w.writerow(hdr)
        for r in rows:
            w.writerow([r["marker"], r["ratio"], r["bundles"], r["plies_total"], "+".join(map(str, r["lays"])), f"{r['length_m']:.3f}",
                        f"{r['length_yd']:.3f}", f"{r['efficiency_pct']:.2f}", f"{r['fabric_yd']:.1f}", f"{r['fabric_m2_full']:.1f}",
                        f"{r['fabric_kg_full']:.1f}", r["garments"], "SI/YES" if r["verified"] else "NO"])
        w.writerow(["TOTAL", "", "", "", "", "", "", f"{t['weighted_efficiency_pct']:.2f}", f"{t['fabric_yd']:.1f}", f"{t['fabric_m2_full']:.1f}",
                    f"{t['fabric_kg_full']:.1f}", t["garments"], ""])
        w.writerow([]); w.writerow(["Talla / Size", "Demanda / Demand", "Corte / Cut", "Diferencia / Difference"])
        for s, d in out["demand"].items(): w.writerow([s, d, out["cut"].get(s, 0), out["cut"].get(s, 0) - d])
    doc = SimpleDocTemplate(os.path.join(outdir, "cut_plan.pdf"), pagesize=landscape(letter), leftMargin=30, rightMargin=30, topMargin=30, bottomMargin=30)
    el = [Paragraph(f"Plan de corte / Cut plan — {style}", ST["Title"]),
          Paragraph(f"Generado / Generated: {datetime.datetime.now():%Y-%m-%d %H:%M} (hora local / local time). "
                    f"Ancho útil / Cuttable width {st['width_in']} in; ancho total / full width {st['full_width_in']} in; {st['gsm']} g/m²; "
                    f"mesa / table {st.get('table_m', '—')} m; marcador máx. / max marker {st['lmax_m']} m; capas máx. por tendido / max plies per spread {st['pmax']}; sobrecorte máx. / max over-cut {st['over_pct']}%; "
                    f"rotación / rotation {st.get('base_rotations', st['rotations'])}; inclinación / tilt ±{st.get('tilt_deg', 0):g}°; separación / gap {st['gap_mm']} mm.", ST["Normal"]), Spacer(1, 8)]
    el.append(_tbl([[h.replace(" / ", "\n") for h in hdr[:12]]] + [[r["marker"], r["ratio"], r["bundles"], r["plies_total"], "+".join(map(str, r["lays"])),
               f"{r['length_m']:.3f}", f"{r['length_yd']:.3f}", f"{r['efficiency_pct']:.2f}", f"{r['fabric_yd']:.1f}", f"{r['fabric_m2_full']:.1f}",
               f"{r['fabric_kg_full']:.1f}", r["garments"]] for r in rows] +
               [["TOTAL", "", "", "", "", "", "", f"{t['weighted_efficiency_pct']:.2f}", f"{t['fabric_yd']:.1f}", f"{t['fabric_m2_full']:.1f}", f"{t['fabric_kg_full']:.1f}", t["garments"]]]))
    el += [Spacer(1, 6), Paragraph(f"Kg por prenda / kg per garment: <b>{t['kg_per_garment']:.4f}</b> &nbsp; Yardas por prenda / yd per garment: <b>{t['yd_per_garment']:.4f}</b>", ST["Normal"]),
           Spacer(1, 6), _tbl([["Talla / Size", "Demanda / Demand", "Corte / Cut", "Dif. / Diff."]] +
                              [[s, d, out["cut"].get(s, 0), out["cut"].get(s, 0) - d] for s, d in out["demand"].items()])]
    for r in rows:
        el += [PageBreak(), Paragraph(f"{r['marker']}: {r['ratio']} — {r['length_m']:.3f} m ({r['length_yd']:.3f} yd) — eficiencia / efficiency {r['efficiency_pct']:.2f}% — capas / plies {r['plies_total']}", ST["Heading3"]),
               _img(r["files"]["png"], maxh=5.5 * inch), Paragraph(f"Archivo plotter / plotter file: {os.path.basename(r['files']['plt'])} (HPGL 1:1, 40 unid/mm) — DXF: {os.path.basename(r['files']['dxf'])}", ST["Normal"])]
    doc.build(el)

def upload_report(out, outdir):
    m, o = out["manual"], out["optimized"]
    with open(os.path.join(outdir, "comparison.csv"), "w", newline="", encoding="utf-8-sig") as fh:
        w = csv.writer(fh)
        w.writerow(["Concepto / Item", "Manual / Uploaded", "Optimizado / Optimized"])
        w.writerow(["Ancho / Width (in)", f"{m['width_mm']/25.4:.3f}", f"{o['width_mm']/25.4:.3f}"])
        w.writerow(["Largo / Length (in)", f"{m['length_in']:.3f}", f"{o['length_in']:.3f}"])
        w.writerow(["Largo / Length (yd)", f"{m['length_in']/36:.4f}", f"{o['length_yd']:.4f}"])
        w.writerow(["Eficiencia / Efficiency %", f"{m['efficiency']*100:.2f}", f"{o['efficiency']*100:.2f}"])
        w.writerow(["Piezas / Pieces", m["n_pieces"], o["n_pieces"]])
        w.writerow(["Tela ahorrada / Fabric saved %", "", f"{out['fabric_saved_pct']:.2f}"])
    doc = SimpleDocTemplate(os.path.join(outdir, "comparison.pdf"), pagesize=landscape(letter), leftMargin=30, rightMargin=30, topMargin=30, bottomMargin=30)
    el = [Paragraph("Comparación de marcador / Marker comparison", ST["Title"]),
          _tbl([["Concepto / Item", "Manual / Uploaded", "Optimizado / Optimized"],
                ["Largo / Length (in)", f"{m['length_in']:.3f}", f"{o['length_in']:.3f}"],
                ["Eficiencia / Efficiency %", f"{m['efficiency']*100:.2f}", f"{o['efficiency']*100:.2f}"],
                ["Tela ahorrada / Fabric saved", "", f"{out['fabric_saved_pct']:.2f}%"],
                ["Inclinación / Tilt", "0°", f"±{o.get('tilt_deg', 0):g}° (máx. / max {o.get('tilt_max_abs_deg', 0):.1f}°)"]]),
          Spacer(1, 8), _img(out["manual_png"]), Spacer(1, 4), _img(out["files"]["png"])]
    doc.build(el)
