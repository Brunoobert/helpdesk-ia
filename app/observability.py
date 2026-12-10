"""
Observabilidade centralizada (Langfuse v2).

Por que um módulo separado?
- O classifier (que CRIA traces) e o endpoint de feedback (que PONTUA traces)
  precisam do MESMO cliente Langfuse. Centralizar aqui evita duplicação e
  garante um único cliente (singleton) com sua fila de envio em background.

Regra de ouro: observabilidade NUNCA pode derrubar a requisição de negócio.
Toda chamada ao Langfuse é "best effort" (envolvida em try/except).
"""
import os
from typing import Optional

from dotenv import load_dotenv
from langfuse import Langfuse

load_dotenv()

_client: Optional[Langfuse] = None

# Nome do score de feedback humano. É ele que vira a "taxa de acerto" no dashboard.
FEEDBACK_SCORE_NAME = "user_feedback"
CONFIDENCE_SCORE_NAME = "llm_confidence"


def get_langfuse() -> Optional[Langfuse]:
    """
    Retorna o cliente Langfuse (singleton) ou None se não houver credenciais.

    O SDK v2 envia eventos de forma assíncrona: cada trace/score entra numa fila
    em memória e uma thread em background faz o POST em lote para o servidor.
    Por isso a latência da API não é impactada pela observabilidade.
    """
    global _client
    if _client is not None:
        return _client

    public_key = os.getenv("LANGFUSE_PUBLIC_KEY")
    secret_key = os.getenv("LANGFUSE_SECRET_KEY")
    if not (public_key and secret_key):
        return None

    try:
        _client = Langfuse(
            public_key=public_key,
            secret_key=secret_key,
            host=os.getenv("LANGFUSE_HOST", "http://localhost:3000"),
        )
    except Exception as e:  # pragma: no cover - defensivo
        print(f"Aviso: Falha ao inicializar Langfuse (observabilidade desativada): {e}")
        _client = None
    return _client


def record_feedback_score(trace_id: str, correct: bool, comment: Optional[str] = None) -> bool:
    """
    Registra o feedback humano como um SCORE no trace da classificação.

    - value = 1.0 (acertou) | 0.0 (errou) → a MÉDIA desse score é a taxa de acerto.
    - id determinístico ("<trace_id>-user_feedback"): se o operador mandar o
      feedback duas vezes, o Langfuse faz UPSERT em vez de duplicar o score
      (idempotência — importante para não distorcer a métrica).

    Retorna True se o evento foi enfileirado, False caso contrário.
    """
    client = get_langfuse()
    if client is None:
        return False
    try:
        client.score(
            id=f"{trace_id}-{FEEDBACK_SCORE_NAME}",
            trace_id=trace_id,
            name=FEEDBACK_SCORE_NAME,
            value=1.0 if correct else 0.0,
            comment=comment,
        )
        return True
    except Exception as e:
        print(f"Aviso: Falha ao enviar score de feedback ao Langfuse: {e}")
        return False


def flush_langfuse() -> None:
    """Esvazia a fila de eventos pendentes (chamado no shutdown da API)."""
    if _client is not None:
        try:
            _client.flush()
        except Exception:
            pass
