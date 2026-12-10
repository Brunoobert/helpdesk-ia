"""
Gerador do PDF do Plano de Teste de Mutantes em Linguagem C.
Estilo acadêmico clássico (Times New Roman + Arial + Consolas + booktabs).

Lê `mutacao_c/analisa_chamados.c` e `docs/resultados_mutacao_c.json`
e gera `docs/plano_teste_mutantes_c.pdf`.
"""

from __future__ import annotations

import json
from pathlib import Path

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
ORIGINAL_C = ROOT / "mutacao_c" / "analisa_chamados.c"
RESULTS_JSON = ROOT / "docs" / "resultados_mutacao_c.json"
OUTPUT_PDF = ROOT / "docs" / "plano_teste_mutantes_c.pdf"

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
WARN_RED = colors.HexColor("#991B1B")
WARN_ROW_BG = colors.HexColor("#FDF2F2")
WARN_BADGE_BG = colors.HexColor("#FEE2E2")


def _esc(text: str) -> str:
    return text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def _draw_header_footer(canvas, doc, is_cover: bool = False):
    canvas.saveState()
    page_w, page_h = canvas._pagesize
    if not is_cover:
        margin = 12 * mm if page_w > page_h else 18 * mm
        canvas.setFont("Arial", 7.5)
        canvas.setFillColor(INK_MUTED)
        canvas.drawString(margin, page_h - 10 * mm, "Teste de Software — Plano de Teste de Mutantes (Linguagem C)")
        canvas.drawRightString(page_w - margin, page_h - 10 * mm, "Bruno Evangelista Bertoldo (202304388)")
        canvas.setStrokeColor(RULE_LIGHT)
        canvas.setLineWidth(0.4)
        canvas.line(margin, page_h - 12 * mm, page_w - margin, page_h - 12 * mm)
        canvas.line(margin, 12 * mm, page_w - margin, 12 * mm)
        canvas.drawString(margin, 8 * mm, "Execução real compilada com ziglang cc (Original + 8 Mutantes)")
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


def build_pdf():
    data = json.loads(RESULTS_JSON.read_text(encoding="utf-8"))
    source_lines = ORIGINAL_C.read_text(encoding="utf-8").splitlines()
    numbered_code = "\n".join(f"{i:2d}  {line}" for i, line in enumerate(source_lines, start=1))

    resumo = data["resumo"]
    mutantes = data["mutantes"]
    mut_by_id = {m["id"]: m for m in mutantes}
    rodada_1 = data["rodada_1"]
    rodada_2 = data["rodada_2"]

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
        title="Plano de Teste de Mutantes em C - Bruno Evangelista Bertoldo",
        author="Bruno Evangelista Bertoldo",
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
    st_cover_authors = ParagraphStyle("CoverAuthors", parent=base["Normal"], fontName="Times", fontSize=12, leading=16, textColor=INK, alignment=TA_CENTER)
    st_cover_title = ParagraphStyle("CoverTitle", parent=base["Normal"], fontName="Times-Bold", fontSize=20, leading=25, textColor=INK, alignment=TA_CENTER, spaceAfter=6)
    st_cover_subtitle = ParagraphStyle("CoverSub", parent=base["Normal"], fontName="Times-Italic", fontSize=12, leading=16, textColor=INK_MUTED, alignment=TA_CENTER)
    st_cover_meta = ParagraphStyle("CoverMeta", parent=base["Normal"], fontName="Times", fontSize=10, leading=14.5, textColor=INK, alignment=TA_LEFT, leftIndent=6)
    st_cover_date = ParagraphStyle("CoverDate", parent=base["Normal"], fontName="Times", fontSize=11, textColor=INK, alignment=TA_CENTER)

    st_h1 = ParagraphStyle("H1", parent=base["Normal"], fontName="Arial-Bold", fontSize=12, leading=16, textColor=INK, spaceBefore=6, spaceAfter=3)
    st_h2 = ParagraphStyle("H2", parent=base["Normal"], fontName="Arial-Bold", fontSize=10, leading=13.5, textColor=INK, spaceBefore=7, spaceAfter=3)
    st_body = ParagraphStyle("Body", parent=base["Normal"], fontName="Times", fontSize=10, leading=13.8, textColor=INK, alignment=TA_JUSTIFY, spaceAfter=5)
    st_bullet = ParagraphStyle("Bullet", parent=st_body, leftIndent=14, firstLineIndent=-9, spaceAfter=3.5)
    st_code = ParagraphStyle("Code", parent=base["Normal"], fontName="Consolas", fontSize=7.2, leading=9.3, textColor=INK)

    st_th = ParagraphStyle("TH", parent=base["Normal"], fontName="Arial-Bold", fontSize=7.8, leading=9.5, textColor=INK, alignment=TA_LEFT)
    st_th_c = ParagraphStyle("THCenter", parent=st_th, alignment=TA_CENTER)
    st_td = ParagraphStyle("TD", parent=base["Normal"], fontName="Arial", fontSize=7.4, leading=9.5, textColor=INK, alignment=TA_LEFT)
    st_td_b = ParagraphStyle("TDBold", parent=st_td, fontName="Arial-Bold")
    st_td_c = ParagraphStyle("TDCenter", parent=st_td, alignment=TA_CENTER)
    st_td_mono = ParagraphStyle("TDMono", parent=base["Normal"], fontName="Consolas", fontSize=7.1, leading=9.2, textColor=INK, alignment=TA_LEFT)
    st_td_mono_c = ParagraphStyle("TDMonoC", parent=st_td_mono, alignment=TA_CENTER)
    st_td_killed = ParagraphStyle("TDKilled", parent=st_td_b, textColor=OK_GREEN, alignment=TA_CENTER)
    st_td_alive = ParagraphStyle("TDAlive", parent=st_td_b, textColor=WARN_RED, alignment=TA_CENTER)

    story = []

    # =========================================================================
    # CAPA
    # =========================================================================
    story.append(Spacer(1, 8 * mm))
    story.append(Paragraph("DISCIPLINA DE TESTE DE SOFTWARE", st_cover_inst))
    story.append(Paragraph("Teste Baseado em Defeitos — Análise de Mutantes em Linguagem C", st_cover_sub_inst))
    story.append(Spacer(1, 24 * mm))

    story.append(Paragraph(
        "Bruno Evangelista Bertoldo — Matrícula: 202304388<br/>"
        "<i>(Equipe individual — requisito mínimo: 6 mutantes)</i>",
        st_cover_authors,
    ))
    story.append(Spacer(1, 28 * mm))

    story.append(HRFlowable(width="100%", thickness=1.0, color=RULE_DARK, spaceAfter=10))
    story.append(Paragraph("PLANO DE TESTE DE MUTANTES (LINGUAGEM C)", st_cover_title))
    story.append(Paragraph(
        "Aplicação de Operadores de Mutação, Execução Comparativa (Original vs. Mutante) e Cálculo do Escore de Mutação",
        st_cover_subtitle,
    ))
    story.append(HRFlowable(width="100%", thickness=0.6, color=RULE_DARK, spaceBefore=10, spaceAfter=22))

    meta_tbl = Table([[
        Paragraph(
            "<b>Programa em C testado:</b> <font face='Consolas' size='9'>mutacao_c/analisa_chamados.c</font> (Análise de atendimentos e SLA)<br/>"
            "<b>Quantidade de mutantes:</b> 8 mutantes (M1 a M8), cobrindo 8 categorias de <font face='Consolas' size='9'>operadores_mutacao.pdf</font><br/>"
            "<b>Compilador e ambiente:</b> <font face='Consolas' size='9'>ziglang cc (zig 0.17.1)</font> com execução automatizada em Python<br/>"
            "<b>Conjuntos de entrada:</b> <font face='Consolas' size='9'>E1</font> (rodada inicial para todos) + <font face='Consolas' size='9'>E2</font> e <font face='Consolas' size='9'>E3</font> (refinamento p/ sobreviventes)<br/>"
            "<b>Data da execução:</b> 09/12/2026 &nbsp;|&nbsp; <b>Evidência:</b> <font face='Consolas' size='9'>docs/resultados_mutacao_c.json</font><br/>"
            f"<b>Síntese:</b> Rodada 1: {resumo['mortos_rodada_1']}/{resumo['total_mutantes']} mortos ({resumo['escore_rodada_1_pct']:.1f}%) "
            f"→ Após refinamento (E2/E3): <b>{resumo['mortos_final']}/{resumo['total_mutantes']} mortos ({resumo['escore_final_pct']:.1f}%)</b>",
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
    story.append(Spacer(1, 40 * mm))
    story.append(Paragraph("Dezembro de 2026", st_cover_date))

    story.append(NextPageTemplate("Portrait"))
    story.append(PageBreak())

    # =========================================================================
    # 1. PROGRAMA ORIGINAL EM C E REGRA DE NEGÓCIO
    # =========================================================================
    story.append(Paragraph("1. Programa Original em C e Critério de Teste", st_h1))
    story.append(HRFlowable(width="100%", thickness=0.7, color=RULE_DARK, spaceAfter=6))
    story.append(Paragraph(
        "O programa <font face='Consolas' size='9'>analisa_chamados.c</font> processa um vetor de tempos de "
        "atendimento de chamados de suporte (em minutos) e um parâmetro <font face='Consolas' size='9'>limite_sla</font>. "
        "Valores menores ou iguais a zero são desconsiderados (<font face='Consolas' size='9'>continue</font>). "
        "Chamados positivos são somados em <font face='Consolas' size='9'>soma_validos</font>; aqueles que "
        "ultrapassam <font face='Consolas' size='9'>limite_sla</font> <b>e</b> possuem tempo maior ou igual a 60 "
        "minutos incrementam o contador <font face='Consolas' size='9'>criticos</font>. Ao final, calcula-se "
        "<font face='Consolas' size='9'>pontuacao = soma_validos + (criticos * 10)</font>.",
        st_body,
    ))

    code_box = Table([[Preformatted(numbered_code, st_code)]], colWidths=[174 * mm])
    code_box.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, -1), CODE_BG),
        ("BOX", (0, 0), (-1, -1), 0.5, RULE_LIGHT),
        ("LINEBEFORE", (0, 0), (0, -1), 1.5, RULE_DARK),
        ("TOPPADDING", (0, 0), (-1, -1), 5),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
        ("LEFTPADDING", (0, 0), (-1, -1), 8),
        ("RIGHTPADDING", (0, 0), (-1, -1), 6),
    ]))
    story.append(code_box)
    story.append(Spacer(1, 3 * mm))
    story.append(Paragraph(
        "<b>Procedimento adotado:</b> cada entrada é executada <b>inicialmente no programa original</b> compilado para "
        "obter o oráculo esperado e, em seguida, executada em cada <b>mutante</b> compilado (timeout de 2s para detectar "
        "loops infinitos). O mutante é considerado <b>MORTO</b> se sua saída ou código de encerramento divergir do "
        "original, e <b>VIVO</b> caso produza saída idêntica.",
        st_body,
    ))
    story.append(PageBreak())

    # =========================================================================
    # 2. CATÁLOGO DOS 8 MUTANTES GERADOS
    # =========================================================================
    story.append(Paragraph("2. Catálogo dos Mutantes Gerados (M1 a M8)", st_h1))
    story.append(HRFlowable(width="100%", thickness=0.7, color=RULE_DARK, spaceAfter=6))
    story.append(Paragraph(
        "Seguindo o documento de referência (<font face='Consolas' size='9'>operadores_mutacao.pdf</font>) e o requisito "
        "de no mínimo 6 mutantes por integrante, foram gerados <b>8 mutantes distintos</b> em "
        "<font face='Consolas' size='9'>mutacao_c/mutantes/</font>, aplicando um único operador por mutante:",
        st_body,
    ))

    cat_data = [[
        Paragraph("<b>ID</b>", st_th_c),
        Paragraph("<b>Categoria / Operador de Mutação</b>", st_th),
        Paragraph("<b>Linha</b>", st_th_c),
        Paragraph("<b>Código Original → Código Mutado</b>", st_th),
        Paragraph("<b>Efeito Esperado da Falha</b>", st_th),
    ]]
    for m in mutantes:
        diff_html = (
            f"<b>Orig:</b> <font face='Consolas' size='6.8'>{_esc(m['codigo_original'])}</font><br/>"
            f"<b>Mut:</b>  <font face='Consolas' size='6.8'>{_esc(m['codigo_mutado'])}</font>"
        )
        cat_data.append([
            Paragraph(m["id"], st_td_mono_c),
            Paragraph(f"<b>{_esc(m['categoria'])}</b><br/>{_esc(m['operador'])}", st_td),
            Paragraph(str(m["linha"]), st_td_mono_c),
            Paragraph(diff_html, st_td),
            Paragraph(_esc(m["impacto_esperado"]), st_td),
        ])

    cat_tbl = Table(cat_data, colWidths=[12 * mm, 40 * mm, 12 * mm, 64 * mm, 46 * mm], repeatRows=1)
    cat_tbl.setStyle(_booktabs_style([("VALIGN", (0, 0), (-1, -1), "MIDDLE")]))
    story.append(cat_tbl)

    # =========================================================================
    # 3. RODADA 1 + RODADA 2 EM PAISAGEM
    # =========================================================================
    story.append(NextPageTemplate("Landscape"))
    story.append(PageBreak())

    story.append(Paragraph("3. Execução Rodada 1 — Entrada Inicial E1 (Original vs. Mutantes)", st_h1))
    story.append(HRFlowable(width="100%", thickness=0.7, color=RULE_DARK, spaceAfter=5))
    story.append(Paragraph(
        f"<b>Dado de entrada inicial (E1):</b> <font face='Consolas' size='9'>{_esc(data['entradas']['E1']['descricao'])}</font> "
        f"(argumentos CLI: <font face='Consolas' size='9'>{' '.join(data['entradas']['E1']['args'])}</font>). "
        "Executado inicialmente no programa original e depois em todos os 8 mutantes:",
        st_body,
    ))

    r1_data = [[
        Paragraph("<b>Mutante</b>", st_th_c),
        Paragraph("<b>Operador Aplicado</b>", st_th),
        Paragraph("<b>Entrada</b>", st_th),
        Paragraph("<b>Saída no Original</b>", st_th),
        Paragraph("<b>Saída no Mutante</b>", st_th),
        Paragraph("<b>Status</b>", st_th_c),
    ]]
    r1_alive_rows = []
    for idx, r in enumerate(rodada_1, start=1):
        m_info = mut_by_id[r["mut_id"]]
        is_alive = r["status"] == "VIVO"
        if is_alive:
            r1_alive_rows.append(idx)
        st_cell = st_td_alive if is_alive else st_td_killed
        r1_data.append([
            Paragraph(r["mut_id"], st_td_mono_c),
            Paragraph(f"{_esc(m_info['categoria'])} ({_esc(m_info['operador'])})", st_td),
            Paragraph(_esc(r["entrada"]), st_td_mono),
            Paragraph(_esc(r["saida_original"]), st_td_mono),
            Paragraph(_esc(r["saida_mutante"]), st_td_mono),
            Paragraph(r["status"], st_cell),
        ])

    # 273 mm úteis
    r1_cmds = [
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("TOPPADDING", (0, 0), (-1, -1), 4),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
    ]
    for row_idx in r1_alive_rows:
        r1_cmds.append(("BACKGROUND", (0, row_idx), (-1, row_idx), WARN_ROW_BG))
        r1_cmds.append(("BACKGROUND", (5, row_idx), (5, row_idx), WARN_BADGE_BG))

    r1_tbl = Table(r1_data, colWidths=[18 * mm, 64 * mm, 62 * mm, 49 * mm, 56 * mm, 24 * mm], repeatRows=1)
    r1_tbl.setStyle(_booktabs_style(r1_cmds))
    story.append(r1_tbl)
    story.append(Spacer(1, 6 * mm))

    story.append(Paragraph("4. Execução Rodada 2 — Troca de Entradas para os Mutantes Sobreviventes (M1 e M2)", st_h1))
    story.append(HRFlowable(width="100%", thickness=0.7, color=RULE_DARK, spaceAfter=5))
    story.append(Paragraph(
        "Como <b>M1</b> e <b>M2</b> sobreviveram à entrada E1, foram criadas novas entradas específicas "
        "(<font face='Consolas' size='9'>E2</font> com valor-limite exato 60 para testar <font face='Consolas' size='9'>&gt;= 60</font> vs <font face='Consolas' size='9'>&gt; 60</font>, "
        "e <font face='Consolas' size='9'>E3</font> com valor intermediário 45 para diferenciar <font face='Consolas' size='9'>&amp;&amp;</font> de <font face='Consolas' size='9'>||</font>), "
        "executadas primeiro no programa original e depois em cada mutante:",
        st_body,
    ))

    r2_data = [[
        Paragraph("<b>Mutante</b>", st_th_c),
        Paragraph("<b>Motivo da Sobrevivência em E1</b>", st_th),
        Paragraph("<b>Nova Entrada</b>", st_th),
        Paragraph("<b>Saída no Original</b>", st_th),
        Paragraph("<b>Saída no Mutante</b>", st_th),
        Paragraph("<b>Status</b>", st_th_c),
    ]]
    reasons = {
        "M1": "E1 não possuía nenhum chamado com tempo exatamente igual a 60.",
        "M2": "Em E1, todos os valores > 30 também eram >= 60 (nenhum entre 31 e 59).",
    }
    for r in rodada_2:
        st_cell = st_td_killed if r["status"] == "MORTO" else st_td_alive
        r2_data.append([
            Paragraph(r["mut_id"], st_td_mono_c),
            Paragraph(reasons[r["mut_id"]], st_td),
            Paragraph(f"{r['entrada_id']}: {_esc(r['entrada'])}", st_td_mono),
            Paragraph(_esc(r["saida_original"]), st_td_mono),
            Paragraph(_esc(r["saida_mutante"]), st_td_mono),
            Paragraph(r["status"], st_cell),
        ])

    r2_tbl = Table(r2_data, colWidths=[18 * mm, 64 * mm, 62 * mm, 49 * mm, 56 * mm, 24 * mm], repeatRows=1)
    r2_tbl.setStyle(_booktabs_style([("VALIGN", (0, 0), (-1, -1), "MIDDLE"), ("TOPPADDING", (0, 0), (-1, -1), 4.5), ("BOTTOMPADDING", (0, 0), (-1, -1), 4.5)]))
    story.append(r2_tbl)

    # =========================================================================
    # 5. RESUMO FINAL E ESCORE DE MUTAÇÃO
    # =========================================================================
    story.append(NextPageTemplate("Portrait"))
    story.append(PageBreak())

    story.append(Paragraph("5. Resumo Final e Escore de Mutação", st_h1))
    story.append(HRFlowable(width="100%", thickness=0.7, color=RULE_DARK, spaceAfter=6))

    sum_rows = [
        [
            Paragraph("<b>Etapa de Execução</b>", st_th),
            Paragraph("<b>Mutantes Gerados</b>", st_th_c),
            Paragraph("<b>Mortos</b>", st_th_c),
            Paragraph("<b>Vivos</b>", st_th_c),
            Paragraph("<b>Escore de Mutação</b>", st_th_c),
        ],
        [
            Paragraph("Rodada 1 — Apenas Entrada Inicial (E1)", st_td_b),
            Paragraph(str(resumo["total_mutantes"]), st_td_c),
            Paragraph(str(resumo["mortos_rodada_1"]), st_td_c),
            Paragraph(str(resumo["vivos_rodada_1"]), st_td_alive),
            Paragraph(f"{resumo['escore_rodada_1_pct']:.1f}%", st_td_c),
        ],
        [
            Paragraph("<b>Consolidado Final — Entradas E1 + E2 + E3</b>", st_td_b),
            Paragraph(f"<b>{resumo['total_mutantes']}</b>", st_td_c),
            Paragraph(f"<b>{resumo['mortos_final']}</b>", st_td_killed),
            Paragraph(f"<b>{resumo['vivos_final']}</b>", st_td_c),
            Paragraph(f"<b>{resumo['escore_final_pct']:.1f}%</b>", st_td_killed),
        ],
    ]
    sum_tbl = Table(sum_rows, colWidths=[72 * mm, 28 * mm, 22 * mm, 20 * mm, 32 * mm])
    sum_tbl.setStyle(_booktabs_style([
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("LINEABOVE", (0, -1), (-1, -1), 0.75, RULE_DARK),
        ("BACKGROUND", (0, -1), (-1, -1), HEADER_BG),
        ("TOPPADDING", (0, 0), (-1, -1), 5),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
    ]))
    story.append(sum_tbl)
    story.append(Spacer(1, 6 * mm))

    story.append(Paragraph("5.1 Conclusões da Análise de Mutação", st_h2))
    conclusions = [
        "• <b>Detecção de fraqueza nos testes iniciais:</b> A entrada <font face='Consolas' size='9'>E1</font> (<font face='Consolas' size='9'>[10, 20, 70, 0, 80]</font>) parecia abrangente por conter positivos pequenos, altos e um zero, mas atingiu apenas <b>75,0%</b> de escore de mutação porque não cobriu o limite exato <font face='Consolas' size='9'>60</font> (deixando <b>M1</b> vivo) nem a região intermediária <font face='Consolas' size='9'>30 &lt; x &lt; 60</font> (deixando <b>M2</b> vivo).",
        "• <b>Efetividade do refinamento (E2 e E3):</b> Ao trocar os valores de entrada para <font face='Consolas' size='9'>E2</font> (<font face='Consolas' size='9'>[10, 60]</font>) e <font face='Consolas' size='9'>E3</font> (<font face='Consolas' size='9'>[45]</font>), executando sempre o programa original antes de cada mutante, ambos os sobreviventes produziram resultados divergentes do oráculo e foram mortos, elevando o <b>Escore de Mutação para 100,0%</b> (8/8 mortos, nenhum mutante equivalente).",
        "• <b>Comportamento do mutante de controle de laço (M6):</b> A mutação <font face='Consolas' size='9'>i++ → i--</font> causou decremento indefinido de índice no vetor em C, encerrando o processo de forma anormal (<font face='Consolas' size='9'>exit=3</font>), sendo corretamente detectada como mutante morto.",
    ]
    for c in conclusions:
        story.append(Paragraph(c, st_bullet))

    doc.build(story)
    print(f"PDF Mutação C gerado com sucesso: {OUTPUT_PDF} ({OUTPUT_PDF.stat().st_size} bytes)")


if __name__ == "__main__":
    build_pdf()
