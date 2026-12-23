from pydantic import BaseModel, Field, field_validator
from typing import Literal, Optional
from datetime import datetime
import yaml
from pathlib import Path

config_path = Path(__file__).parent.parent / "config" / "categorias.yml"
with open(config_path, "r", encoding="utf-8") as f:
    _categorias_data = yaml.safe_load(f)
VALID_CATEGORIES = {item["path"] for item in _categorias_data["categorias"]}


class TicketInput(BaseModel):
    ticket_id: str
    text: str
    source: Literal["email", "webhook", "manual"]
    # E4-06: Override dinâmico de modelo por requisição (payload ou header X-LLM-Provider/X-LLM-Model)
    llm_provider: Optional[str] = None  # "gemini" | "groq" | "ollama" — fallback para LLM_PROVIDER do .env
    llm_model: Optional[str] = None     # modelo específico — fallback para *_MODEL do .env
    # E4-10: Override explícito do motor de triagem (payload ou header X-Triage-Engine)
    triage_engine: Optional[Literal["llm", "gemini_decisions"]] = None

    @field_validator("text")
    @classmethod
    def check_text_not_empty(cls, v: str) -> str:
        stripped = v.strip()
        if not stripped:
            raise ValueError("O texto do chamado não pode estar vazio.")
        return stripped


class ClassificationResult(BaseModel):
    ticket_id: str
    category: str
    urgency: Literal["Alta", "Média", "Baixa"]
    suggested_action: str
    auto_resolve: bool
    confidence: float = Field(ge=0.0, le=1.0)
    rag_context_used: bool = False
    processing_ms: int
    # E4-09: True quando guardrail determinístico de entrada ou saída foi acionado
    guardrail_triggered: bool = False
    # E4-10: Motor de triagem efetivamente utilizado ("llm" | "gemini_decisions")
    triage_engine: str = "llm"
    # E4-11: True quando busca RAG foi executada mas não encontrou documentação suficiente
    rag_gap: bool = False

    @field_validator("category")
    @classmethod
    def check_category(cls, v: str) -> str:
        if v not in VALID_CATEGORIES:
            raise ValueError(f"Categoria inválida. Valores esperados: {', '.join(sorted(VALID_CATEGORIES))}")
        return v


class HealthResponse(BaseModel):
    status: str
    services: dict


class FeedbackInput(BaseModel):
    """E4-04 — Feedback humano sobre uma classificação (Active Learning)."""
    ticket_id: str = Field(min_length=1, max_length=100)
    correct: bool
    correct_category: Optional[str] = None
    notes: Optional[str] = Field(default=None, max_length=2000)

    @field_validator("correct_category")
    @classmethod
    def check_correct_category(cls, v: Optional[str]) -> Optional[str]:
        # Se o operador informar a categoria certa, ela precisa existir na taxonomia.
        # Isso mantém o dado "limpo" para um futuro re-treino / golden dataset.
        if v is not None and v not in VALID_CATEGORIES:
            raise ValueError(f"Categoria inválida. Valores esperados: {', '.join(sorted(VALID_CATEGORIES))}")
        return v


class FeedbackResponse(BaseModel):
    status: Literal["feedback_recorded"] = "feedback_recorded"
    ticket_id: str
    updated_at: datetime

