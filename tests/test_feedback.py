"""
Testes unitários para E4-04: Feedback Humano (POST /feedback).

Estratégia:
- Banco SQLite em memória com StaticPool (uma única conexão compartilhada entre
  a thread do teste e a threadpool do FastAPI — senão cada conexão veria um banco vazio).
- O cliente Langfuse é substituído por um MagicMock: validamos QUE o score foi
  enviado e COM QUAIS valores, sem depender do servidor Langfuse estar no ar.
"""
import os
from unittest.mock import MagicMock, patch

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.database import Base, get_db
from app.main import app
from app.models import TicketLogModel

VALID_KEY = os.environ.get("API_AUTH_KEY", "test-key-for-ci")
HEADERS = {"X-API-Key": VALID_KEY}
LOG_ID = "11111111-2222-3333-4444-555555555555"


@pytest.fixture
def db_session_factory():
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(bind=engine)
    Session = sessionmaker(autocommit=False, autoflush=False, bind=engine)

    # Semeia um ticket já classificado
    with Session() as s:
        s.add(TicketLogModel(
            id=LOG_ID,
            ticket_id="FB-001",
            input_text="Nao consigo conectar na VPN",
            category="INFRAESTRUTURA/VPN/ERRO_CONEXAO",
            urgency="Média",
            suggested_action="Reinstalar o cliente VPN",
        ))
        s.commit()

    def _override():
        db = Session()
        try:
            yield db
        finally:
            db.close()

    previous = app.dependency_overrides.get(get_db)
    app.dependency_overrides[get_db] = _override
    yield Session
    # Restaura o override global do conftest para não afetar outros testes
    if previous is not None:
        app.dependency_overrides[get_db] = previous
    else:
        app.dependency_overrides.pop(get_db, None)


@pytest.fixture
def client(db_session_factory):
    return TestClient(app)


@pytest.fixture
def mock_langfuse():
    fake = MagicMock()
    with patch("app.observability.get_langfuse", return_value=fake):
        yield fake


class TestFeedbackSucesso:
    def test_feedback_positivo_retorna_200_e_atualiza_banco(self, client, db_session_factory, mock_langfuse):
        response = client.post(
            "/feedback",
            json={"ticket_id": "FB-001", "correct": True},
            headers=HEADERS,
        )
        assert response.status_code == 200
        body = response.json()
        assert body["status"] == "feedback_recorded"
        assert body["ticket_id"] == "FB-001"
        assert "T" in body["updated_at"]  # ISO-8601

        with db_session_factory() as s:
            log = s.get(TicketLogModel, LOG_ID)
            assert log.correct_classification is True

    def test_feedback_envia_score_1_para_langfuse(self, client, mock_langfuse):
        client.post("/feedback", json={"ticket_id": "FB-001", "correct": True}, headers=HEADERS)

        mock_langfuse.score.assert_called_once()
        kwargs = mock_langfuse.score.call_args.kwargs
        assert kwargs["trace_id"] == LOG_ID  # ticket_logs.id == trace.id
        assert kwargs["name"] == "user_feedback"
        assert kwargs["value"] == 1.0

    def test_feedback_negativo_envia_score_0_com_comentario(self, client, db_session_factory, mock_langfuse):
        response = client.post(
            "/feedback",
            json={
                "ticket_id": "FB-001",
                "correct": False,
                "correct_category": "INFRAESTRUTURA/VPN/CONFIGURAR",
                "notes": "Era primeira configuracao",
            },
            headers=HEADERS,
        )
        assert response.status_code == 200

        kwargs = mock_langfuse.score.call_args.kwargs
        assert kwargs["value"] == 0.0
        assert "INFRAESTRUTURA/VPN/CONFIGURAR" in kwargs["comment"]

        with db_session_factory() as s:
            assert s.get(TicketLogModel, LOG_ID).correct_classification is False

    def test_feedback_funciona_sem_langfuse(self, client):
        """Observabilidade é best-effort: sem Langfuse, o feedback ainda é gravado."""
        with patch("app.observability.get_langfuse", return_value=None):
            response = client.post("/feedback", json={"ticket_id": "FB-001", "correct": True}, headers=HEADERS)
        assert response.status_code == 200


class TestFeedbackErros:
    def test_ticket_inexistente_retorna_404(self, client, mock_langfuse):
        response = client.post("/feedback", json={"ticket_id": "NAO-EXISTE", "correct": True}, headers=HEADERS)
        assert response.status_code == 404
        mock_langfuse.score.assert_not_called()

    def test_sem_api_key_retorna_401(self, client):
        response = client.post("/feedback", json={"ticket_id": "FB-001", "correct": True})
        assert response.status_code == 401

    def test_api_key_errada_retorna_401(self, client):
        response = client.post(
            "/feedback",
            json={"ticket_id": "FB-001", "correct": True},
            headers={"X-API-Key": "errada"},
        )
        assert response.status_code == 401

    @pytest.mark.parametrize("payload", [
        {"ticket_id": "FB-001"},                                     # falta "correct"
        {"correct": True},                                           # falta "ticket_id"
        {"ticket_id": "FB-001", "correct": "talvez"},                # tipo inválido
        {"ticket_id": "FB-001", "correct": False,
         "correct_category": "CATEGORIA/QUE/NAO_EXISTE"},            # fora da taxonomia
    ])
    def test_payload_invalido_retorna_422(self, client, payload):
        response = client.post("/feedback", json=payload, headers=HEADERS)
        assert response.status_code == 422
