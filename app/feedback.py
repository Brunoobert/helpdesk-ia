"""
E4-04 — Feedback Humano (Active Learning).

Fluxo:
    Operador → POST /feedback → (1) PostgreSQL: ticket_logs.correct_classification
                              → (2) Langfuse:   score "user_feedback" no trace da classificação

Por que gravar nos DOIS lugares?
- PostgreSQL é a "fonte da verdade" de negócio (auditoria, relatórios SQL, golden dataset).
- Langfuse é onde a métrica vira dashboard (taxa de acerto ao lado de latência e custo).
"""
from datetime import datetime, timezone
from typing import Optional

from sqlalchemy.orm import Session

from app.models import TicketLogModel
from app.observability import record_feedback_score
from app.schemas import FeedbackInput


class TicketNotFoundError(Exception):
    """O ticket_id informado não existe em ticket_logs."""


def _build_comment(feedback: FeedbackInput, predicted_category: str) -> Optional[str]:
    """Monta um comentário legível que aparece junto ao score no Langfuse."""
    parts = []
    if not feedback.correct:
        parts.append(f"previsto={predicted_category}")
        if feedback.correct_category:
            parts.append(f"correto={feedback.correct_category}")
    if feedback.notes:
        parts.append(f"notas={feedback.notes}")
    return " | ".join(parts) or None


def record_feedback(feedback: FeedbackInput, db: Session) -> datetime:
    """
    Registra o feedback e retorna o timestamp (UTC) da atualização.

    Se o mesmo ticket_id foi classificado mais de uma vez (reprocessamento),
    o feedback vale para a classificação MAIS RECENTE — é ela que o operador viu.
    """
    log = (
        db.query(TicketLogModel)
        .filter(TicketLogModel.ticket_id == feedback.ticket_id)
        .order_by(TicketLogModel.created_at.desc())
        .first()
    )
    if log is None:
        raise TicketNotFoundError(feedback.ticket_id)

    # (1) Fonte da verdade: PostgreSQL
    log.correct_classification = feedback.correct
    db.commit()

    # (2) Observabilidade: score no trace (ticket_logs.id == trace.id, ver classifier.py)
    record_feedback_score(
        trace_id=log.id,
        correct=feedback.correct,
        comment=_build_comment(feedback, log.category),
    )

    return datetime.now(timezone.utc)
