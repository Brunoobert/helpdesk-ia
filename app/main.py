import os
from typing import Optional

from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException, UploadFile, File, Depends, Header
import shutil
from pathlib import Path
from app.rag import ingest_document

from app.database import Base, engine, get_db
from app.models import TicketLogModel  # noqa: F401 – registra o modelo no Base.metadata
from sqlalchemy.orm import Session

from app.auth import verify_api_key
from app.classifier import LLMUnavailableError, classify_ticket
from app.feedback import TicketNotFoundError, record_feedback
from app.observability import flush_langfuse
from app.schemas import (
    ClassificationResult,
    FeedbackInput,
    FeedbackResponse,
    HealthResponse,
    TicketInput,
)

load_dotenv()

app = FastAPI(title="Help Desk IA")

MAX_FILE_SIZE_BYTES = 10 * 1024 * 1024  # 10MB (ADR-006 / Spec)


@app.on_event("startup")
def on_startup():
    # Cria as tabelas do banco se não existirem no startup da aplicação
    Base.metadata.create_all(bind=engine)


@app.on_event("shutdown")
def on_shutdown():
    # O SDK do Langfuse envia eventos em lote numa thread de background.
    # Sem o flush, traces/scores ainda na fila seriam perdidos ao derrubar a API.
    flush_langfuse()


@app.post("/classify", response_model=ClassificationResult)
def classify(
    ticket: TicketInput,
    db: Session = Depends(get_db),
    _api_key: str = Depends(verify_api_key),
    x_llm_provider: Optional[str] = Header(default=None, alias="X-LLM-Provider"),
    x_llm_model: Optional[str] = Header(default=None, alias="X-LLM-Model"),
    x_triage_engine: Optional[str] = Header(default=None, alias="X-Triage-Engine"),
) -> ClassificationResult:
    """
    Classifica um chamado de suporte.

    Suporta override dinâmico de modelo (E4-06) e motor de triagem (E4-10):
    - X-LLM-Provider: "groq" | "gemini" | "ollama"
    - X-LLM-Model: nome específico do modelo dentro do provider
    - X-Triage-Engine: "llm" | "gemini_decisions"

    Os headers têm prioridade sobre os campos equivalentes do payload.
    """
    # Headers têm prioridade sobre os campos equivalentes no payload
    if x_llm_provider:
        ticket.llm_provider = x_llm_provider
    if x_llm_model:
        ticket.llm_model = x_llm_model
    if x_triage_engine:
        normalized_engine = x_triage_engine.strip().lower()
        if normalized_engine not in {"llm", "gemini_decisions"}:
            raise HTTPException(
                status_code=422,
                detail="X-Triage-Engine invalido. Use 'llm' ou 'gemini_decisions'.",
            )
        ticket.triage_engine = normalized_engine

    try:
        return classify_ticket(ticket, db)
    except LLMUnavailableError:
        raise HTTPException(status_code=503, detail="LLM API indisponível")
    except Exception as e:
        import traceback
        traceback.print_exc()
        raise HTTPException(status_code=500, detail=f"Erro interno: {str(e)}")


@app.post("/feedback", response_model=FeedbackResponse)
def feedback(
    payload: FeedbackInput,
    db: Session = Depends(get_db),
    _api_key: str = Depends(verify_api_key),
) -> FeedbackResponse:
    """
    E4-04 — Feedback humano (Active Learning).

    Marca se a classificação do agente estava correta. Atualiza
    `ticket_logs.correct_classification` e envia o score `user_feedback`
    (1.0 = acerto, 0.0 = erro) ao trace correspondente no Langfuse.
    """
    try:
        updated_at = record_feedback(payload, db)
    except TicketNotFoundError:
        raise HTTPException(status_code=404, detail=f"Ticket '{payload.ticket_id}' não encontrado.")
    return FeedbackResponse(ticket_id=payload.ticket_id, updated_at=updated_at)


@app.post("/ingest")
async def ingest(file: UploadFile = File(...), _api_key: str = Depends(verify_api_key)):
    # Sanitizacao contra Path Traversal (pega apenas o nome base)
    filename = os.path.basename(file.filename or "")
    if not filename:
        raise HTTPException(status_code=400, detail="Nome de arquivo invalido.")

    if not (filename.lower().endswith(".pdf") or filename.lower().endswith(".md") or filename.lower().endswith(".txt")):
        raise HTTPException(status_code=415, detail="Formato nao suportado. Envie .pdf, .md ou .txt.")

    temp_dir = Path("temp_docs")
    temp_dir.mkdir(exist_ok=True)
    file_path = temp_dir / filename

    file_too_large = False
    try:
        # Salva o arquivo em blocos validando tamanho maximo de 10MB
        total_size = 0
        with open(file_path, "wb") as buffer:
            while chunk := file.file.read(1024 * 1024):  # 1MB por bloco
                total_size += len(chunk)
                if total_size > MAX_FILE_SIZE_BYTES:
                    file_too_large = True
                    break
                buffer.write(chunk)

        # Garante que o arquivo no disco foi fechado antes de lancar a excecao
        if file_too_large:
            raise HTTPException(status_code=413, detail="Arquivo maior que 10MB.")

        # Chama a funcao do RAG para ingerir o documento
        ingest_document(str(file_path))

        return {"message": f"Arquivo '{filename}' processado e salvo na base de conhecimento com sucesso."}
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Erro durante a ingestao: {str(e)}")
    finally:
        if file_path.exists():
            try:
                file_path.unlink()
            except Exception:
                pass


def _llm_api_status() -> str:
    provider = os.getenv("LLM_PROVIDER", "gemini").lower()
    if provider == "groq":
        return "ok" if os.getenv("GROQ_API_KEY") else "error"
    if provider == "ollama":
        return "ok"
    return "ok" if os.getenv("GEMINI_API_KEY") else "error"


def _qdrant_status() -> str:
    import httpx
    qdrant_url = os.getenv("QDRANT_URL", "http://localhost:6333")
    try:
        response = httpx.get(f"{qdrant_url}/readyz", timeout=2.0)
        return "ok" if response.status_code == 200 else "error"
    except Exception:
        return "error"


def _database_status() -> str:
    from sqlalchemy import text
    from app.database import SessionLocal
    try:
        db = SessionLocal()
        db.execute(text("SELECT 1"))
        db.close()
        return "ok"
    except Exception:
        return "error"


@app.get("/health", response_model=HealthResponse)
def health() -> HealthResponse:
    services = {
        "qdrant": _qdrant_status(),
        "llm_api": _llm_api_status(),
        "langfuse": "ok" if os.getenv("LANGFUSE_SECRET_KEY") else "error",
        "database": _database_status(),
    }
    status = "ok" if all(v == "ok" for v in services.values()) else "degraded"
    return HealthResponse(status=status, services=services)
