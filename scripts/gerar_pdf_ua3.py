"""
Gerador do PDF do Plano de Teste Estrutural (UA3 - Teste de Software).
Estilo acadêmico clássico (ABNT / LaTeX booktabs), alinhado visualmente à UA2.

Lê os resultados reais capturados via `sys.settrace` em `docs/resultados_ua3.json`
e gera `docs/plano_teste_ua3.pdf`.
"""

from __future__ import annotations

import json
from pathlib import Path

from reportlab.graphics.shapes import Circle, Drawing, Line, Polygon, PolyLine, String
from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER, TA_JUSTIFY, TA_LEFT
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import (
    BaseDocTemplate,
    Frame,
    HRFlowable,
    NextPageTemplate,
    PageBreak,
    PageTemplate,
    Paragraph,
    Preformatted,
    Spacer,
    Table,
    TableStyle,
)

ROOT = Path(__file__).resolve().parent.parent
RESULTS_JSON = ROOT / "docs" / "resultados_ua3.json"
OUTPUT_PDF = ROOT / "docs" / "plano_teste_ua3.pdf"

FONT_DIR = Path("C:/Windows/Fonts")
pdfmetrics.registerFont(TTFont("Times", str(FONT_DIR / "times.ttf")))
pdfmetrics.registerFont(TTFont("Times-Bold", str(FONT_DIR / "timesbd.ttf")))
pdfmetrics.registerFont(TTFont("Times-Italic", str(FONT_DIR / "timesi.ttf")))
pdfmetrics.registerFont(TTFont("Times-BoldItalic", str(FONT_DIR / "timesbi.ttf")))
pdfmetrics.registerFontFamily(
    "Times",
    normal="Times",
    bold="Times-Bold",
    italic="Times-Italic",
    boldItalic="Times-BoldItalic",
)

pdfmetrics.registerFont(TTFont("Arial", str(FONT_DIR / "arial.ttf")))
pdfmetrics.registerFont(TTFont("Arial-Bold", str(FONT_DIR / "arialbd.ttf")))
pdfmetrics.registerFont(TTFont("Arial-Italic", str(FONT_DIR / "ariali.ttf")))
pdfmetrics.registerFont(TTFont("Arial-BoldItalic", str(FONT_DIR / "arialbi.ttf")))
pdfmetrics.registerFontFamily(
    "Arial",
    normal="Arial",
    bold="Arial-Bold",
    italic="Arial-Italic",
    boldItalic="Arial-BoldItalic",
)

pdfmetrics.registerFont(TTFont("Consolas", str(FONT_DIR / "consola.ttf")))
pdfmetrics.registerFont(TTFont("Consolas-Bold", str(FONT_DIR / "consolab.ttf")))

INK = colors.HexColor("#111111")
INK_MUTED = colors.HexColor("#555555")
RULE_DARK = colors.HexColor("#1F1F1F")
RULE_LIGHT = colors.HexColor("#D4D4D8")
HEADER_BG = colors.HexColor("#F2F2F2")
CODE_BG = colors.HexColor("#FAFAFA")
OK_GREEN = colors.HexColor("#166534")
ERR_RED = colors.HexColor("#991B1B")


def _esc(text: str) -> str:
    return text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def _draw_header_footer(canvas, doc, is_cover: bool = False):
    canvas.saveState()
    page_w, page_h = canvas._pagesize
    if not is_cover:
        margin = 12 * mm if page_w > page_h else 18 * mm
        canvas.setFont("Arial", 7.5)
        canvas.setFillColor(INK_MUTED)
        canvas.drawString(margin, page_h - 10 * mm, "Teste de Software (UA3) — Plano de Teste Estrutural | Help Desk IA")
        canvas.drawRightString(page_w - margin, page_h - 10 * mm, "Bruno E. Bertoldo (202304388) | Kelvin B. S. Castilho (202304405)")
        canvas.setStrokeColor(RULE_LIGHT)
        canvas.setLineWidth(0.4)
        canvas.line(margin, page_h - 12 * mm, page_w - margin, page_h - 12 * mm)
        canvas.line(margin, 12 * mm, page_w - margin, 12 * mm)
        canvas.drawString(margin, 8 * mm, "Execução real via pytest + rastreamento de caminho (sys.settrace)")
        canvas.drawRightString(page_w - margin, 8 * mm, f"{doc.page}")
    canvas.restoreState()


def _booktabs_style(extra_cmds=None):
    cmds = [
        ("BACKGROUND", (0, 0), (-1, 0), HEADER_BG),
        ("LINEABOVE", (0, 0), (-1, 0), 1.1, RULE_DARK),
        ("LINEBELOW", (0, 0), (-1, 0), 0.75, RULE_DARK),
        ("LINEBELOW", (0, 1), (-1, -2), 0.3, RULE_LIGHT),
        ("LINEBELOW", (0, -1), (-1, -1), 1.1, RULE_DARK),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("TOPPADDING", (0, 0), (-1, -1), 4),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
        ("LEFTPADDING", (0, 0), (-1, -1), 4),
        ("RIGHTPADDING", (0, 0), (-1, -1), 4),
    ]
    if extra_cmds:
        cmds.extend(extra_cmds)
    return TableStyle(cmds)


def _arrow(d: Drawing, x1: float, y1: float, x2: float, y2: float):
    import math
    d.add(Line(x1, y1, x2, y2, strokeColor=INK, strokeWidth=0.9))
    ang = math.atan2(y2 - y1, x2 - x1)
    size = 5.0
    ax1 = x2 - size * math.cos(ang - 0.42)
    ay1 = y2 - size * math.sin(ang - 0.42)
    ax2 = x2 - size * math.cos(ang + 0.42)
    ay2 = y2 - size * math.sin(ang + 0.42)
    d.add(Polygon([x2, y2, ax1, ay1, ax2, ay2], fillColor=INK, strokeColor=INK, strokeWidth=0.2))


def _build_cfg_drawing() -> Drawing:
    """Desenha o Grafo de Fluxo de Controle (GFC) de chunk_document com 9 nós e 11 arestas."""
    w, h = 440, 225
    d = Drawing(w, h)
    r = 12

    coords = {
        1: (220, 205),
        2: (220, 165),
        3: (115, 130),
        4: (115, 88),
        5: (55, 48),
        6: (325, 130),
        7: (325, 88),
        8: (385, 48),
        9: (220, 22),
    }

    # Arestas diretas
    _arrow(d, 220, 205 - r, 220, 165 + r)                      # 1 -> 2
    _arrow(d, 220 - r + 2, 165 - 4, 115 + r, 130 + 6)          # 2 -> 3
    _arrow(d, 220 + r - 2, 165 - 4, 325 - r, 130 + 6)          # 2 -> 6
    _arrow(d, 115, 130 - r, 115, 88 + r)                       # 3 -> 4
    _arrow(d, 115 - 9, 88 - 8, 55 + 9, 48 + 8)                 # 4 -> 5
    _arrow(d, 115 + 9, 88 - 8, 220 - r, 22 + 6)                # 4 -> 9
    _arrow(d, 325, 130 - r, 325, 88 + r)                       # 6 -> 7
    _arrow(d, 325 + 9, 88 - 8, 385 - 9, 48 + 8)                # 7 -> 8
    _arrow(d, 325 - 9, 88 - 8, 220 + r, 22 + 6)                # 7 -> 9

    # Aresta de retorno do laço 1 (5 -> 4 pela esquerda)
    d.add(PolyLine([55 - r, 48, 26, 48, 26, 88, 115 - r - 4, 88], strokeColor=INK, strokeWidth=0.9))
    _arrow(d, 115 - r - 8, 88, 115 - r, 88)

    # Aresta de retorno do laço 2 (8 -> 7 pela direita)
    d.add(PolyLine([385 + r, 48, 414, 48, 414, 88, 325 + r + 4, 88], strokeColor=INK, strokeWidth=0.9))
    _arrow(d, 325 + r + 8, 88, 325 + r, 88)

    # Rótulos das arestas (posicionados fora das linhas para leitura limpa)
    d.add(String(118, 160, "is_markdown = True", fontName="Arial", fontSize=7, fillColor=INK_MUTED))
    d.add(String(258, 160, "is_markdown = False", fontName="Arial", fontSize=7, fillColor=INK_MUTED))
    d.add(String(45, 76, "próx. chunk", fontName="Arial", fontSize=6.5, fillColor=INK_MUTED))
    d.add(String(175, 58, "fim laço 1", fontName="Arial", fontSize=6.5, fillColor=INK_MUTED))
    d.add(String(362, 76, "próx. chunk", fontName="Arial", fontSize=6.5, fillColor=INK_MUTED))
    d.add(String(265, 58, "fim laço 2", fontName="Arial", fontSize=6.5, fillColor=INK_MUTED, textAnchor="end"))
    d.add(String(6, 67, "volta", fontName="Arial", fontSize=6.5, fillColor=INK_MUTED))
    d.add(String(418, 67, "volta", fontName="Arial", fontSize=6.5, fillColor=INK_MUTED))

    # Nós (círculos)
    for node_id, (x, y) in coords.items():
        fill = HEADER_BG if node_id in (1, 9) else colors.white
        d.add(Circle(x, y, r, fillColor=fill, strokeColor=INK, strokeWidth=1.0))
        d.add(String(x, y - 3, str(node_id), fontName="Arial-Bold", fontSize=8.5, fillColor=INK, textAnchor="middle"))

    return d


CODE_WITH_NODES = """[Nó 1]  59  def chunk_document(text: str, is_markdown: bool = False, chunk_size: int = 800,
                               overlap: int = 100) -> List[Dict[str, Any]]:
        60      \"\"\"
        61      Divide um texto grande em pedaços menores (chunks) baseando-se no número de CARACTERES.
        62      Se for Markdown, preserva as seções lógicas (## Problema) para não quebrar passo a passo no meio.
        63      Retorna uma lista de dicionários contendo o 'text' e os 'metadata' (ex: {'secao': 'Problema X'}).
        64      \"\"\"
        65      result = []
        66
[Nó 2]  67      if is_markdown:
[Nó 3]  68          headers_to_split_on = [("##", "secao"), ("###", "subsecao")]
        69          md_splitter = MarkdownHeaderTextSplitter(headers_to_split_on=headers_to_split_on)
        70          secoes = md_splitter.split_text(text)
        71
        72          splitter = RecursiveCharacterTextSplitter(chunk_size=chunk_size, chunk_overlap=overlap)
        73          chunks_finais = splitter.split_documents(secoes)
        74
[Nó 4]  75          for chunk in chunks_finais:
[Nó 5]  76              result.append({
        77                  "text": chunk.page_content,
        78                  "metadata": chunk.metadata
        79              })
        80      else:
[Nó 6]  81          splitter = RecursiveCharacterTextSplitter(chunk_size=chunk_size, chunk_overlap=overlap)
        82          str_chunks = splitter.split_text(text)
[Nó 7]  83          for chunk in str_chunks:
[Nó 8]  84              result.append({
        85                  "text": chunk,
        86                  "metadata": {}
        87              })
        88
[Nó 9]  89      return result"""


def build_pdf():
    with open(RESULTS_JSON, "r", encoding="utf-8") as f:
        data = json.load(f)

    OUTPUT_PDF.parent.mkdir(parents=True, exist_ok=True)
    portrait_w, portrait_h = A4
    landscape_w, landscape_h = landscape(A4)

    doc = BaseDocTemplate(
        str(OUTPUT_PDF),
        pagesize=A4,
        leftMargin=18 * mm,
        rightMargin=18 * mm,
        topMargin=16 * mm,
        bottomMargin=16 * mm,
        title="Plano de Teste Estrutural UA3 - Help Desk IA",
        author="Bruno Evangelista Bertoldo; Kelvin Bruno de Souza Castilho",
    )

    frame_cover = Frame(22 * mm, 20 * mm, portrait_w - 44 * mm, portrait_h - 40 * mm, id="cover")
    frame_portrait = Frame(18 * mm, 16 * mm, portrait_w - 36 * mm, portrait_h - 32 * mm, id="portrait")
    frame_landscape = Frame(12 * mm, 15 * mm, landscape_w - 24 * mm, landscape_h - 30 * mm, id="landscape")

    doc.addPageTemplates([
        PageTemplate(id="Cover", frames=[frame_cover], onPage=lambda c, d: _draw_header_footer(c, d, is_cover=True)),
        PageTemplate(id="Portrait", frames=[frame_portrait], onPage=lambda c, d: _draw_header_footer(c, d, is_cover=False)),
        PageTemplate(id="Landscape", frames=[frame_landscape], onPage=lambda c, d: _draw_header_footer(c, d, is_cover=False), pagesize=landscape(A4)),
    ])

    base = getSampleStyleSheet()
    st_cover_inst = ParagraphStyle("CoverInst", parent=base["Normal"], fontName="Arial-Bold", fontSize=10, leading=14, textColor=INK, alignment=TA_CENTER, spaceAfter=4)
    st_cover_sub_inst = ParagraphStyle("CoverSubInst", parent=base["Normal"], fontName="Arial", fontSize=9.5, leading=13, textColor=INK_MUTED, alignment=TA_CENTER)
    st_cover_authors = ParagraphStyle("CoverAuthors", parent=base["Normal"], fontName="Times", fontSize=11.5, leading=16, textColor=INK, alignment=TA_CENTER)
    st_cover_title = ParagraphStyle("CoverTitle", parent=base["Normal"], fontName="Times-Bold", fontSize=20, leading=25, textColor=INK, alignment=TA_CENTER, spaceAfter=6)
    st_cover_subtitle = ParagraphStyle("CoverSub", parent=base["Normal"], fontName="Times-Italic", fontSize=12, leading=16, textColor=INK_MUTED, alignment=TA_CENTER)
    st_cover_meta = ParagraphStyle("CoverMeta", parent=base["Normal"], fontName="Times", fontSize=10, leading=14.5, textColor=INK, alignment=TA_LEFT, leftIndent=6)
    st_cover_date = ParagraphStyle("CoverDate", parent=base["Normal"], fontName="Times", fontSize=11, textColor=INK, alignment=TA_CENTER)

    st_h1 = ParagraphStyle("H1", parent=base["Normal"], fontName="Arial-Bold", fontSize=12, leading=16, textColor=INK, spaceBefore=6, spaceAfter=3)
    st_h2 = ParagraphStyle("H2", parent=base["Normal"], fontName="Arial-Bold", fontSize=10, leading=13.5, textColor=INK, spaceBefore=7, spaceAfter=3)
    st_body = ParagraphStyle("Body", parent=base["Normal"], fontName="Times", fontSize=10, leading=13.8, textColor=INK, alignment=TA_JUSTIFY, spaceAfter=5)
    st_code = ParagraphStyle("Code", parent=base["Normal"], fontName="Consolas", fontSize=6.8, leading=8.8, textColor=INK)

    st_th = ParagraphStyle("TH", parent=base["Normal"], fontName="Arial-Bold", fontSize=7.8, leading=9.5, textColor=INK, alignment=TA_LEFT)
    st_th_c = ParagraphStyle("THCenter", parent=st_th, alignment=TA_CENTER)
    st_td = ParagraphStyle("TD", parent=base["Normal"], fontName="Arial", fontSize=7.4, leading=9.5, textColor=INK, alignment=TA_LEFT)
    st_td_b = ParagraphStyle("TDBold", parent=st_td, fontName="Arial-Bold")
    st_td_c = ParagraphStyle("TDCenter", parent=st_td, alignment=TA_CENTER)
    st_td_mono = ParagraphStyle("TDMono", parent=base["Normal"], fontName="Consolas", fontSize=7.2, leading=9.2, textColor=INK, alignment=TA_LEFT)
    st_td_mono_c = ParagraphStyle("TDMonoC", parent=st_td_mono, alignment=TA_CENTER)
    st_td_ok = ParagraphStyle("TDOk", parent=st_td_b, textColor=OK_GREEN, alignment=TA_CENTER)
    st_td_err = ParagraphStyle("TDErr", parent=st_td_b, textColor=ERR_RED, alignment=TA_CENTER)

    cov = data["cobertura"]
    cts = data["casos_de_teste"]
    elems = data["elementos_requeridos"]

    story = []

    # =========================================================================
    # CAPA CLÁSSICA
    # =========================================================================
    story.append(Spacer(1, 8 * mm))
    story.append(Paragraph("DISCIPLINA DE TESTE DE SOFTWARE", st_cover_inst))
    story.append(Paragraph("Unidade de Aprendizagem 3 (UA3) — Teste Estrutural de Software", st_cover_sub_inst))
    story.append(Spacer(1, 22 * mm))

    story.append(Paragraph(
        "Bruno Evangelista Bertoldo — Matrícula: 202304388<br/>"
        "Kelvin Bruno de Souza Castilho — Matrícula: 202304405",
        st_cover_authors,
    ))
    story.append(Spacer(1, 28 * mm))

    story.append(HRFlowable(width="100%", thickness=1.0, color=RULE_DARK, spaceAfter=10))
    story.append(Paragraph("PLANO DE TESTE ESTRUTURAL (CAIXA-BRANCA)", st_cover_title))
    story.append(Paragraph(
        "Teste Baseado em Fluxo de Dados (Associações Def-Uso) na função chunk_document do sistema Help Desk IA",
        st_cover_subtitle,
    ))
    story.append(HRFlowable(width="100%", thickness=0.6, color=RULE_DARK, spaceBefore=10, spaceAfter=22))

    meta_tbl = Table([[
        Paragraph(
            "<b>Sistema / Módulo testado:</b> Help Desk IA — <font face='Consolas' size='9'>app/rag.py :: chunk_document</font> (linhas 59 a 89)<br/>"
            "<b>Estrutura analisada:</b> 8 variáveis inter-nós (4 parâmetros + 4 locais), 1 desvio condicional e 2 laços <font face='Consolas' size='9'>for</font><br/>"
            "<b>Critérios aplicados:</b> Todos-Nós, Todas-Arestas, Todas-Definições e Todos-Usos (associações def-uso)<br/>"
            "<b>Execução real:</b> <font face='Consolas' size='9'>pytest tests/test_ua3_estrutural.py -v</font> com rastreamento de nós via <font face='Consolas' size='9'>sys.settrace</font><br/>"
            "<b>Data da execução:</b> 26/11/2026 &nbsp;|&nbsp; <b>Branch:</b> <font face='Consolas' size='9'>feature/trabalho-faculdade</font><br/>"
            f"<b>Síntese:</b> {data['total_cts']} Casos de Teste resolvidos ({data['ok']} OK, {data['erro']} ERRO) — "
            f"<b>{cov['todos_usos']['percentual']:.1f}% de cobertura</b> em Todos-Usos ({cov['todos_usos']['cobertos']}/{cov['todos_usos']['total']})",
            st_cover_meta,
        )
    ]], colWidths=[166 * mm])
    meta_tbl.setStyle(TableStyle([
        ("LINEBEFORE", (0, 0), (0, -1), 1.5, RULE_DARK),
        ("TOPPADDING", (0, 0), (-1, -1), 4),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
        ("LEFTPADDING", (0, 0), (-1, -1), 10),
    ]))
    story.append(meta_tbl)
    story.append(Spacer(1, 42 * mm))
    story.append(Paragraph("Novembro de 2026", st_cover_date))

    story.append(NextPageTemplate("Portrait"))
    story.append(PageBreak())

    # =========================================================================
    # 1. CÓDIGO-FONTE TESTADO
    # =========================================================================
    story.append(Paragraph("1. Código-Fonte Testado e Mapeamento de Nós", st_h1))
    story.append(HRFlowable(width="100%", thickness=0.7, color=RULE_DARK, spaceAfter=6))
    story.append(Paragraph(
        "Foi selecionada a função real <font face='Consolas' size='9'>chunk_document</font>, localizada em "
        "<font face='Consolas' size='9'>app/rag.py</font> (linhas 59 a 89) do projeto <b>Help Desk IA</b>. Ela "
        "recebe 4 parâmetros de entrada (<font face='Consolas' size='9'>text</font>, "
        "<font face='Consolas' size='9'>is_markdown</font>, <font face='Consolas' size='9'>chunk_size</font>, "
        "<font face='Consolas' size='9'>overlap</font>), manipula variáveis locais de controle e acumulação "
        "(<font face='Consolas' size='9'>result</font>, <font face='Consolas' size='9'>chunks_finais</font>, "
        "<font face='Consolas' size='9'>str_chunks</font>, <font face='Consolas' size='9'>chunk</font>) e "
        "possui um desvio condicional (<font face='Consolas' size='9'>if/else</font>) com dois laços de "
        "repetição (<font face='Consolas' size='9'>for</font>) independentes.",
        st_body,
    ))

    code_box = Table([[Preformatted(CODE_WITH_NODES, st_code)]], colWidths=[174 * mm])
    code_box.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, -1), CODE_BG),
        ("BOX", (0, 0), (-1, -1), 0.5, RULE_LIGHT),
        ("LINEBEFORE", (0, 0), (0, -1), 1.5, RULE_DARK),
        ("TOPPADDING", (0, 0), (-1, -1), 6),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
        ("LEFTPADDING", (0, 0), (-1, -1), 8),
        ("RIGHTPADDING", (0, 0), (-1, -1), 6),
    ]))
    story.append(code_box)
    story.append(Spacer(1, 4 * mm))

    # =========================================================================
    # 2. GRAFO DE FLUXO DE CONTROLE (GFC) E TABELA DEF / C-USO / P-USO
    # =========================================================================
    story.append(Paragraph("2. Grafo de Fluxo de Controle (GFC) e Fluxo de Dados", st_h1))
    story.append(HRFlowable(width="100%", thickness=0.7, color=RULE_DARK, spaceAfter=5))
    story.append(Paragraph(
        "O GFC abaixo representa os <b>9 nós</b> (blocos básicos) e <b>11 arestas</b> da função. A Complexidade "
        "Ciclomática de McCabe é <b>V(G) = E − N + 2 = 11 − 9 + 2 = 4</b> (3 nós de decisão: 2, 4 e 7).",
        st_body,
    ))

    cfg_tbl = Table([[_build_cfg_drawing()]], colWidths=[174 * mm])
    cfg_tbl.setStyle(TableStyle([
        ("ALIGN", (0, 0), (-1, -1), "CENTER"),
        ("TOPPADDING", (0, 0), (-1, -1), 2),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 2),
    ]))
    story.append(cfg_tbl)
    story.append(PageBreak())

    story.append(Paragraph("2.1 Definições (def), Usos Computacionais (c-uso) e Predicativos (p-uso)", st_h2))
    du_node_rows = [
        [
            Paragraph("<b>Nó / Aresta</b>", st_th_c),
            Paragraph("<b>Comando / Papel</b>", st_th),
            Paragraph("<b>def(i)</b>", st_th),
            Paragraph("<b>c-uso(i)</b>", st_th),
            Paragraph("<b>p-uso(i, j)</b>", st_th),
        ],
        ["Nó 1", "Entrada + result = []", "text, is_markdown, chunk_size, overlap, result", "-", "-"],
        ["Nó 2", "if is_markdown:", "-", "-", "(2, 3) e (2, 6): is_markdown"],
        ["Nó 3", "Split Markdown + split_documents", "chunks_finais (+ locais internas)", "text, chunk_size, overlap", "-"],
        ["Nó 4", "for chunk in chunks_finais:", "chunk (ao entrar em 5)", "-", "(4, 5) e (4, 9): chunks_finais"],
        ["Nó 5", "result.append({...}) [Laço 1]", "result (mutação)", "result, chunk", "-"],
        ["Nó 6", "Split texto simples", "str_chunks (+ splitter)", "text, chunk_size, overlap", "-"],
        ["Nó 7", "for chunk in str_chunks:", "chunk (ao entrar em 8)", "-", "(7, 8) e (7, 9): str_chunks"],
        ["Nó 8", "result.append({...}) [Laço 2]", "result (mutação)", "result, chunk", "-"],
        ["Nó 9", "return result", "-", "result", "-"],
    ]
    du_node_data = [du_node_rows[0]] + [
        [
            Paragraph(r[0], st_td_mono_c),
            Paragraph(_esc(r[1]), st_td),
            Paragraph(_esc(r[2]), st_td),
            Paragraph(_esc(r[3]), st_td),
            Paragraph(_esc(r[4]), st_td),
        ]
        for r in du_node_rows[1:]
    ]
    du_node_tbl = Table(du_node_data, colWidths=[18 * mm, 44 * mm, 44 * mm, 32 * mm, 36 * mm], repeatRows=1)
    du_node_tbl.setStyle(_booktabs_style())
    story.append(du_node_tbl)
    story.append(Spacer(1, 3 * mm))
    story.append(Paragraph(
        "<i>Nota sobre variáveis intra-nó:</i> as variáveis locais <font face='Consolas' size='8'>headers_to_split_on</font>, "
        "<font face='Consolas' size='8'>md_splitter</font>, <font face='Consolas' size='8'>secoes</font> (Nó 3) e "
        "<font face='Consolas' size='8'>splitter</font> (Nós 3 e 6) são definidas e usadas exclusivamente dentro do mesmo "
        "bloco básico (intra-nó); como não cruzam fronteiras entre nós distintos, não geram associações def-uso inter-nós.",
        st_td,
    ))
    story.append(Spacer(1, 4 * mm))

    # =========================================================================
    # 3. CONJUNTOS DE ELEMENTOS REQUERIDOS OBTIDOS
    # =========================================================================
    story.append(Paragraph("3. Conjuntos de Elementos Requeridos Obtidos", st_h1))
    story.append(HRFlowable(width="100%", thickness=0.7, color=RULE_DARK, spaceAfter=5))
    story.append(Paragraph(
        "<b>• Todos-Nós (9):</b> <font face='Consolas' size='8.5'>{1, 2, 3, 4, 5, 6, 7, 8, 9}</font><br/>"
        "<b>• Todas-Arestas (11):</b> <font face='Consolas' size='8.5'>{(1,2), (2,3), (2,6), (3,4), (4,5), (5,4), (4,9), (6,7), (7,8), (8,7), (7,9)}</font><br/>"
        "<b>• Todas-Definições (11 pares def):</b> <font face='Consolas' size='8.5'>{(1,text), (1,is_markdown), (1,chunk_size), (1,overlap), (1,result), (3,chunks_finais), (4,chunk), (5,result), (6,str_chunks), (7,chunk), (8,result)}</font><br/>"
        "<b>• Todos-Usos (21 associações def-uso inter-nós — 15 c-uso e 6 p-uso):</b> detalhadas na tabela abaixo:",
        st_body,
    ))

    # Mapeia quais CTs cobrem cada DU
    du_to_cts: dict[str, list[str]] = {e["id"]: [] for e in elems}
    for ct in cts:
        for du_id in ct["associacoes_cobertas"]:
            du_to_cts[du_id].append(ct["id"])

    req_data = [[
        Paragraph("<b>ID</b>", st_th_c),
        Paragraph("<b>Tipo</b>", st_th_c),
        Paragraph("<b>Associação (def, uso, variável)</b>", st_th),
        Paragraph("<b>Variável</b>", st_th),
        Paragraph("<b>Coberta pelos CTs</b>", st_th),
    ]]
    for e in elems:
        cts_str = ", ".join(du_to_cts[e["id"]])
        req_data.append([
            Paragraph(e["id"], st_td_mono_c),
            Paragraph(e["tipo"], st_td_c),
            Paragraph(_esc(e["assoc"]), st_td_mono),
            Paragraph(_esc(e["variavel"]), st_td),
            Paragraph(cts_str, st_td),
        ])

    req_tbl = Table(req_data, colWidths=[14 * mm, 16 * mm, 64 * mm, 28 * mm, 52 * mm], repeatRows=1)
    req_tbl.setStyle(_booktabs_style([("TOPPADDING", (0, 0), (-1, -1), 2.8), ("BOTTOMPADDING", (0, 0), (-1, -1), 2.8)]))
    story.append(req_tbl)

    # =========================================================================
    # 4. PLANO DE TESTE ESTRUTURAL (TABELA EM PAISAGEM)
    # =========================================================================
    story.append(NextPageTemplate("Landscape"))
    story.append(PageBreak())

    story.append(Paragraph("4. Plano de Teste Estrutural — Casos de Teste Resolvidos (CT1 a CT6)", st_h1))
    story.append(HRFlowable(width="100%", thickness=0.7, color=RULE_DARK, spaceAfter=5))
    story.append(Paragraph(
        "Os caminhos percorridos e resultados ocorridos abaixo foram capturados em execução real de "
        "<font face='Consolas' size='9'>chunk_document</font> via <font face='Consolas' size='9'>pytest</font> e "
        "<font face='Consolas' size='9'>sys.settrace</font> (arquivo <font face='Consolas' size='9'>docs/resultados_ua3.json</font>).",
        st_body,
    ))

    ct_data = [[
        Paragraph("<b>Nº CT</b>", st_th_c),
        Paragraph("<b>Elemento Requerido (associação def, uso)</b>", st_th),
        Paragraph("<b>Dado de Entrada</b>", st_th),
        Paragraph("<b>Esperado</b>", st_th),
        Paragraph("<b>Caminho Percorrido</b>", st_th),
        Paragraph("<b>Resultado Ocorrido</b>", st_th),
        Paragraph("<b>Status</b>", st_th_c),
    ]]
    for ct in cts:
        st_cell = st_td_ok if ct["status"] == "OK" else st_td_err
        ct_data.append([
            Paragraph(_esc(ct["id"]), st_td_mono_c),
            Paragraph(_esc(ct["elemento_requerido"]), st_td),
            Paragraph(_esc(ct["entrada"]), st_td_mono),
            Paragraph(_esc(ct["esperado"]), st_td),
            Paragraph(_esc(ct["caminho_str"]), st_td_mono),
            Paragraph(_esc(ct["resultado_ocorrido"]), st_td),
            Paragraph(_esc(ct["status"]), st_cell),
        ])

    # A4 Paisagem com margens 12mm => 273 mm úteis
    ct_tbl = Table(ct_data, colWidths=[14 * mm, 58 * mm, 55 * mm, 40 * mm, 48 * mm, 44 * mm, 14 * mm], repeatRows=1)
    ct_tbl.setStyle(_booktabs_style([
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("TOPPADDING", (0, 0), (-1, -1), 5),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
    ]))
    story.append(ct_tbl)

    # =========================================================================
    # 5. PERCENTUAL DE COBERTURA ALCANÇADA E CONCLUSÃO
    # =========================================================================
    story.append(NextPageTemplate("Portrait"))
    story.append(PageBreak())

    story.append(Paragraph("5. Percentual de Cobertura Alcançada e Conclusão", st_h1))
    story.append(HRFlowable(width="100%", thickness=0.7, color=RULE_DARK, spaceAfter=6))

    cov_rows = [
        [
            Paragraph("<b>Critério Estrutural</b>", st_th),
            Paragraph("<b>Elementos Cobertos</b>", st_th_c),
            Paragraph("<b>Total Requerido</b>", st_th_c),
            Paragraph("<b>Cobertura Alcançada</b>", st_th_c),
        ],
        ["Todos-Nós (Comandos)", str(cov["todos_nos"]["cobertos"]), str(cov["todos_nos"]["total"]), f"{cov['todos_nos']['percentual']:.1f}%"],
        ["Todas-Arestas (Ramos / Desvios)", str(cov["todas_arestas"]["cobertos"]), str(cov["todas_arestas"]["total"]), f"{cov['todas_arestas']['percentual']:.1f}%"],
        ["Todas-Definições (all-defs)", str(cov["todas_definicoes"]["cobertos"]), str(cov["todas_definicoes"]["total"]), f"{cov['todas_definicoes']['percentual']:.1f}%"],
        ["Todos-Usos (all-uses: 15 c-uso + 6 p-uso)", str(cov["todos_usos"]["cobertos"]), str(cov["todos_usos"]["total"]), f"{cov['todos_usos']['percentual']:.1f}%"],
    ]
    cov_data = [cov_rows[0]] + [
        [
            Paragraph(r[0], st_td_b),
            Paragraph(r[1], st_td_c),
            Paragraph(r[2], st_td_c),
            Paragraph(r[3], st_td_ok),
        ]
        for r in cov_rows[1:]
    ]
    cov_tbl = Table(cov_data, colWidths=[76 * mm, 32 * mm, 32 * mm, 34 * mm])
    cov_tbl.setStyle(_booktabs_style([
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("TOPPADDING", (0, 0), (-1, -1), 5),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
    ]))
    story.append(cov_tbl)
    story.append(Spacer(1, 6 * mm))

    story.append(Paragraph("5.1 Metodologia de Medição, Evidência Independente e Síntese Técnica", st_h2))
    story.append(Paragraph(
        "Com um conjunto enxuto de <b>6 Casos de Teste</b> (CT1 a CT6), todos aprovados em execução real "
        "(<font face='Consolas' size='9'>6 passed</font>), alcançou-se <b>100,0% de cobertura</b> em todos os "
        "critérios estruturais avaliados — incluindo o critério mais forte da hierarquia aplicada "
        "(<b>Todos-Usos</b>, com 21 de 21 associações cobertas).",
        st_body,
    ))
    story.append(Paragraph(
        "<b>Como a cobertura foi calculada:</b> o <font face='Consolas' size='9'>sys.settrace</font> instrumentou a "
        "execução real de <font face='Consolas' size='9'>chunk_document</font> registrando a sequência exata de linhas "
        "e nós percorridos em cada CT. A cobertura das 21 associações def-uso (e das 11 definições) foi <b>derivada "
        "analiticamente</b> a partir desses caminhos reais capturados — verificando a existência de caminho livre de "
        "definição (<i>def-clear path</i>) entre o nó de definição e o nó/aresta de uso — e não medida diretamente em "
        "tempo de execução por analisador de bytecode.",
        st_body,
    ))
    story.append(Paragraph(
        "<b>Segunda evidência independente (<font face='Consolas' size='9'>coverage.py --branch</font>):</b> como no "
        "Python 3.11 o <font face='Consolas' size='9'>pytest-cov</font> e o <font face='Consolas' size='9'>sys.settrace</font> "
        "competem pelo mesmo hook único de rastreamento, executou-se uma medição isolada com "
        "<font face='Consolas' size='9'>coverage.Coverage(branch=True, source=['app.rag'])</font> sobre as mesmas 6 entradas. "
        "O relatório apontou linhas ausentes apenas nas demais funções do arquivo (<font face='Consolas' size='8.5'>40-57, "
        "96-113, 123-138, 153-219, 229-253, 264-292</font>), confirmando <b>0 linhas ausentes e 0 ramos faltantes</b> "
        "em todo o intervalo de <font face='Consolas' size='9'>chunk_document</font> (linhas 59–89) — corroborando os "
        "100% em Todos-Nós e Todas-Arestas obtidos pelo <font face='Consolas' size='9'>sys.settrace</font>.",
        st_body,
    ))
    story.append(Paragraph(
        "O teste dos dois laços <font face='Consolas' size='9'>for</font> seguiu a estratégia clássica de "
        "<b>0 iterações</b> (CT1 e CT4, cobrindo <font face='Consolas' size='9'>(1, 9, result)</font> e as arestas "
        "de saída direta <font face='Consolas' size='9'>(4, 9)</font> e <font face='Consolas' size='9'>(7, 9)</font>), "
        "<b>1 iteração</b> (CT2 e CT5, cobrindo o primeiro uso de <font face='Consolas' size='9'>result</font> "
        "após inicialização e o uso de <font face='Consolas' size='9'>chunk</font>) e <b>múltiplas iterações</b> "
        "(CT3 com 3 iterações e CT6 com 2 iterações, indispensáveis para cobrir as auto-associações de laço "
        "<font face='Consolas' size='9'>(8, 8, result)</font> e <font face='Consolas' size='9'>(5, 5, result)</font>).",
        st_body,
    ))

    doc.build(story)
    print(f"PDF UA3 gerado com sucesso: {OUTPUT_PDF} ({OUTPUT_PDF.stat().st_size} bytes)")


if __name__ == "__main__":
    build_pdf()
