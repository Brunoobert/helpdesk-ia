"""
Gerador do PDF do Plano de Teste Funcional (UA2 - Teste de Software).
Estilo acadêmico/técnico clássico (ABNT / LaTeX booktabs): tipografia Times New Roman
para texto, Arial para tabelas e Consolas para identificadores/códigos, sem caixas
azuis saturadas.

Lê os resultados reais de execução em `docs/resultados_ua2.json` e gera
`docs/plano_teste_ua2.pdf`.
"""

from __future__ import annotations

import json
import re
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
    Spacer,
    Table,
    TableStyle,
)

ROOT = Path(__file__).resolve().parent.parent
RESULTS_JSON = ROOT / "docs" / "resultados_ua2.json"
OUTPUT_PDF = ROOT / "docs" / "plano_teste_ua2.pdf"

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

# Paleta monocromática acadêmica + destaque funcional apenas em ERRO/OK
INK = colors.HexColor("#111111")
INK_MUTED = colors.HexColor("#555555")
RULE_DARK = colors.HexColor("#1F1F1F")
RULE_LIGHT = colors.HexColor("#D4D4D8")
HEADER_BG = colors.HexColor("#F2F2F2")
OK_GREEN = colors.HexColor("#166534")
ERR_RED = colors.HexColor("#991B1B")
ERR_BADGE_BG = colors.HexColor("#FEE2E2")
ERR_ROW_BG = colors.HexColor("#FDF2F2")


def _abbreviate_obtido(item: dict) -> str:
    """Abrevia a saída obtida preservando o status HTTP real e trecho curto sem strings longas."""
    raw = item["obtido"]
    ct_id = item["id"]
    variavel = item["variavel"]

    m = re.match(r"^(HTTP \d+)\s*\((.*)\)$", raw)
    if not m:
        return raw[:80]
    http_code, body = m.group(1), m.group(2)

    if http_code == "HTTP 200":
        if "FeedbackInput" in variavel:
            return "HTTP 200 (feedback_recorded)"
        if ct_id == "CT6":
            return "HTTP 200 (aceitou ticket_id vazio)"
        if ct_id == "CT7":
            return "HTTP 200 (aceitou ticket_id com 101 chars)"
        if ct_id == "CT12":
            return "HTTP 200 (aceitou text vazio)"
        if ct_id == "CT13":
            return "HTTP 200 (aceitou text só com espaços)"
        if ct_id == "CT25":
            return "HTTP 200 (fallback ao provider padrão)"
        if ct_id == "CT29":
            return "HTTP 200 (aceitou llm_model vazio)"
        if ct_id == "CT3":
            return "HTTP 200 (ticket_id 100 chars aceito)"
        return "HTTP 200 (chamado aceito/classificado)"

    if http_code == "HTTP 401":
        return "HTTP 401 (X-API-Key ausente ou invalida)"

    if http_code == "HTTP 500":
        return "HTTP 500 (Erro interno: LLM_PROVIDER nao suportado: openai)"

    if http_code == "HTTP 422":
        if "Field required" in body:
            return "HTTP 422 (Field required)"
        if "Input should be a valid string" in body:
            return "HTTP 422 (Input should be a valid string)"
        if "literal_error" in body:
            return "HTTP 422 (Literal inválido: email/webhook/manual)"
        if "string_too_short" in body:
            return "HTTP 422 (String < 1 caractere)"
        if "string_too_long" in body:
            if "2000" in body:
                return "HTTP 422 (String > 2000 caracteres)"
            return "HTTP 422 (String > 100 caracteres)"
        if "bool_type" in body or "bool_parsing" in body:
            return "HTTP 422 (Input should be a valid boolean)"
        if "Categoria inválida" in body:
            return "HTTP 422 (Categoria inválida na taxonomia)"
        return f"HTTP 422 ({body[:55]}...)" if len(body) > 55 else f"HTTP 422 ({body})"

    return f"{http_code} ({body[:60]})"


def _esc(text: str) -> str:
    return (
        text.replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
    )


def _draw_header_footer(canvas, doc, is_cover: bool = False):
    canvas.saveState()
    page_w, page_h = canvas._pagesize
    if not is_cover:
        margin = 12 * mm if page_w > page_h else 18 * mm
        canvas.setFont("Arial", 7.5)
        canvas.setFillColor(INK_MUTED)
        canvas.drawString(margin, page_h - 10 * mm, "Teste de Software (UA2) — Plano de Teste Funcional | Help Desk IA")
        canvas.drawRightString(page_w - margin, page_h - 10 * mm, "Bruno E. Bertoldo (202304388) | Kelvin B. S. Castilho (202304405)")
        canvas.setStrokeColor(RULE_LIGHT)
        canvas.setLineWidth(0.4)
        canvas.line(margin, page_h - 12 * mm, page_w - margin, page_h - 12 * mm)
        canvas.line(margin, 12 * mm, page_w - margin, 12 * mm)
        canvas.drawString(margin, 8 * mm, "Execução automatizada real via pytest + FastAPI TestClient")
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
    with open(RESULTS_JSON, "r", encoding="utf-8") as f:
        results: list[dict] = json.load(f)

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
        title="Plano de Teste Funcional UA2 - Help Desk IA",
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

    base_styles = getSampleStyleSheet()
    st_cover_inst = ParagraphStyle("CoverInst", parent=base_styles["Normal"], fontName="Arial-Bold", fontSize=10, leading=14, textColor=INK, alignment=TA_CENTER, spaceAfter=4)
    st_cover_sub_inst = ParagraphStyle("CoverSubInst", parent=base_styles["Normal"], fontName="Arial", fontSize=9.5, leading=13, textColor=INK_MUTED, alignment=TA_CENTER)
    st_cover_authors = ParagraphStyle("CoverAuthors", parent=base_styles["Normal"], fontName="Times", fontSize=11.5, leading=16, textColor=INK, alignment=TA_CENTER)
    st_cover_title = ParagraphStyle("CoverTitle", parent=base_styles["Normal"], fontName="Times-Bold", fontSize=20, leading=25, textColor=INK, alignment=TA_CENTER, spaceAfter=6)
    st_cover_subtitle = ParagraphStyle("CoverSub", parent=base_styles["Normal"], fontName="Times-Italic", fontSize=12, leading=16, textColor=INK_MUTED, alignment=TA_CENTER)
    st_cover_meta = ParagraphStyle("CoverMeta", parent=base_styles["Normal"], fontName="Times", fontSize=10, leading=14.5, textColor=INK, alignment=TA_LEFT, leftIndent=6, spaceAfter=2)
    st_cover_date = ParagraphStyle("CoverDate", parent=base_styles["Normal"], fontName="Times", fontSize=11, textColor=INK, alignment=TA_CENTER)

    st_h1 = ParagraphStyle("H1", parent=base_styles["Normal"], fontName="Arial-Bold", fontSize=12, leading=16, textColor=INK, spaceBefore=6, spaceAfter=3)
    st_h2 = ParagraphStyle("H2", parent=base_styles["Normal"], fontName="Arial-Bold", fontSize=10, leading=13.5, textColor=INK, spaceBefore=7, spaceAfter=3)
    st_body = ParagraphStyle("Body", parent=base_styles["Normal"], fontName="Times", fontSize=10, leading=13.8, textColor=INK, alignment=TA_JUSTIFY, spaceAfter=5)
    st_bullet = ParagraphStyle("Bullet", parent=st_body, leftIndent=14, firstLineIndent=-9, spaceAfter=3.5)

    st_th = ParagraphStyle("TH", parent=base_styles["Normal"], fontName="Arial-Bold", fontSize=7.8, leading=9.5, textColor=INK, alignment=TA_LEFT)
    st_th_center = ParagraphStyle("THCenter", parent=st_th, alignment=TA_CENTER)
    st_td = ParagraphStyle("TD", parent=base_styles["Normal"], fontName="Arial", fontSize=7.4, leading=9.5, textColor=INK, alignment=TA_LEFT)
    st_td_bold = ParagraphStyle("TDBold", parent=st_td, fontName="Arial-Bold")
    st_td_mono = ParagraphStyle("TDMono", parent=base_styles["Normal"], fontName="Consolas", fontSize=7.2, leading=9.2, textColor=INK, alignment=TA_CENTER)
    st_td_center = ParagraphStyle("TDCenter", parent=st_td, alignment=TA_CENTER)
    st_td_ok = ParagraphStyle("TDOk", parent=st_td_bold, textColor=OK_GREEN, alignment=TA_CENTER)
    st_td_err = ParagraphStyle("TDErr", parent=st_td_bold, textColor=ERR_RED, alignment=TA_CENTER)

    story = []

    total_cts = len(results)
    total_ok = sum(1 for r in results if r["status"] == "OK")
    total_err = sum(1 for r in results if r["status"] == "ERRO")
    pct_ok = (total_ok / total_cts * 100) if total_cts else 0.0
    pct_err = (total_err / total_cts * 100) if total_cts else 0.0

    # =========================================================================
    # 1. CAPA / IDENTIFICAÇÃO (Estilo acadêmico clássico, sem caixas coloridas)
    # =========================================================================
    story.append(Spacer(1, 8 * mm))
    story.append(Paragraph("DISCIPLINA DE TESTE DE SOFTWARE", st_cover_inst))
    story.append(Paragraph("Unidade de Aprendizagem 2 (UA2) — Atividade Prática", st_cover_sub_inst))
    story.append(Spacer(1, 22 * mm))

    story.append(Paragraph(
        "Bruno Evangelista Bertoldo — Matrícula: 202304388<br/>"
        "Kelvin Bruno de Souza Castilho — Matrícula: 202304405",
        st_cover_authors,
    ))
    story.append(Spacer(1, 30 * mm))

    story.append(HRFlowable(width="100%", thickness=1.0, color=RULE_DARK, spaceAfter=10))
    story.append(Paragraph("PLANO DE TESTE FUNCIONAL (CAIXA-PRETA)", st_cover_title))
    story.append(Paragraph(
        "Classes de Equivalência e Análise de Valor-Limite aplicados à API do sistema Help Desk IA",
        st_cover_subtitle,
    ))
    story.append(HRFlowable(width="100%", thickness=0.6, color=RULE_DARK, spaceBefore=10, spaceAfter=22))

    meta_rows = [[
        Paragraph(
            "<b>Sistema testado:</b> Help Desk IA (API REST em Python — FastAPI, Pydantic v2 e SQLAlchemy)<br/>"
            "<b>Escopo funcional:</b> Validação de entrada dos endpoints <font face='Consolas' size='9'>POST /classify</font> e <font face='Consolas' size='9'>POST /feedback</font><br/>"
            "<b>Técnicas aplicadas:</b> Particionamento em Classes de Equivalência e Análise de Valor-Limite<br/>"
            "<b>Ambiente de execução:</b> <font face='Consolas' size='9'>pytest 8.1.1</font>, <font face='Consolas' size='9'>FastAPI TestClient</font>, <font face='Consolas' size='9'>monkeypatch</font> e SQLite em memória<br/>"
            "<b>Data da execução:</b> 15/11/2026 &nbsp;|&nbsp; <b>Branch:</b> <font face='Consolas' size='9'>feature/trabalho-faculdade</font><br/>"
            f"<b>Síntese dos resultados:</b> {total_cts} Casos de Teste executados — "
            f"<b>{total_ok} OK ({pct_ok:.1f}%)</b> e <b>{total_err} ERRO ({pct_err:.1f}%)</b>",
            st_cover_meta,
        )
    ]]
    meta_tbl = Table(meta_rows, colWidths=[166 * mm])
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
    # 2. ESCOPO E LIMITAÇÕES + DESCRIÇÃO DO SISTEMA
    # =========================================================================
    story.append(Paragraph("1. Descrição do Sistema, Escopo e Limitações", st_h1))
    story.append(HRFlowable(width="100%", thickness=0.7, color=RULE_DARK, spaceAfter=6))
    story.append(Paragraph(
        "O <b>Help Desk IA</b> é um serviço backend desenvolvido em Python com FastAPI e Pydantic v2 para triagem "
        "automática de chamados de suporte de TI. O fluxo principal recebe dados de um chamado via "
        "<font face='Consolas' size='9'>POST /classify</font> (schema <i>TicketInput</i> e header de autenticação "
        "<font face='Consolas' size='9'>X-API-Key</font>), classifica categoria e urgência com apoio de LLM e RAG "
        "e persiste o registro na tabela <font face='Consolas' size='9'>ticket_logs</font>. Em seguida, o operador "
        "humano avalia se a classificação foi correta através do endpoint <font face='Consolas' size='9'>POST /feedback</font> "
        "(schema <i>FeedbackInput</i>).",
        st_body,
    ))

    story.append(Paragraph("1.1 Escopo e Condições de Isolamento", st_h2))
    bullets_scope = [
        "• <b>Foco exclusivo na entrada da API (Caixa-Preta):</b> os testes verificam apenas a validação de contrato, tipos, obrigatoriedade, autenticação de borda e faixas/limites dos dados recebidos pelos endpoints <font face='Consolas' size='9'>POST /classify</font> e <font face='Consolas' size='9'>POST /feedback</font>.",
        "• <b>Isolamento de dependências externas:</b> as chamadas ao LLM (<font face='Consolas' size='9'>_invoke_llm</font>, <font face='Consolas' size='9'>ChatGroq</font>, <font face='Consolas' size='9'>ChatGoogleGenerativeAI</font>, <font face='Consolas' size='9'>ChatOllama</font>), a busca vetorial no Qdrant (<font face='Consolas' size='9'>search_knowledge_base</font>) e o cliente de observabilidade Langfuse (<font face='Consolas' size='9'>get_langfuse</font>) foram isolados via <font face='Consolas' size='9'>monkeypatch</font> para evitar consumo de cotas e dependência de rede. Como o LLM foi mockado, os CT21 a CT23 comprovam apenas a aceitação do valor do campo <i>llm_provider</i>, não o funcionamento de cada provider.",
        "• <b>Banco de dados em memória:</b> utilizou-se SQLite em memória com <font face='Consolas' size='9'>StaticPool</font> substituindo <font face='Consolas' size='9'>get_db</font>. Para os casos válidos de <font face='Consolas' size='9'>POST /feedback</font>, o chamado correspondente foi pré-cadastrado no banco antes da requisição para isolar a validação de entrada do erro 404.",
        "• <b>Captura fiel de falhas internas (HTTP 500):</b> o cliente de testes foi instanciado com <font face='Consolas' size='9'>TestClient(app, raise_server_exceptions=False)</font> para capturar respostas HTTP 500 como saída real obtida, sem interromper a execução por exceção.",
        "• <b>Integridade do experimento:</b> nenhuma linha do código de produção foi alterada, nem as saídas esperadas foram ajustadas após a execução. Falhas reais (<i>ERRO</i>) foram mantidas integralmente no relatório.",
        "• <b>Execução oficial:</b> comando <font face='Consolas' size='8.5'>.venv\\Scripts\\python.exe -m pytest tests/test_ua2_funcional.py -v</font> executado em 15/11/2026, com saída gravada automaticamente em <font face='Consolas' size='9'>docs/resultados_ua2.json</font>.",
    ]
    for b in bullets_scope:
        story.append(Paragraph(b, st_bullet))

    story.append(Spacer(1, 3 * mm))

    # =========================================================================
    # 3. DESCRIÇÃO DAS 10 VARIÁVEIS
    # =========================================================================
    story.append(Paragraph("2. Descrição das 10 Variáveis Selecionadas", st_h1))
    story.append(HRFlowable(width="100%", thickness=0.7, color=RULE_DARK, spaceAfter=6))
    story.append(Paragraph(
        "As 10 variáveis abrangem os campos de criação/classificação de chamado (<i>TicketInput</i> e header de "
        "autenticação no <font face='Consolas' size='9'>POST /classify</font>) e os campos de avaliação humana "
        "(<i>FeedbackInput</i> no <font face='Consolas' size='9'>POST /feedback</font>):",
        st_body,
    ))

    vars_rows = [
        [
            Paragraph("<b>#</b>", st_th_center),
            Paragraph("<b>Variável (Endpoint / Schema)</b>", st_th),
            Paragraph("<b>Tipo</b>", st_th_center),
            Paragraph("<b>Obrig.</b>", st_th_center),
            Paragraph("<b>Tamanho / Faixa</b>", st_th),
            Paragraph("<b>Formato / Valores Permitidos</b>", st_th),
        ],
        ["1", "ticket_id\n(POST /classify — TicketInput)", "str", "Sim", "1 a 100 chars (regra banco/spec: String(100))", "Texto identificador não vazio (ex.: \"TKT-001\"). Nota: TicketInput sem Field explícito."],
        ["2", "text\n(POST /classify — TicketInput)", "str", "Sim", ">= 1 char (descrição não vazia)", "Texto livre com o relato do chamado. Nota: regra de só espaços adotada pelo testador."],
        ["3", "source\n(POST /classify — TicketInput)", "str (Enum)", "Sim", "Valor exato", "Literal[\"email\", \"webhook\", \"manual\"]."],
        ["4", "llm_provider\n(POST /classify — TicketInput)", "str | null", "Não", "Opcional (padrão None)", "Spec prevê \"gemini\", \"groq\" ou \"ollama\"."],
        ["5", "llm_model\n(POST /classify — TicketInput)", "str | null", "Não", ">= 1 char se informado (regra testador)", "Nome do modelo dentro do provider (ex.: \"gemini-2.5-flash\")."],
        ["6", "X-API-Key\n(POST /classify — Header HTTP)", "str", "Sim", ">= 1 char (chave exata)", "Deve coincidir com API_AUTH_KEY (comparação em tempo constante; 401 se ausente/inválida)."],
        ["7", "ticket_id\n(POST /feedback — FeedbackInput)", "str", "Sim", "1 a 100 chars (Field min=1, max=100)", "Identificador existente em ticket_logs para status 200."],
        ["8", "correct\n(POST /feedback — FeedbackInput)", "bool", "Sim", "Domínio binário", "true ou false."],
        ["9", "correct_category\n(POST /feedback — FeedbackInput)", "str | null", "Não", "Opcional (padrão None)", "Uma das 21 categorias válidas de config/categorias.yml (validador check_correct_category)."],
        ["10", "notes\n(POST /feedback — FeedbackInput)", "str | null", "Não", "0 a 2000 chars (Field max=2000)", "Observações opcionais do operador humano."],
    ]
    vars_table_data = [vars_rows[0]]
    for r in vars_rows[1:]:
        vars_table_data.append([
            Paragraph(r[0], st_td_center),
            Paragraph(_esc(r[1]).replace("\n", "<br/>"), st_td_bold),
            Paragraph(_esc(r[2]), st_td_center),
            Paragraph(_esc(r[3]), st_td_center),
            Paragraph(_esc(r[4]), st_td),
            Paragraph(_esc(r[5]), st_td),
        ])
    vars_tbl = Table(vars_table_data, colWidths=[8 * mm, 44 * mm, 18 * mm, 13 * mm, 38 * mm, 53 * mm], repeatRows=1)
    vars_tbl.setStyle(_booktabs_style())
    story.append(vars_tbl)
    story.append(PageBreak())

    # =========================================================================
    # 4. CLASSES DE EQUIVALÊNCIA E VALORES-LIMITE POR VARIÁVEL
    # =========================================================================
    story.append(Paragraph("3. Classes de Equivalência e Valores-Limite por Variável", st_h1))
    story.append(HRFlowable(width="100%", thickness=0.7, color=RULE_DARK, spaceAfter=6))
    story.append(Paragraph(
        "Para cada variável foram particionadas classes válidas (esperado HTTP 200) e classes inválidas "
        "(esperado HTTP 422, ou HTTP 401 para falha de autenticação), complementadas pelos valores-limite aplicáveis:",
        st_body,
    ))

    ce_rows = [
        [
            Paragraph("<b>Variável</b>", st_th),
            Paragraph("<b>Classes Válidas</b>", st_th),
            Paragraph("<b>Classes Inválidas</b>", st_th),
            Paragraph("<b>Valores-Limite (VL)</b>", st_th),
        ],
        ["1. TicketInput.ticket_id", "CE1-V1: string 1..100 chars (HTTP 200)", "CE1-I1: ausente (422)\nCE1-I2: tipo int (422)\nCE1-I3: \"\" 0 chars (422)\nCE1-I4: >100 chars (422)", "0 chars (422), 1 char (200), 100 chars (200), 101 chars (422)"],
        ["2. TicketInput.text", "CE2-V1: texto >= 1 char (HTTP 200)", "CE2-I1: ausente (422)\nCE2-I2: tipo int (422)\nCE2-I3: \"\" 0 chars (422)\nCE2-I4: \"   \" espaços (422)*", "0 chars (422), 1 char (200)"],
        ["3. TicketInput.source", "CE3-V1: \"email\" (200)\nCE3-V2: \"webhook\" (200)\nCE3-V3: \"manual\" (200)", "CE3-I1: fora do enum \"teams\" (422)\nCE3-I2: ausente (422)\nCE3-I3: null (422)", "Não aplicável (domínio discreto de 3 valores)"],
        ["4. TicketInput.llm_provider", "CE4-V1: omitido/null (200)\nCE4-V2: \"gemini\", \"groq\", \"ollama\" (200)", "CE4-I1: \"openai\" não suportado (422)\nCE4-I2: \"\" vazia (422)\nCE4-I3: tipo int (422)", "Não aplicável (domínio discreto opcional)"],
        ["5. TicketInput.llm_model", "CE5-V1: null/omitido (200)\nCE5-V2: string não vazia (200)", "CE5-I1: \"\" 0 chars (422)*\nCE5-I2: tipo int (422)", "0 chars (422)*, >= 1 char (200)"],
        ["6. X-API-Key (Header)", "CE6-V1: igual a API_AUTH_KEY (200)", "CE6-I1: header ausente (401)\nCE6-I2: \"\" vazio (401)\nCE6-I3: chave incorreta (401)", "Não aplicável (comparação exata de token)"],
        ["7. FeedbackInput.ticket_id", "CE7-V1: string 1..100 chars existente (200)", "CE7-I1: ausente (422)\nCE7-I2: tipo int (422)\nCE7-I3: \"\" 0 chars (422)\nCE7-I4: >100 chars (422)", "0 chars (422), 1 char (200), 100 chars (200), 101 chars (422)"],
        ["8. FeedbackInput.correct", "CE8-V1: true (200)\nCE8-V2: false (200)", "CE8-I1: ausente (422)\nCE8-I2: null (422)\nCE8-I3: \"talvez\" str (422)", "Não aplicável (booleano binário)"],
        ["9. FeedbackInput.correct_category", "CE9-V1: null/omitido (200)\nCE9-V2: categoria YAML válida (200)", "CE9-I1: fora da taxonomia (422)\nCE9-I2: \"\" vazia (422)\nCE9-I3: tipo int (422)", "Não aplicável (lista fechada do YAML)"],
        ["10. FeedbackInput.notes", "CE10-V1: null/omitido (200)\nCE10-V2: string 0..2000 chars (200)", "CE10-I1: >2000 chars (422)\nCE10-I2: tipo int (422)", "0 chars (200), 2000 chars (200), 2001 chars (422)"],
    ]
    ce_table_data = [ce_rows[0]]
    for r in ce_rows[1:]:
        ce_table_data.append([
            Paragraph(_esc(r[0]), st_td_bold),
            Paragraph(_esc(r[1]).replace("\n", "<br/>"), st_td),
            Paragraph(_esc(r[2]).replace("\n", "<br/>"), st_td),
            Paragraph(_esc(r[3]), st_td),
        ])
    ce_tbl = Table(ce_table_data, colWidths=[44 * mm, 41 * mm, 48 * mm, 41 * mm], repeatRows=1)
    ce_tbl.setStyle(_booktabs_style())
    story.append(ce_tbl)
    story.append(Spacer(1, 3 * mm))
    story.append(Paragraph(
        "* Nota: CE2-I4 (<i>text=\"   \"</i>) e CE5-I1 (<i>llm_model=\"\"</i>) correspondem a regras adotadas pelo testador (não constam na especificação original).",
        st_td,
    ))

    # =========================================================================
    # 5. TABELA DOS 57 CASOS DE TESTE (PAISAGEM)
    # =========================================================================
    story.append(NextPageTemplate("Landscape"))
    story.append(PageBreak())

    story.append(Paragraph("4. Matriz de Casos de Teste Executados (CT1 a CT57)", st_h1))
    story.append(HRFlowable(width="100%", thickness=0.7, color=RULE_DARK, spaceAfter=5))
    story.append(Paragraph(
        "Resultados lidos diretamente de <font face='Consolas' size='9'>docs/resultados_ua2.json</font> após execução real. Linhas destacadas em vermelho indicam divergência entre saída esperada e saída obtida (<b>ERRO</b>).",
        st_body,
    ))

    ct_header = [
        Paragraph("<b>CT</b>", st_th_center),
        Paragraph("<b>Variável</b>", st_th),
        Paragraph("<b>Classe</b>", st_th),
        Paragraph("<b>Entrada</b>", st_th),
        Paragraph("<b>Saída esperada</b>", st_th_center),
        Paragraph("<b>Saída obtida</b>", st_th),
        Paragraph("<b>Status</b>", st_th_center),
        Paragraph("<b>Observação</b>", st_th),
    ]
    ct_data = [ct_header]
    err_row_indices = []

    for idx, item in enumerate(results, start=1):
        is_err = item["status"] == "ERRO"
        if is_err:
            err_row_indices.append(idx)

        status_style = st_td_err if is_err else st_td_ok
        obs_text = item.get("observacao") or "-"
        obtido_abbr = _abbreviate_obtido(item)

        ct_data.append([
            Paragraph(_esc(item["id"]), st_td_mono),
            Paragraph(_esc(item["variavel"]), st_td),
            Paragraph(_esc(item["classe"]), st_td),
            Paragraph(_esc(item["entrada"]), st_td),
            Paragraph(_esc(item["esperado"]), st_td_mono),
            Paragraph(_esc(obtido_abbr), st_td),
            Paragraph(_esc(item["status"]), status_style),
            Paragraph(_esc(obs_text), st_td),
        ])

    # A4 Paisagem com margens 12mm => 297 - 24 = 273 mm
    ct_col_widths = [12 * mm, 43 * mm, 29 * mm, 43 * mm, 20 * mm, 51 * mm, 15 * mm, 60 * mm]
    ct_tbl = Table(ct_data, colWidths=ct_col_widths, repeatRows=1)

    extra_ct_cmds = [
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("TOPPADDING", (0, 0), (-1, -1), 3.2),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 3.2),
    ]
    for row_idx in err_row_indices:
        extra_ct_cmds.append(("BACKGROUND", (0, row_idx), (-1, row_idx), ERR_ROW_BG))
        extra_ct_cmds.append(("BACKGROUND", (6, row_idx), (6, row_idx), ERR_BADGE_BG))

    ct_tbl.setStyle(_booktabs_style(extra_ct_cmds))
    story.append(ct_tbl)

    # =========================================================================
    # 6. RESUMO FINAL + 7. ANÁLISE DOS ERROS ENCONTRADOS
    # =========================================================================
    story.append(NextPageTemplate("Portrait"))
    story.append(PageBreak())

    story.append(Paragraph("5. Resumo Quantitativo da Execução", st_h1))
    story.append(HRFlowable(width="100%", thickness=0.7, color=RULE_DARK, spaceAfter=6))

    classify_cts = [r for r in results if "TicketInput" in r["variavel"] or "X-API-Key" in r["variavel"]]
    feedback_cts = [r for r in results if "FeedbackInput" in r["variavel"]]

    summary_rows = [
        [
            Paragraph("<b>Escopo / Grupo</b>", st_th),
            Paragraph("<b>Total de CTs</b>", st_th_center),
            Paragraph("<b>OK</b>", st_th_center),
            Paragraph("<b>ERRO</b>", st_th_center),
            Paragraph("<b>Taxa de Conformidade</b>", st_th_center),
        ],
        [
            Paragraph("POST /classify (Variáveis 1 a 6)", st_td_bold),
            Paragraph(str(len(classify_cts)), st_td_center),
            Paragraph(str(sum(1 for r in classify_cts if r["status"] == "OK")), st_td_ok),
            Paragraph(str(sum(1 for r in classify_cts if r["status"] == "ERRO")), st_td_err),
            Paragraph(f"{sum(1 for r in classify_cts if r['status'] == 'OK') / len(classify_cts) * 100:.1f}%", st_td_center),
        ],
        [
            Paragraph("POST /feedback (Variáveis 7 a 10)", st_td_bold),
            Paragraph(str(len(feedback_cts)), st_td_center),
            Paragraph(str(sum(1 for r in feedback_cts if r["status"] == "OK")), st_td_ok),
            Paragraph(str(sum(1 for r in feedback_cts if r["status"] == "ERRO")), st_td_center),
            Paragraph(f"{sum(1 for r in feedback_cts if r['status'] == 'OK') / len(feedback_cts) * 100:.1f}%", st_td_center),
        ],
        [
            Paragraph("<b>TOTAL GERAL (10 Variáveis)</b>", st_td_bold),
            Paragraph(f"<b>{total_cts}</b>", st_td_center),
            Paragraph(f"<b>{total_ok}</b>", st_td_ok),
            Paragraph(f"<b>{total_err}</b>", st_td_err),
            Paragraph(f"<b>{pct_ok:.1f}% OK / {pct_err:.1f}% ERRO</b>", st_td_center),
        ],
    ]
    sum_tbl = Table(summary_rows, colWidths=[62 * mm, 24 * mm, 19 * mm, 19 * mm, 50 * mm])
    sum_tbl.setStyle(_booktabs_style([
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("LINEABOVE", (0, -1), (-1, -1), 0.75, RULE_DARK),
        ("BACKGROUND", (0, -1), (-1, -1), HEADER_BG),
        ("TOPPADDING", (0, 0), (-1, -1), 5),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
    ]))
    story.append(sum_tbl)
    story.append(Spacer(1, 6 * mm))

    story.append(Paragraph("6. Análise dos Erros Encontrados", st_h1))
    story.append(HRFlowable(width="100%", thickness=0.7, color=RULE_DARK, spaceAfter=6))
    story.append(Paragraph(
        "Os 7 casos classificados como <b>ERRO</b> concentraram-se exclusivamente no endpoint "
        "<font face='Consolas' size='9'>POST /classify</font> (schema <i>TicketInput</i>). O endpoint "
        "<font face='Consolas' size='9'>POST /feedback</font> (schema <i>FeedbackInput</i>) apresentou 100% de "
        "conformidade, pois já foi implementado com <font face='Consolas' size='9'>Field(min_length=1, max_length=100)</font>, "
        "<font face='Consolas' size='9'>Field(max_length=2000)</font> e validador de categoria. Abaixo está a análise "
        "técnica detalhada por categoria:",
        st_body,
    ))

    story.append(Paragraph("6.1 Divergências da regra documentada (spec / banco) — 4 ocorrências", st_h2))
    err_doc = [
        "• <b>CT6 (TicketInput.ticket_id = \"\") — Esperado: HTTP 422 | Obtido: HTTP 200:</b> Na definição de <i>TicketInput</i> (<font face='Consolas' size='9'>app/schemas.py</font>), o campo <i>ticket_id: str</i> não possui <font face='Consolas' size='9'>Field(min_length=1)</font>, aceitando string vazia em desacordo com a regra de tamanho 1..100 e gerando inconsistência com <i>FeedbackInput.ticket_id</i>, que já valida <font face='Consolas' size='9'>min_length=1</font>.",
        "• <b>CT7 (TicketInput.ticket_id com 101 chars) — Esperado: HTTP 422 | Obtido: HTTP 200:</b> O schema <i>TicketInput</i> não impõe <font face='Consolas' size='9'>max_length=100</font>, embora a coluna <i>ticket_logs.ticket_id</i> no PostgreSQL (<font face='Consolas' size='9'>app/models.py</font>) seja <font face='Consolas' size='9'>String(100)</font> — gerando risco potencial de erro de tamanho no PostgreSQL (<i>value too long</i>), não verificado nesta execução, pois o teste usou SQLite.",
        "• <b>CT12 (TicketInput.text = \"\") — Esperado: HTTP 422 | Obtido: HTTP 200:</b> O campo <i>text: str</i> não possui <font face='Consolas' size='9'>Field(min_length=1)</font>, permitindo o envio de um chamado sem descrição textual (risco potencial de chamada ao LLM sem conteúdo, não medido nesta execução).",
        "• <b>CT24 (TicketInput.llm_provider = \"openai\") — Esperado: HTTP 422 | Obtido: HTTP 500:</b> O campo <i>llm_provider</i> está tipado como <font face='Consolas' size='9'>Optional[str]</font> em vez de <font face='Consolas' size='9'>Optional[Literal[\"gemini\", \"groq\", \"ollama\"]]</font>. O Pydantic aceita <i>\"openai\"</i>, a execução chega até <font face='Consolas' size='9'>_build_llm()</font> em <font face='Consolas' size='9'>app/classifier.py</font>, levanta <i>ValueError</i> e o bloco <font face='Consolas' size='9'>except Exception</font> em <font face='Consolas' size='9'>app/main.py</font> devolve erro interno <b>HTTP 500</b> em vez de erro de validação <b>HTTP 422</b>.",
    ]
    for e in err_doc:
        story.append(Paragraph(e, st_bullet))

    story.append(Paragraph("6.2 Divergências da regra adotada pelo testador — 3 ocorrências", st_h2))
    err_tester = [
        "• <b>CT13 (TicketInput.text = \"&nbsp;&nbsp;&nbsp;\") — Esperado: HTTP 422 | Obtido: HTTP 200:</b> Regra de rigor adotada pelo testador (não consta explicitamente na spec). Como o schema atual não aplica normalização/<font face='Consolas' size='9'>strip()</font> ou validação contra texto em branco, a entrada (3 espaços) é aceita pela API.",
        "• <b>CT25 (TicketInput.llm_provider = \"\") — Esperado: HTTP 422 | Obtido: HTTP 200:</b> Classificado como divergência da regra adotada pelo testador (comportamento possivelmente intencional: string vazia <i>\"\"</i> tratada como não informado, com fallback ao provider padrão do <font face='Consolas' size='9'>.env</font> via <font face='Consolas' size='9'>if provider:</font> em <font face='Consolas' size='9'>_resolve_llm()</font>). <b>Não se trata de defeito comprovado</b>; o principal ponto de atenção é a <b>ausência de documentação</b> explícita desse comportamento de fallback na especificação. O status <i>ERRO</i> e o esperado original (HTTP 422) foram mantidos fielmente.",
        "• <b>CT29 (TicketInput.llm_model = \"\") — Esperado: HTTP 422 | Obtido: HTTP 200:</b> Regra adotada pelo testador (não consta na spec). Como <i>llm_model</i> é <font face='Consolas' size='9'>Optional[str]</font> sem <font face='Consolas' size='9'>min_length=1</font>, string vazia é aceita.",
    ]
    for e in err_tester:
        story.append(Paragraph(e, st_bullet))

    doc.build(story)
    print(f"PDF gerado com sucesso: {OUTPUT_PDF} ({OUTPUT_PDF.stat().st_size} bytes)")


if __name__ == "__main__":
    build_pdf()
