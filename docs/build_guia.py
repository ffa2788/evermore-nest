from docx import Document
from docx.shared import Pt, RGBColor, Cm, Inches
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.oxml.ns import qn
from docx.oxml import OxmlElement

NAVY = RGBColor(0x12, 0x2B, 0x47); AMBER = RGBColor(0xE8, 0xA3, 0x17); GREY = RGBColor(0x55, 0x5F, 0x6B)
FONT = "Inter"
d = Document()
for s in d.sections:
    s.left_margin = s.right_margin = Cm(1.8); s.top_margin = Cm(1.5); s.bottom_margin = Cm(1.5)

def setfont(style, size, bold=False, color=None):
    st = d.styles[style]; st.font.name = FONT; st.font.size = Pt(size); st.font.bold = bold
    rpr = st.element.get_or_add_rPr(); rf = rpr.find(qn('w:rFonts'))
    if rf is None: rf = OxmlElement('w:rFonts'); rpr.append(rf)
    for a in ('w:ascii', 'w:hAnsi', 'w:cs', 'w:eastAsia'): rf.set(qn(a), FONT)
    for a in ('w:asciiTheme', 'w:hAnsiTheme', 'w:cstheme', 'w:eastAsiaTheme'):
        if rf.get(qn(a)) is not None: del rf.attrib[qn(a)]
    if color: st.font.color.rgb = color
setfont('Normal', 9.5)
rd=d.styles.element.find(qn('w:docDefaults')).find(qn('w:rPrDefault')).find(qn('w:rPr')).find(qn('w:rFonts'))
for a in ('w:ascii','w:hAnsi','w:cs','w:eastAsia'): rd.set(qn(a), FONT)
for a in ('w:asciiTheme','w:hAnsiTheme','w:cstheme','w:eastAsiaTheme'):
    if rd.get(qn(a)) is not None: del rd.attrib[qn(a)]
d.styles['Normal'].paragraph_format.space_after = Pt(4); d.styles['Normal'].paragraph_format.line_spacing = 1.12
setfont('Heading 1', 14, True, NAVY); setfont('Heading 2', 11.5, True, NAVY)
for h in ('Heading 1', 'Heading 2'):
    pf = d.styles[h].paragraph_format; pf.space_before = Pt(12 if h == 'Heading 1' else 8); pf.space_after = Pt(4); pf.keep_with_next = True
setfont('List Bullet', 9.5); setfont('List Number', 9.5)

def shade(cell, hexc):
    tcPr = cell._tc.get_or_add_tcPr(); sh = OxmlElement('w:shd'); sh.set(qn('w:val'), 'clear'); sh.set(qn('w:color'), 'auto'); sh.set(qn('w:fill'), hexc); tcPr.append(sh)

def borders(tbl, color="D5DAE1"):
    tblPr = tbl._tbl.tblPr; b = OxmlElement('w:tblBorders')
    for e in ('top', 'left', 'bottom', 'right', 'insideH', 'insideV'):
        el = OxmlElement(f'w:{e}'); el.set(qn('w:val'), 'single'); el.set(qn('w:sz'), '4'); el.set(qn('w:color'), color); b.append(el)
    tblPr.append(b)

def rich(p, text):
    # **bold** support
    parts = text.split('**')
    for i, t in enumerate(parts):
        if t: r = p.add_run(t); r.bold = (i % 2 == 1)
    return p

def P(text, color=None, size=None, italic=False):
    p = rich(d.add_paragraph(), text)
    for r in p.runs:
        if color: r.font.color.rgb = color
        if size: r.font.size = Pt(size)
        r.italic = italic
    return p

def B(text): return rich(d.add_paragraph(style='List Bullet'), text)
def N(text): return rich(d.add_paragraph(style='List Number'), text)
def H1(t): d.add_heading(t, level=1)
def H2(t): d.add_heading(t, level=2)

def T(rows, widths, header=True, size=9):
    t = d.add_table(rows=len(rows), cols=len(rows[0])); t.alignment = WD_TABLE_ALIGNMENT.CENTER; borders(t); t.autofit = False
    for j, w in enumerate(widths):
        t.columns[j].width = Cm(w)
    grid = t._tbl.tblGrid
    for j, gc in enumerate(grid.findall(qn('w:gridCol'))): gc.set(qn('w:w'), str(int(widths[j] * 567)))
    for i, row in enumerate(rows):
        for j, val in enumerate(row):
            c = t.cell(i, j); c.width = Cm(widths[j]); c.paragraphs[0].text = ''
            p = rich(c.paragraphs[0], str(val)); p.paragraph_format.space_after = Pt(1)
            for r in p.runs:
                r.font.size = Pt(size)
                if header and i == 0: r.bold = True; r.font.color.rgb = RGBColor(0xFF, 0xFF, 0xFF)
            if i < len(rows) - 1 and len(rows) <= 10: p.paragraph_format.keep_with_next = True
            if header and i == 0: shade(c, '122B47')
            elif i % 2 == 0: shade(c, 'F3F5F8')
    for i, row in enumerate(t.rows):
        trPr = row._tr.get_or_add_trPr(); cs = OxmlElement('w:cantSplit'); trPr.append(cs)
        if header and i == 0: th = OxmlElement('w:tblHeader'); trPr.append(th)
    d.add_paragraph().paragraph_format.space_after = Pt(2)
    return t

def IMG(path, caption, w=15.5):
    d.add_picture(path, width=Cm(w)); d.paragraphs[-1].alignment = WD_ALIGN_PARAGRAPH.CENTER
    P(caption, GREY, 8.5, True).alignment = WD_ALIGN_PARAGRAPH.CENTER

def NOTE(text, fill='FFF4DC'):
    t = d.add_table(rows=1, cols=1); t.autofit = False; t.columns[0].width = Cm(17); c = t.cell(0, 0); shade(c, fill); c.width = Cm(17)
    t._tbl.tblGrid.findall(qn('w:gridCol'))[0].set(qn('w:w'), str(17 * 567))
    c.paragraphs[0].text = ''; rich(c.paragraphs[0], text); c.paragraphs[0].paragraph_format.keep_together = True
    for r in c.paragraphs[0].runs: r.font.size = Pt(9.5)
    d.add_paragraph().paragraph_format.space_after = Pt(0)

# ---------------- portada / encabezado
p = d.add_paragraph(); r = p.add_run("NEST — Guía para el Champion"); r.bold = True; r.font.size = Pt(22); r.font.color.rgb = NAVY
p = d.add_paragraph(); r = p.add_run("Evermore Manufacturing Services · Choloma, Honduras · Sala de corte"); r.font.size = Pt(10.5); r.font.color.rgb = GREY
T([["Para", "Marco Perez (mperez@evermore.hn) — Champion de NEST (logística, corte y operaciones)"],
   ["Nombrado por", "Frank Abbott (FFA), dueño"],
   ["Dirección", "https://evermore.hn/NEST (también /nest)"],
   ["Fecha", "14 de diciembre de 2026"]], [3.5, 13.5], header=False)
P("Objetivo de esta guía: que usted pueda operar y administrar NEST en el día a día sin depender de quien lo construyó. "
  "Léala una vez completa y luego úsela como referencia rápida (las tablas de las secciones 6 y 7 son las más útiles).", GREY)

# ---------------- 1
H1("1. Qué es NEST y por qué importa")
P("NEST es la aplicación web de Evermore para hacer marcadores (anidado o “nesting”). **NESTOR** es el nombre del \"bot\" que hace el trabajo dentro de NEST. "
  "Usted le da las piezas, el ancho de la tela y las cantidades, y NESTOR acomoda las piezas en el marcador más corto posible, sin traslapes y respetando el hilo. "
  "Cada pulgada menos de marcador es tela que no se compra: en un tendido de 200 capas, 1.29 pulgadas menos son unas 7 yardas de tela ahorradas por tendido. "
  "La pantalla está en español (con botón ES/EN arriba a la derecha).")
H2("Resultados comprobados — estilo EVM-6210")
P("Camiseta CVC 60/40, 145 g/m², tallas XS–6XL, piezas: delantero, espalda y 2 mangas (sin ribete). Misma proporción de 14 prendas: XS1 S1 M3 L3 XL3 2XL2 3XL1.", size=9)
T([["Ancho", "TUKAmark", "NEST", "Diferencia"],
   ['72"', "367.877 in · 89.03%", "**366.589 in (9.31 m) · 89.35%**", "1.29 in más corto"],
   ['70"', "377.592 in", "**376.616 in**", "0.98 in más corto"],
   ['70" con inclinación ±2° (opcional)', "—", "376.150 in", "5 piezas fuera de hilo; solo si QC lo permite"]], [4.6, 3.8, 4.6, 4.0])
P("**Plan de demanda (10 dic):** 7,000 prendas a 72\" → 6 marcadores, 87.57% de eficiencia ponderada, 0.7309 yd/prenda (TUKA con un solo marcador: 0.730), 0% de sobrecorte. "
  "El punto débil son los marcadores pequeños de remanente (solo S/M/L, ~83%). NEST guarda cada acomodo probado en su librería interna y lo reutiliza, así que los resultados mejoran con el uso.", size=9.5)

# ---------------- 2
H1("2. Cómo funciona por dentro (versión sencilla)")
T([["Parte", "Qué hace", "Dónde vive"],
   ["Sitio web (lo que usted ve)", "Pantallas, botones y descargas", "Vercel (evermore.hn/NEST)"],
   ["Servidor de cálculo", "Anida, planifica, guarda trabajos, la Biblioteca y el registro", "Servidor propio de Evermore en DigitalOcean (Nueva York, 4 vCPU / 8 GB, US$48/mes)"],
   ["Motor de anidado", "Prueba miles de acomodos y va acortando el marcador sin permitir traslapes", "En el servidor"],
   ["Planificador de corte", "Decide proporciones (ratios) y capas por marcador con programación entera", "En el servidor"],
   ["Datos", "Base de datos + carpeta de archivos aprobados; las actualizaciones del sitio no los tocan", "En el servidor"]], [4.0, 7.0, 6.0])
H2("Reglas que NESTOR siempre respeta")
B("**Hilo:** piezas a 0° o 180° solamente. La inclinación de ±1° o ±2° existe pero viene **apagada**; úsela solo si QC lo aprueba para tejido de punto.")
B("**Ancho útil** de la tela, **separación** entre piezas (mm) y **cantidad exacta** de piezas por talla.")
B("**Verificación automática:** cada resultado se revisa — todas las piezas presentes, todas dentro del ancho, cero traslapes. Solo así aparece la etiqueta \"verificado sin traslapes\".")
H2("Lo que entrega")
B("**.plt (HPGL) a escala 1:1** (1016 unidades por pulgada; el largo va en el eje X). Incluye un **cuadro de calibración de 100 × 100 mm** y una entrada de 150 mm. Es el archivo para el plotter.")
B("**.dxf** (en milímetros) para otros programas, y un **reporte PDF** en los resultados. El software del plotter de la planta abre .plt y .dxf.")
B("**Prueba real (11 dic):** QC (Ana Gallegos) imprimió el .plt de EVM-6210 a 72\". Cargó e imprimió bien; medidas nominales aceptables, pero +1/8\" en el contorno de delantero y espalda. "
  "Los contornos de NEST coinciden con el archivo TUKA dentro de 0.006\"/0.009\" (perímetro < 1/32\"), así que la causa probable es la calibración de avance del plotter o encogimiento del molde, no NEST.")

# ---------------- 3
H1("3. Uso diario, paso a paso")
P("NEST tiene 5 pestañas: **1 Subir marcador · 2 Demanda de producción · 3 Historial · 4 Aprobados · 5 Actividad.** "
  "La barra verde \"NESTOR conectado — motor de anidado en línea\" indica que el servidor está funcionando.")
IMG('/workspace/marker-opt/docs/img/home.png', "Figura 1. Pestaña \"Subir marcador\" con el ejemplo real EVM-6210 (TUKAmark vs NESTOR).", 12.0)
H2("3.1 Subir marcador (mejorar un marcador existente)")
N("Abra **Subir marcador** y pulse **Elegir archivo** (.plt, .hpgl, .hpg, .spl o .dxf; por ejemplo exportado de TUKAmark).")
N("Revise **Ancho útil** (si lo deja vacío se lee del archivo), Peso (g/m²), Rotación (0°/180°), Inclinación (Apagada), Separación (mm) y **Tiempo de cálculo** (120 s por defecto; más tiempo = mejor oportunidad de acortar).")
N("Pulse **Optimizar**. NEST mide el marcador original y lo vuelve a anidar con las mismas piezas y el mismo ancho.")
N("Compare largo, eficiencia y yd/prenda. NEST **solo recomienda el nuevo si es más corto**; si no, le dice que se mantiene el original (pruebe con más tiempo).")
H2("3.2 Demanda de producción (plan de corte completo)")
N("Escriba la **cantidad por talla** (XS a 6XL). El total se suma solo.")
N("Revise los límites de planta (valores por defecto en la tabla) y pulse **Calcular plan de corte**.")
N("NEST devuelve los marcadores con su proporción, capas, largo, eficiencia, tela total y sobrecorte, con descargas por marcador.")
T([["Campo", "Defecto", "Para qué sirve"],
   ["Ancho útil / total (pulg)", "72 / 74", "Ancho real de corte de la tela"],
   ["Largo máx. de marcador (m)", "11", "Tendidos cortos (≤11 m) se corren por la mesa de 24 m: se corta uno mientras se tiende el siguiente"],
   ["Largo de mesa (m)", "24", "Referencia de la mesa de corte"],
   ["Capas máximas", "225", "Máximo por tendido. Un mismo marcador puede repetirse en varios tendidos (ej. 269 capas → 135+134)"],
   ["Sobrecorte máx. por talla (%)", "2", "Absorbe remanentes en vez de hacer marcadores diminutos"],
   ["Tiempo total de cálculo (s)", "600", "Tiempo de todo el plan; más tiempo a marcadores con más capas"],
   ["Mínimo de capas por marcador", "5 (fijo)", "Regla interna: evita marcadores de 1–4 capas (no se edita en pantalla)"],
   ["Piezas", "EVM-6210 reales (TUKA)", "Juego de piezas a usar"]], [5.0, 3.2, 8.8])
H2("3.3 Descargar e imprimir — revise el cuadro de calibración")
N("Use **Descargar / Imprimir (.plt)** (o DXF / Reporte PDF). Abra NEST en **Chrome o Safari**, no dentro de WhatsApp u otro navegador interno.")
N("Abra el .plt en el software del plotter e imprima.")
N("**Mida el cuadro de 100 × 100 mm con regla metálica.** Si no mide 100 mm en ambos sentidos (±0.5 mm), no corte: calibre el plotter primero. Hágalo siempre con un plotter nuevo o después de mantenimiento.")
H2("3.4 Aprobar y guardar en la Biblioteca")
N("En un resultado **verificado** (Subir o Demanda) pulse **✔ Aprobar y guardar en Biblioteca**.")
N("Llene Estilo (ej. EVM6210), Tela/programa (ej. CVC), revise Proporción y T (se llenan solos), P (capas), Notas y QC.")
N("Verifique la vista previa del nombre (verde = válido). Pulse **Aprobar y guardar**; el sistema asigna la versión (v1, v2…).")
H2("3.5 Marcar como cortado y vincular la orden de corte")
N("En **Aprobados**, pulse **Historial** en la fila del marcador.")
N("Pulse **✂ Marcar como cortado / Vincular orden de corte** y escriba el número de orden o ticket de corte.")
N("Esa versión queda **bloqueada para siempre** (🔒 cortado). Para otra orden con el mismo marcador use **Vincular otra orden de corte**. Para cambiar capas use **＋ Nueva versión** (crea v+1).")

# ---------------- 4
H1("4. La Biblioteca de Aprobados y la nomenclatura")
P("La Biblioteca es la **fuente oficial** de marcadores para cortar. Formato obligatorio (especificación de FFA):")
NOTE("**{ESTILO}-{TELA}-W{ancho en pulg}-{proporción}-T{prendas por capa}-P{capas}-v{versión}**", 'E8EEF6')
H2("Ejemplo: cómo leer un nombre")
P("**EVM6210-CVC-W72-XS1S1M3L3XL32XL23XL1-T14-P200-v1**", NAVY, 11)
T([["Parte", "Valor", "Significa"],
   ["Estilo", "EVM6210", "Estilo EVM-6210"],
   ["Tela", "CVC", "Programa / tela CVC 60/40"],
   ["W", "W72", "Ancho útil 72 pulgadas"],
   ["Proporción", "XS1 S1 M3 L3 XL3 2XL2 3XL1", "Prendas por talla en una capa (orden XS…6XL)"],
   ["T", "T14", "Total por capa = suma de la proporción"],
   ["P", "P200", "200 capas por tendido"],
   ["v", "v1", "Primera versión"]], [3.0, 5.5, 8.5])
NOTE("**Prueba de la T (dígito de control):** sume los números de la proporción: 1+1+3+3+3+2+1 = **14** = T14 ✔. "
     "Si la suma no da T, el nombre está **corrupto** — no lo use y avise. Ojo: \"XL32XL2\" se lee XL3 + 2XL2. La pantalla marca en rojo los nombres que no cuadran.")
H2("Reglas de la Biblioteca")
B("**Fuera del nombre** (van como columnas o vínculos): eficiencia, fecha, operador, máquina y número de orden — un mismo marcador sirve para muchas órdenes.")
B("**Nunca se sobrescribe:** cualquier cambio o re-anidado crea v+1. Una versión cortada queda bloqueada con sus archivos.")
B("**Estados:** aprobado / archivado. Archive lo que ya no se debe usar (se puede **Restaurar**). Las notas y QC se pueden editar mientras no esté cortado; cada cambio queda registrado (antes → después).")
B("**Eficiencia en la Biblioteca:** se muestra en dos bases — la principal (área extraída de las piezas) y debajo la **base TUKA**, que es la comparable con TUKAmark (89.35% para el marcador de 72\").")
B("**Ya cargados:** EVM6210-CVC-W72-XS1S1M3L3XL32XL23XL1-T14-P200-v1 y EVM6210-CVC-W70-XS1S1M3L3XL32XL23XL1-T14-P200-v1.")
IMG('/workspace/marker-opt/docs/img/aprobados.png', "Figura 2. Biblioteca de Aprobados con los dos marcadores EVM-6210 cargados.", 12.0)

# ---------------- 5
H1("5. Usuarios, acceso y registro de actividad")
T([["Tema", "Situación al 14 de diciembre de 2026"],
   ["Quién puede entrar", "Solo correos @evermore.hn"],
   ["Cómo se entra", "Correo + contraseña (se está habilitando; su cuenta mperez@evermore.hn se está creando) o código / enlace por correo (requiere conectar una cuenta de correo al servidor)"],
   ["Inicio de sesión obligatorio", "**Todavía APAGADO**: cualquiera con el enlace puede usarlo y sus acciones salen como \"anónimo\". Se encenderá cuando FFA tenga su propia cuenta."],
   ["Roles", "Aún no hay administrador vs operador: todo usuario ve todas las pestañas"],
   ["Contraseña olvidada", "Solo FFA la restablece a través del SUPER BOT. No hay autoservicio. Nunca comparta ni anote contraseñas."]], [4.2, 12.8])
H2("Registro de Actividad (pestaña 5)")
P("Guarda: inicios y cierres de sesión, intentos fallidos, **cada descarga/impresión** (.plt/.dxf con nombre de archivo), marcadores subidos, planes de demanda, aprobaciones, "
  "modificaciones (antes/después), archivados, marcados como cortados y órdenes vinculadas. Cada línea tiene usuario, hora de Honduras, objetivo, detalles e IP. "
  "Filtre por usuario, acción o texto (ej. EVM6210) y use **Exportar CSV** para Excel.")
IMG('/workspace/marker-opt/docs/img/actividad.png', "Figura 3. Registro de Actividad con filtros y exportación CSV.", 11.5)
H2("Qué revisar cada semana (15 minutos)")
B("**Impresiones (.plt):** ¿cada marcador impreso es de la Biblioteca y es la versión vigente? ¿Coincide con las órdenes de la semana?")
B("**Acceso fallido** repetido o correos ajenos a @evermore.hn intentando entrar.")
B("**Modificaciones y archivados:** ¿quién cambió qué, y tenía razón?")
B("**Acciones \"anónimo\":** mientras el inicio de sesión esté apagado, confirme que son de personal conocido.")
B("Exporte el CSV de la semana y guárdelo en la carpeta de corte.")

# ---------------- 6
H1("6. Responsabilidades del Champion")
T([["☐", "Tarea", "Frecuencia"],
   ["☐", "Revisar el Registro de Actividad y exportar CSV (sección 5)", "Semanal"],
   ["☐", "Limpieza de la Biblioteca: archivar versiones obsoletas, revisar que todo nombre esté en verde (T cuadra), notas y QC completos", "Semanal"],
   ["☐", "Confirmar que cada corte quedó **marcado como cortado** con su orden vinculada", "Cada corte"],
   ["☐", "Medir el cuadro de calibración 100 × 100 mm en cada plotter", "Plotter nuevo, tras mantenimiento y al menos mensual"],
   ["☐", "Comparar NEST vs TUKAmark en estilos nuevos antes de aprobar (Subir marcador)", "Cada estilo nuevo"],
   ["☐", "Recoger comentarios de tendedores, cortadores, QC y patronaje (problemas, ideas)", "Semanal; resumen mensual a FFA"],
   ["☐", "Pedir altas y bajas de usuarios a FFA (nombre, correo @evermore.hn, puesto)", "Cuando haya cambios de personal"],
   ["☐", "Seguir la causa del +1/8\" con QC (avance del plotter vs encogimiento del molde)", "Hasta cerrarlo"],
   ["☐", "Reportar fallas a FFA con captura de pantalla, hora y lo que hizo", "Cuando ocurra"]], [0.8, 11.7, 4.5])

# ---------------- 7
H1("7. Solución de problemas")
T([["Síntoma", "Causa probable", "Qué hacer"],
   ["La descarga no funciona o no baja el archivo", "Navegador interno (WhatsApp, Facebook, correo) o bloqueo de descargas", "Abra evermore.hn/NEST en **Chrome o Safari** y vuelva a descargar"],
   ["El plot sale más grande o pequeño (ej. +1/8\")", "Calibración de avance del plotter o encogimiento del molde", "Mida el cuadro de 100 mm; si no mide 100, calibre el plotter. Si mide bien, revise el molde con patronaje/QC"],
   ["Plan de demanda peor de lo esperado", "Poco tiempo de cálculo, límites muy estrechos o remanentes pequeños", "Suba el Tiempo total (ej. 900–1200 s), revise ancho, capas máx. y sobrecorte (2–3%); compare con TUKA antes de aprobar"],
   ["Subir marcador dice que mantiene el original", "No encontró algo más corto en ese tiempo", "Normal. Reintente con más Tiempo de cálculo; si sigue igual, use el original"],
   ["Archivo no se lee al subir", "Formato o unidades no reconocidas", "Exporte de nuevo como .plt/.hpgl o .dxf; revise el Ancho útil a mano"],
   ["Nombre en rojo en la Biblioteca", "La proporción no suma T (nombre corrupto)", "No lo use; archívelo y reporte a FFA"],
   ["No aparece \"NESTOR conectado\" / el servidor no responde", "Servidor caído, en mantenimiento o sin internet", "Recargue en 2–3 min; pruebe otra red. Si sigue, avise a FFA (él escala al SUPER BOT). Mientras tanto use la Biblioteca o TUKAmark"],
   ["No puedo entrar / olvidé la contraseña", "Cuenta no creada o contraseña perdida", "Pida a FFA; él la restablece con el SUPER BOT"]], [4.6, 5.4, 7.0], size=8.5)
NOTE("**Escalamiento:** Marco → FFA → SUPER BOT (el asistente que construyó y mantiene NEST). Envíe: qué pestaña, qué hizo, hora (Honduras), captura de pantalla y nombre del archivo o marcador. "
     "Los datos están seguros en el servidor (base de datos + carpeta de archivos aprobados) y no se borran al actualizar el sitio.")

# ---------------- 8
H1("8. Mejoras sugeridas")
P("Prioridad según impacto en tela, control y continuidad de la operación.", GREY).paragraph_format.keep_with_next = True
T([["Prioridad", "Mejora", "Beneficio"],
   ["**Alta**", "Conectar una cuenta de correo y encender el inicio de sesión obligatorio", "Termina con el uso \"anónimo\"; cada acción queda a nombre de una persona"],
   ["**Alta**", "Roles administrador vs operador", "Solo el Champion aprueba, archiva y marca cortado; operadores solo descargan"],
   ["**Alta**", "Respaldo automático nocturno de la base de datos y la Biblioteca (fuera del servidor)", "Nada se pierde si el servidor falla"],
   ["**Alta**", "Monitoreo de disponibilidad y alertas (correo/WhatsApp)", "Se sabe de una caída antes de que la sala de corte la sufra"],
   ["**Alta**", "Mejores marcadores de remanente y más acomodos en la librería", "Sube el ~83% de los marcadores pequeños S/M/L y la eficiencia total"],
   ["**Alta**", "Importar estilos nuevos desde TUKAcad / AAMA-DXF (hoy las piezas reales son EVM-6210)", "Usar NEST en todos los estilos sin trabajo del desarrollador"],
   ["Media", "Encogimiento por estilo/tela (% largo y ancho)", "Compensa encogimiento; ayuda a cerrar el +1/8\""],
   ["Media", "Piquetes, perforaciones y etiquetas (talla/pieza) en el plot", "Menos errores de corte y armado"],
   ["Media", "Merma de cabos y empalmes en el cálculo de tela", "Consumo de tela más real para compras"],
   ["Media", "Vincular órdenes de corte con el ERP", "Trazabilidad sin doble digitación"],
   ["Media", "Tiempo y costo de tendido/corte en el plan", "Elegir el plan más barato, no solo el más corto"],
   ["Media", "Restablecer contraseña por autoservicio (cuando haya correo)", "Menos dependencia de FFA para tareas simples"],
   ["Media", "Bloquear impresión de marcadores archivados o con nombre corrupto", "Evita cortar con la versión equivocada"],
   ["Media", "Reporte semanal automático (impresiones, ahorros vs TUKA, accesos fallidos)", "La revisión semanal del Champion en 2 minutos"],
   ["Baja", "Vista móvil para el piso de corte (buscar marcador, ver capas, marcar cortado)", "Uso directo en la mesa"],
   ["Baja", "Ampliar el cambio ES/EN a reportes PDF y archivos", "Documentos útiles para clientes y auditorías"],
   ["Baja", "Reporte de ahorro acumulado (yardas y US$)", "Muestra el valor de NEST a la gerencia"],
   ["Baja", "Gestión de usuarios dentro de NEST (altas/bajas por el Champion)", "Altas y bajas sin pasar por soporte"]], [2.2, 7.6, 7.2], size=8.5)

# footer page numbers
for s in d.sections:
    fp = s.footer.paragraphs[0]; fp.alignment = WD_ALIGN_PARAGRAPH.CENTER
    r = fp.add_run("NEST — Guía para el Champion · Evermore Manufacturing Services · pág. "); r.font.size = Pt(8); r.font.color.rgb = GREY; r.font.name = FONT
    r2 = fp.add_run(); r2.font.size = Pt(8); r2.font.name = FONT
    for tag, txt in (('begin', None), (None, 'PAGE'), ('end', None)):
        if tag: e = OxmlElement('w:fldChar'); e.set(qn('w:fldCharType'), tag)
        else: e = OxmlElement('w:instrText'); e.set(qn('xml:space'), 'preserve'); e.text = txt
        r2._r.append(e)

d.save('/workspace/marker-opt/docs/NEST_Guia_Champion_Marco.docx')
print("ok")
