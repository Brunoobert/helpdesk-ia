"""
Plano de Teste Funcional (Caixa-Preta) — Disciplina: Teste de Software (UA2)
Técnicas aplicadas: Particionamento em Classes de Equivalência e Análise de Valor-Limite.

Regras:
- Testa exclusivamente a validação e entrada da API (FastAPI TestClient) com
  raise_server_exceptions=False para capturar respostas 500 como saída obtida.
- LLM, RAG e Langfuse são isolados via monkeypatch; banco utiliza SQLite em memória.
- Saídas esperadas são definidas previamente pelas regras do sistema (nunca ajustadas
  para forçar aprovação). Divergências reais são registradas como ERRO no JSON.
"""

from __future__ import annotations

import json
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Optional
from unittest.mock import MagicMock

import langchain_google_genai
import langchain_groq
import langchain_ollama
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

import app.classifier as clf
from app.database import Base, get_db
from app.main import app
from app.models import TicketLogModel

VALID_API_KEY = "ua2-test-api-key"
DEFAULT_CLASSIFY_PAYLOAD = {
    "ticket_id": "TKT-001",
    "text": "VPN não conecta no notebook corporativo.",
    "source": "manual",
}
DEFAULT_FEEDBACK_TICKET_ID = "FB-TKT-001"
DEFAULT_FEEDBACK_PAYLOAD = {
    "ticket_id": DEFAULT_FEEDBACK_TICKET_ID,
    "correct": True,
}
RESULTS_PATH = Path(__file__).resolve().parent.parent / "docs" / "resultados_ua2.json"

_CAPTURED_RESULTS: list[dict[str, Any]] = []


@dataclass(frozen=True)
class FunctionalCase:
    ct_id: str
    variavel: str
    classe: str
    endpoint: str
    payload: dict[str, Any]
    headers: dict[str, str]
    entrada_resumo: str
    expected_status: int
    seed_ticket_id: Optional[str] = None
    observacao: str = "-"


def _classify_payload(**overrides: Any) -> dict[str, Any]:
    data = dict(DEFAULT_CLASSIFY_PAYLOAD)
    for k, v in overrides.items():
        if v is _OMIT:
            data.pop(k, None)
        else:
            data[k] = v
    return data


def _feedback_payload(**overrides: Any) -> dict[str, Any]:
    data = dict(DEFAULT_FEEDBACK_PAYLOAD)
    for k, v in overrides.items():
        if v is _OMIT:
            data.pop(k, None)
        else:
            data[k] = v
    return data


_OMIT = object()
_AUTH_HEADERS = {"X-API-Key": VALID_API_KEY}


CASES: list[FunctionalCase] = [
    # -----------------------------------------------------------------------
    # 1. TicketInput.ticket_id (POST /classify) — regra banco/spec: obrigatório, 1..100 chars
    # -----------------------------------------------------------------------
    FunctionalCase(
        ct_id="CT1",
        variavel="1. TicketInput.ticket_id",
        classe="Válida (CE1-V1)",
        endpoint="/classify",
        payload=_classify_payload(ticket_id="TKT-001"),
        headers=_AUTH_HEADERS,
        entrada_resumo='ticket_id="TKT-001"',
        expected_status=200,
    ),
    FunctionalCase(
        ct_id="CT2",
        variavel="1. TicketInput.ticket_id",
        classe="Válida (VL)",
        endpoint="/classify",
        payload=_classify_payload(ticket_id="A"),
        headers=_AUTH_HEADERS,
        entrada_resumo='ticket_id="A" (1 char)',
        expected_status=200,
    ),
    FunctionalCase(
        ct_id="CT3",
        variavel="1. TicketInput.ticket_id",
        classe="Válida (VL)",
        endpoint="/classify",
        payload=_classify_payload(ticket_id="A" * 100),
        headers=_AUTH_HEADERS,
        entrada_resumo='ticket_id="string de 100 chars"',
        expected_status=200,
    ),
    FunctionalCase(
        ct_id="CT4",
        variavel="1. TicketInput.ticket_id",
        classe="Inválida (CE1-I1)",
        endpoint="/classify",
        payload=_classify_payload(ticket_id=_OMIT),
        headers=_AUTH_HEADERS,
        entrada_resumo="ticket_id=<ausente>",
        expected_status=422,
    ),
    FunctionalCase(
        ct_id="CT5",
        variavel="1. TicketInput.ticket_id",
        classe="Inválida (CE1-I2)",
        endpoint="/classify",
        payload=_classify_payload(ticket_id=123),
        headers=_AUTH_HEADERS,
        entrada_resumo="ticket_id=123 (int)",
        expected_status=422,
    ),
    FunctionalCase(
        ct_id="CT6",
        variavel="1. TicketInput.ticket_id",
        classe="Inválida (CE1-I3 / VL)",
        endpoint="/classify",
        payload=_classify_payload(ticket_id=""),
        headers=_AUTH_HEADERS,
        entrada_resumo='ticket_id="" (0 chars)',
        expected_status=422,
        observacao="divergência da regra documentada (spec/banco): TicketInput sem Field(min_length=1)",
    ),
    FunctionalCase(
        ct_id="CT7",
        variavel="1. TicketInput.ticket_id",
        classe="Inválida (CE1-I4 / VL)",
        endpoint="/classify",
        payload=_classify_payload(ticket_id="A" * 101),
        headers=_AUTH_HEADERS,
        entrada_resumo='ticket_id="string de 101 chars"',
        expected_status=422,
        observacao="divergência da regra documentada (spec/banco): TicketInput sem max_length=100 (banco usa String(100))",
    ),

    # -----------------------------------------------------------------------
    # 2. TicketInput.text (POST /classify) — obrigatório, texto >= 1 char
    # -----------------------------------------------------------------------
    FunctionalCase(
        ct_id="CT8",
        variavel="2. TicketInput.text",
        classe="Válida (CE2-V1)",
        endpoint="/classify",
        payload=_classify_payload(text="VPN não conecta no notebook."),
        headers=_AUTH_HEADERS,
        entrada_resumo='text="VPN não conecta no notebook."',
        expected_status=200,
    ),
    FunctionalCase(
        ct_id="CT9",
        variavel="2. TicketInput.text",
        classe="Válida (VL)",
        endpoint="/classify",
        payload=_classify_payload(text="A"),
        headers=_AUTH_HEADERS,
        entrada_resumo='text="A" (1 char)',
        expected_status=200,
    ),
    FunctionalCase(
        ct_id="CT10",
        variavel="2. TicketInput.text",
        classe="Inválida (CE2-I1)",
        endpoint="/classify",
        payload=_classify_payload(text=_OMIT),
        headers=_AUTH_HEADERS,
        entrada_resumo="text=<ausente>",
        expected_status=422,
    ),
    FunctionalCase(
        ct_id="CT11",
        variavel="2. TicketInput.text",
        classe="Inválida (CE2-I2)",
        endpoint="/classify",
        payload=_classify_payload(text=999),
        headers=_AUTH_HEADERS,
        entrada_resumo="text=999 (int)",
        expected_status=422,
    ),
    FunctionalCase(
        ct_id="CT12",
        variavel="2. TicketInput.text",
        classe="Inválida (CE2-I3 / VL)",
        endpoint="/classify",
        payload=_classify_payload(text=""),
        headers=_AUTH_HEADERS,
        entrada_resumo='text="" (0 chars)',
        expected_status=422,
        observacao="divergência da regra documentada (spec/banco): TicketInput.text sem min_length=1",
    ),
    FunctionalCase(
        ct_id="CT13",
        variavel="2. TicketInput.text",
        classe="Inválida (CE2-I4)",
        endpoint="/classify",
        payload=_classify_payload(text="   "),
        headers=_AUTH_HEADERS,
        entrada_resumo='text="   " (somente espaços)',
        expected_status=422,
        observacao="divergência da regra adotada pelo testador (não consta na spec): schema sem strip/min_length",
    ),

    # -----------------------------------------------------------------------
    # 3. TicketInput.source (POST /classify) — Literal["email", "webhook", "manual"]
    # -----------------------------------------------------------------------
    FunctionalCase(
        ct_id="CT14",
        variavel="3. TicketInput.source",
        classe="Válida (CE3-V1)",
        endpoint="/classify",
        payload=_classify_payload(source="email"),
        headers=_AUTH_HEADERS,
        entrada_resumo='source="email"',
        expected_status=200,
    ),
    FunctionalCase(
        ct_id="CT15",
        variavel="3. TicketInput.source",
        classe="Válida (CE3-V2)",
        endpoint="/classify",
        payload=_classify_payload(source="webhook"),
        headers=_AUTH_HEADERS,
        entrada_resumo='source="webhook"',
        expected_status=200,
    ),
    FunctionalCase(
        ct_id="CT16",
        variavel="3. TicketInput.source",
        classe="Válida (CE3-V3)",
        endpoint="/classify",
        payload=_classify_payload(source="manual"),
        headers=_AUTH_HEADERS,
        entrada_resumo='source="manual"',
        expected_status=200,
    ),
    FunctionalCase(
        ct_id="CT17",
        variavel="3. TicketInput.source",
        classe="Inválida (CE3-I1)",
        endpoint="/classify",
        payload=_classify_payload(source="teams"),
        headers=_AUTH_HEADERS,
        entrada_resumo='source="teams" (fora do enum)',
        expected_status=422,
    ),
    FunctionalCase(
        ct_id="CT18",
        variavel="3. TicketInput.source",
        classe="Inválida (CE3-I2)",
        endpoint="/classify",
        payload=_classify_payload(source=_OMIT),
        headers=_AUTH_HEADERS,
        entrada_resumo="source=<ausente>",
        expected_status=422,
    ),
    FunctionalCase(
        ct_id="CT19",
        variavel="3. TicketInput.source",
        classe="Inválida (CE3-I3)",
        endpoint="/classify",
        payload=_classify_payload(source=None),
        headers=_AUTH_HEADERS,
        entrada_resumo="source=null",
        expected_status=422,
    ),

    # -----------------------------------------------------------------------
    # 4. TicketInput.llm_provider (POST /classify) — opcional; "gemini" | "groq" | "ollama"
    # -----------------------------------------------------------------------
    FunctionalCase(
        ct_id="CT20",
        variavel="4. TicketInput.llm_provider",
        classe="Válida (CE4-V1)",
        endpoint="/classify",
        payload=_classify_payload(llm_provider=_OMIT),
        headers=_AUTH_HEADERS,
        entrada_resumo="llm_provider=<omitido>",
        expected_status=200,
    ),
    FunctionalCase(
        ct_id="CT21",
        variavel="4. TicketInput.llm_provider",
        classe="Válida (CE4-V2)",
        endpoint="/classify",
        payload=_classify_payload(llm_provider="gemini"),
        headers=_AUTH_HEADERS,
        entrada_resumo='llm_provider="gemini"',
        expected_status=200,
    ),
    FunctionalCase(
        ct_id="CT22",
        variavel="4. TicketInput.llm_provider",
        classe="Válida (CE4-V2)",
        endpoint="/classify",
        payload=_classify_payload(llm_provider="groq"),
        headers=_AUTH_HEADERS,
        entrada_resumo='llm_provider="groq"',
        expected_status=200,
    ),
    FunctionalCase(
        ct_id="CT23",
        variavel="4. TicketInput.llm_provider",
        classe="Válida (CE4-V2)",
        endpoint="/classify",
        payload=_classify_payload(llm_provider="ollama"),
        headers=_AUTH_HEADERS,
        entrada_resumo='llm_provider="ollama"',
        expected_status=200,
    ),
    FunctionalCase(
        ct_id="CT24",
        variavel="4. TicketInput.llm_provider",
        classe="Inválida (CE4-I1)",
        endpoint="/classify",
        payload=_classify_payload(llm_provider="openai"),
        headers=_AUTH_HEADERS,
        entrada_resumo='llm_provider="openai" (não suportado)',
        expected_status=422,
        observacao="divergência da regra documentada (spec/banco): exceção ValueError em _build_llm() não convertida em 422",
    ),
    FunctionalCase(
        ct_id="CT25",
        variavel="4. TicketInput.llm_provider",
        classe="Inválida (CE4-I2)",
        endpoint="/classify",
        payload=_classify_payload(llm_provider=""),
        headers=_AUTH_HEADERS,
        entrada_resumo='llm_provider="" (string vazia)',
        expected_status=422,
        observacao='divergência da regra adotada pelo testador (comportamento possivelmente intencional: "" tratado como não informado, com fallback ao provider padrão do .env)',
    ),
    FunctionalCase(
        ct_id="CT26",
        variavel="4. TicketInput.llm_provider",
        classe="Inválida (CE4-I3)",
        endpoint="/classify",
        payload=_classify_payload(llm_provider=123),
        headers=_AUTH_HEADERS,
        entrada_resumo="llm_provider=123 (int)",
        expected_status=422,
    ),

    # -----------------------------------------------------------------------
    # 5. TicketInput.llm_model (POST /classify) — opcional; string não vazia
    # -----------------------------------------------------------------------
    FunctionalCase(
        ct_id="CT27",
        variavel="5. TicketInput.llm_model",
        classe="Válida (CE5-V1)",
        endpoint="/classify",
        payload=_classify_payload(llm_model=None),
        headers=_AUTH_HEADERS,
        entrada_resumo="llm_model=null",
        expected_status=200,
    ),
    FunctionalCase(
        ct_id="CT28",
        variavel="5. TicketInput.llm_model",
        classe="Válida (CE5-V2 / VL)",
        endpoint="/classify",
        payload=_classify_payload(llm_model="gemini-2.5-flash"),
        headers=_AUTH_HEADERS,
        entrada_resumo='llm_model="gemini-2.5-flash"',
        expected_status=200,
    ),
    FunctionalCase(
        ct_id="CT29",
        variavel="5. TicketInput.llm_model",
        classe="Inválida (CE5-I1 / VL)",
        endpoint="/classify",
        payload=_classify_payload(llm_model=""),
        headers=_AUTH_HEADERS,
        entrada_resumo='llm_model="" (0 chars)',
        expected_status=422,
        observacao="divergência da regra adotada pelo testador (não consta na spec): Optional[str] sem min_length=1",
    ),
    FunctionalCase(
        ct_id="CT30",
        variavel="5. TicketInput.llm_model",
        classe="Inválida (CE5-I2)",
        endpoint="/classify",
        payload=_classify_payload(llm_model=123),
        headers=_AUTH_HEADERS,
        entrada_resumo="llm_model=123 (int)",
        expected_status=422,
    ),

    # -----------------------------------------------------------------------
    # 6. X-API-Key (POST /classify — Header HTTP) — obrigatório, igual a API_AUTH_KEY
    # -----------------------------------------------------------------------
    FunctionalCase(
        ct_id="CT31",
        variavel="6. X-API-Key (Header)",
        classe="Válida (CE6-V1)",
        endpoint="/classify",
        payload=_classify_payload(),
        headers={"X-API-Key": VALID_API_KEY},
        entrada_resumo='X-API-Key="<chave válida>"',
        expected_status=200,
    ),
    FunctionalCase(
        ct_id="CT32",
        variavel="6. X-API-Key (Header)",
        classe="Inválida (CE6-I1)",
        endpoint="/classify",
        payload=_classify_payload(),
        headers={},
        entrada_resumo="X-API-Key=<ausente>",
        expected_status=401,
    ),
    FunctionalCase(
        ct_id="CT33",
        variavel="6. X-API-Key (Header)",
        classe="Inválida (CE6-I2)",
        endpoint="/classify",
        payload=_classify_payload(),
        headers={"X-API-Key": ""},
        entrada_resumo='X-API-Key="" (vazio)',
        expected_status=401,
    ),
    FunctionalCase(
        ct_id="CT34",
        variavel="6. X-API-Key (Header)",
        classe="Inválida (CE6-I3)",
        endpoint="/classify",
        payload=_classify_payload(),
        headers={"X-API-Key": "chave-incorreta"},
        entrada_resumo='X-API-Key="chave-incorreta"',
        expected_status=401,
    ),

    # -----------------------------------------------------------------------
    # 7. FeedbackInput.ticket_id (POST /feedback) — Field(min_length=1, max_length=100)
    # -----------------------------------------------------------------------
    FunctionalCase(
        ct_id="CT35",
        variavel="7. FeedbackInput.ticket_id",
        classe="Válida (CE7-V1)",
        endpoint="/feedback",
        payload=_feedback_payload(ticket_id=DEFAULT_FEEDBACK_TICKET_ID),
        headers=_AUTH_HEADERS,
        entrada_resumo=f'ticket_id="{DEFAULT_FEEDBACK_TICKET_ID}"',
        expected_status=200,
        seed_ticket_id=DEFAULT_FEEDBACK_TICKET_ID,
    ),
    FunctionalCase(
        ct_id="CT36",
        variavel="7. FeedbackInput.ticket_id",
        classe="Válida (VL)",
        endpoint="/feedback",
        payload=_feedback_payload(ticket_id="A"),
        headers=_AUTH_HEADERS,
        entrada_resumo='ticket_id="A" (1 char)',
        expected_status=200,
        seed_ticket_id="A",
    ),
    FunctionalCase(
        ct_id="CT37",
        variavel="7. FeedbackInput.ticket_id",
        classe="Válida (VL)",
        endpoint="/feedback",
        payload=_feedback_payload(ticket_id="A" * 100),
        headers=_AUTH_HEADERS,
        entrada_resumo='ticket_id="string de 100 chars"',
        expected_status=200,
        seed_ticket_id="A" * 100,
    ),
    FunctionalCase(
        ct_id="CT38",
        variavel="7. FeedbackInput.ticket_id",
        classe="Inválida (CE7-I1)",
        endpoint="/feedback",
        payload=_feedback_payload(ticket_id=_OMIT),
        headers=_AUTH_HEADERS,
        entrada_resumo="ticket_id=<ausente>",
        expected_status=422,
    ),
    FunctionalCase(
        ct_id="CT39",
        variavel="7. FeedbackInput.ticket_id",
        classe="Inválida (CE7-I2)",
        endpoint="/feedback",
        payload=_feedback_payload(ticket_id=123),
        headers=_AUTH_HEADERS,
        entrada_resumo="ticket_id=123 (int)",
        expected_status=422,
    ),
    FunctionalCase(
        ct_id="CT40",
        variavel="7. FeedbackInput.ticket_id",
        classe="Inválida (CE7-I3 / VL)",
        endpoint="/feedback",
        payload=_feedback_payload(ticket_id=""),
        headers=_AUTH_HEADERS,
        entrada_resumo='ticket_id="" (0 chars)',
        expected_status=422,
    ),
    FunctionalCase(
        ct_id="CT41",
        variavel="7. FeedbackInput.ticket_id",
        classe="Inválida (CE7-I4 / VL)",
        endpoint="/feedback",
        payload=_feedback_payload(ticket_id="A" * 101),
        headers=_AUTH_HEADERS,
        entrada_resumo='ticket_id="string de 101 chars"',
        expected_status=422,
    ),

    # -----------------------------------------------------------------------
    # 8. FeedbackInput.correct (POST /feedback) — bool obrigatório
    # -----------------------------------------------------------------------
    FunctionalCase(
        ct_id="CT42",
        variavel="8. FeedbackInput.correct",
        classe="Válida (CE8-V1)",
        endpoint="/feedback",
        payload=_feedback_payload(correct=True),
        headers=_AUTH_HEADERS,
        entrada_resumo="correct=true",
        expected_status=200,
        seed_ticket_id=DEFAULT_FEEDBACK_TICKET_ID,
    ),
    FunctionalCase(
        ct_id="CT43",
        variavel="8. FeedbackInput.correct",
        classe="Válida (CE8-V2)",
        endpoint="/feedback",
        payload=_feedback_payload(correct=False),
        headers=_AUTH_HEADERS,
        entrada_resumo="correct=false",
        expected_status=200,
        seed_ticket_id=DEFAULT_FEEDBACK_TICKET_ID,
    ),
    FunctionalCase(
        ct_id="CT44",
        variavel="8. FeedbackInput.correct",
        classe="Inválida (CE8-I1)",
        endpoint="/feedback",
        payload=_feedback_payload(correct=_OMIT),
        headers=_AUTH_HEADERS,
        entrada_resumo="correct=<ausente>",
        expected_status=422,
    ),
    FunctionalCase(
        ct_id="CT45",
        variavel="8. FeedbackInput.correct",
        classe="Inválida (CE8-I2)",
        endpoint="/feedback",
        payload=_feedback_payload(correct=None),
        headers=_AUTH_HEADERS,
        entrada_resumo="correct=null",
        expected_status=422,
    ),
    FunctionalCase(
        ct_id="CT46",
        variavel="8. FeedbackInput.correct",
        classe="Inválida (CE8-I3)",
        endpoint="/feedback",
        payload=_feedback_payload(correct="talvez"),
        headers=_AUTH_HEADERS,
        entrada_resumo='correct="talvez" (str não booleana)',
        expected_status=422,
    ),

    # -----------------------------------------------------------------------
    # 9. FeedbackInput.correct_category (POST /feedback) — opcional; taxonomia YAML
    # -----------------------------------------------------------------------
    FunctionalCase(
        ct_id="CT47",
        variavel="9. FeedbackInput.correct_category",
        classe="Válida (CE9-V1)",
        endpoint="/feedback",
        payload=_feedback_payload(correct_category=None),
        headers=_AUTH_HEADERS,
        entrada_resumo="correct_category=null",
        expected_status=200,
        seed_ticket_id=DEFAULT_FEEDBACK_TICKET_ID,
    ),
    FunctionalCase(
        ct_id="CT48",
        variavel="9. FeedbackInput.correct_category",
        classe="Válida (CE9-V2)",
        endpoint="/feedback",
        payload=_feedback_payload(correct=False, correct_category="INFRAESTRUTURA/VPN/ERRO_CONEXAO"),
        headers=_AUTH_HEADERS,
        entrada_resumo='correct_category="INFRAESTRUTURA/VPN/ERRO_CONEXAO"',
        expected_status=200,
        seed_ticket_id=DEFAULT_FEEDBACK_TICKET_ID,
    ),
    FunctionalCase(
        ct_id="CT49",
        variavel="9. FeedbackInput.correct_category",
        classe="Inválida (CE9-I1)",
        endpoint="/feedback",
        payload=_feedback_payload(correct=False, correct_category="REDE/DESCONHECIDA"),
        headers=_AUTH_HEADERS,
        entrada_resumo='correct_category="REDE/DESCONHECIDA"',
        expected_status=422,
    ),
    FunctionalCase(
        ct_id="CT50",
        variavel="9. FeedbackInput.correct_category",
        classe="Inválida (CE9-I2)",
        endpoint="/feedback",
        payload=_feedback_payload(correct=False, correct_category=""),
        headers=_AUTH_HEADERS,
        entrada_resumo='correct_category="" (string vazia)',
        expected_status=422,
    ),
    FunctionalCase(
        ct_id="CT51",
        variavel="9. FeedbackInput.correct_category",
        classe="Inválida (CE9-I3)",
        endpoint="/feedback",
        payload=_feedback_payload(correct=False, correct_category=123),
        headers=_AUTH_HEADERS,
        entrada_resumo="correct_category=123 (int)",
        expected_status=422,
    ),

    # -----------------------------------------------------------------------
    # 10. FeedbackInput.notes (POST /feedback) — opcional; Field(max_length=2000)
    # -----------------------------------------------------------------------
    FunctionalCase(
        ct_id="CT52",
        variavel="10. FeedbackInput.notes",
        classe="Válida (CE10-V1)",
        endpoint="/feedback",
        payload=_feedback_payload(notes=None),
        headers=_AUTH_HEADERS,
        entrada_resumo="notes=null",
        expected_status=200,
        seed_ticket_id=DEFAULT_FEEDBACK_TICKET_ID,
    ),
    FunctionalCase(
        ct_id="CT53",
        variavel="10. FeedbackInput.notes",
        classe="Válida (CE10-V2 / VL)",
        endpoint="/feedback",
        payload=_feedback_payload(notes=""),
        headers=_AUTH_HEADERS,
        entrada_resumo='notes="" (0 chars)',
        expected_status=200,
        seed_ticket_id=DEFAULT_FEEDBACK_TICKET_ID,
    ),
    FunctionalCase(
        ct_id="CT54",
        variavel="10. FeedbackInput.notes",
        classe="Válida (CE10-V2)",
        endpoint="/feedback",
        payload=_feedback_payload(notes="Classificação adequada ao contexto."),
        headers=_AUTH_HEADERS,
        entrada_resumo='notes="Classificação adequada ao contexto."',
        expected_status=200,
        seed_ticket_id=DEFAULT_FEEDBACK_TICKET_ID,
    ),
    FunctionalCase(
        ct_id="CT55",
        variavel="10. FeedbackInput.notes",
        classe="Válida (VL)",
        endpoint="/feedback",
        payload=_feedback_payload(notes="N" * 2000),
        headers=_AUTH_HEADERS,
        entrada_resumo='notes="string de 2000 chars"',
        expected_status=200,
        seed_ticket_id=DEFAULT_FEEDBACK_TICKET_ID,
    ),
    FunctionalCase(
        ct_id="CT56",
        variavel="10. FeedbackInput.notes",
        classe="Inválida (CE10-I1 / VL)",
        endpoint="/feedback",
        payload=_feedback_payload(notes="N" * 2001),
        headers=_AUTH_HEADERS,
        entrada_resumo='notes="string de 2001 chars"',
        expected_status=422,
    ),
    FunctionalCase(
        ct_id="CT57",
        variavel="10. FeedbackInput.notes",
        classe="Inválida (CE10-I2)",
        endpoint="/feedback",
        payload=_feedback_payload(notes=999),
        headers=_AUTH_HEADERS,
        entrada_resumo="notes=999 (int)",
        expected_status=422,
    ),
]


@pytest.fixture(scope="module", autouse=True)
def persist_results_json():
    """Limpa o coletor no início do módulo e grava docs/resultados_ua2.json ao final."""
    _CAPTURED_RESULTS.clear()
    yield
    RESULTS_PATH.parent.mkdir(parents=True, exist_ok=True)
    with open(RESULTS_PATH, "w", encoding="utf-8") as f:
        json.dump(_CAPTURED_RESULTS, f, ensure_ascii=False, indent=2)


@pytest.fixture
def isolated_client(monkeypatch):
    """
    Isola o TestClient por CT:
    - SQLite em memória com StaticPool compartilhado.
    - Monkeypatch no LLM, RAG e Langfuse para testar apenas a entrada/validação da API.
    - TestClient(app, raise_server_exceptions=False) para capturar 500 como resposta HTTP.
    """
    monkeypatch.setenv("API_AUTH_KEY", VALID_API_KEY)
    monkeypatch.setenv("LLM_PROVIDER", "gemini")

    # Isola dependencias externas (LLM, RAG, Langfuse)
    monkeypatch.setattr(clf, "_llm", None)
    monkeypatch.setattr(
        clf,
        "_invoke_llm",
        lambda *args, **kwargs: (
            json.dumps({
                "category": "INFRAESTRUTURA/VPN/ERRO_CONEXAO",
                "urgency": "Média",
                "suggested_action": "Verificar cliente VPN.",
                "auto_resolve": False,
                "confidence": 0.85,
            }),
            50,
        ),
    )
    monkeypatch.setattr(langchain_groq, "ChatGroq", lambda **kwargs: MagicMock())
    monkeypatch.setattr(langchain_google_genai, "ChatGoogleGenerativeAI", lambda **kwargs: MagicMock())
    monkeypatch.setattr(langchain_ollama, "ChatOllama", lambda **kwargs: MagicMock())
    monkeypatch.setattr("app.rag.search_knowledge_base", lambda *args, **kwargs: [])
    monkeypatch.setattr("app.observability.get_langfuse", lambda: None)
    monkeypatch.setattr(clf, "get_langfuse", lambda: None)

    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(bind=engine)
    Session = sessionmaker(autocommit=False, autoflush=False, bind=engine)

    def _override_db():
        db = Session()
        try:
            yield db
        finally:
            db.close()

    previous_override = app.dependency_overrides.get(get_db)
    app.dependency_overrides[get_db] = _override_db

    try:
        client = TestClient(app, raise_server_exceptions=False)
        yield client, Session
    finally:
        if previous_override is not None:
            app.dependency_overrides[get_db] = previous_override
        else:
            app.dependency_overrides.pop(get_db, None)


def _format_body_snippet(response) -> str:
    try:
        raw = json.dumps(response.json(), ensure_ascii=False)
    except Exception:
        raw = response.text.strip().replace("\n", " ")
    if len(raw) > 120:
        return raw[:117] + "..."
    return raw


@pytest.mark.parametrize("case", CASES, ids=[c.ct_id for c in CASES])
def test_ua2_funcional(case: FunctionalCase, isolated_client):
    client, session_factory = isolated_client

    if case.seed_ticket_id is not None:
        with session_factory() as db:
            db.add(
                TicketLogModel(
                    id=str(uuid.uuid4()),
                    ticket_id=case.seed_ticket_id,
                    input_text="Chamado pré-cadastrado para teste funcional de feedback.",
                    category="INFRAESTRUTURA/VPN/ERRO_CONEXAO",
                    urgency="Média",
                    suggested_action="Verificar conexão VPN.",
                )
            )
            db.commit()

    response = client.post(case.endpoint, json=case.payload, headers=case.headers)
    obtido_status = response.status_code
    body_snippet = _format_body_snippet(response)
    status = "OK" if obtido_status == case.expected_status else "ERRO"

    _CAPTURED_RESULTS.append(
        {
            "id": case.ct_id,
            "variavel": case.variavel,
            "classe": case.classe,
            "entrada": case.entrada_resumo,
            "esperado": f"HTTP {case.expected_status}",
            "obtido": f"HTTP {obtido_status} ({body_snippet})",
            "status": status,
            "observacao": case.observacao,
        }
    )

    assert obtido_status == case.expected_status, (
        f"{case.ct_id} [{case.variavel}] falhou: esperado HTTP {case.expected_status}, "
        f"obtido HTTP {obtido_status} -> {body_snippet}"
    )
