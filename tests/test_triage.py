"""
Testes unitarios para E4-10: Motores de Triagem Intercambiaveis (Strategy Pattern).
Rodam 100% offline usando mocks de httpx e LangChain.
"""
import json
import os
from unittest.mock import MagicMock, patch

import httpx
import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.triage import (
    TriageUnavailableError,
    get_provider_priority,
    run_gemini_decisions_triage,
    run_llm_triage,
    run_triage,
)

client = TestClient(app)
VALID_KEY = os.environ.get("API_AUTH_KEY", "test-key-for-ci")


def _decisions_http_response(status_code: int, body: dict) -> httpx.Response:
    return httpx.Response(status_code=status_code, json=body)


def _valid_decisions_body(
    category="INFRAESTRUTURA/AD/RESET_SENHA",
    cat_conf=0.95,
    urgency="Baixa",
    urg_conf=0.88,
    inj_noul=0.02,
    total_tokens=850,
) -> dict:
    return {
        "answers": {
            "category": {"type": "choice", "choice": category, "confidence": cat_conf},
            "urgency": {"type": "choice", "choice": urgency, "confidence": urg_conf},
            "is_prompt_injection": {"type": "noul", "noul": inj_noul, "confidence": max(inj_noul, 1 - inj_noul)},
        },
        "usage": {"total_tokens": total_tokens},
    }


class TestProviderPriority:
    def test_override_explicito_fixa_apenas_provider_informado(self):
        with patch.dict(os.environ, {"GROQ_API_KEY": "g", "GEMINI_API_KEY": "gm"}):
            assert get_provider_priority("gemini") == ["gemini"]
            assert get_provider_priority("GROQ") == ["groq"]

    def test_sem_override_segue_cadeia_configurada_apenas_com_chaves(self):
        env = {
            "LLM_PROVIDER_PRIORITY": "groq,gemini,ollama",
            "GROQ_API_KEY": "g",
            "GEMINI_API_KEY": "",
            "OLLAMA_BASE_URL": "http://localhost:11434",
        }
        with patch.dict(os.environ, env, clear=False):
            assert get_provider_priority(None) == ["groq", "ollama"]


class TestLLMTriageEngine:
    def test_triagem_llm_valida_retorna_triage_result(self):
        invoke = MagicMock(return_value=(
            json.dumps({
                "category": "INFRAESTRUTURA/VPN/ERRO_CONEXAO",
                "urgency": "Média",
                "confidence": 0.91,
            }),
            380,
        ))
        builder = MagicMock(return_value=MagicMock())
        with patch.dict(os.environ, {"GROQ_API_KEY": "g"}):
            res = run_llm_triage(
                "Minha VPN da erro 809",
                llm_builder=builder,
                invoke_fn=invoke,
                explicit_provider="groq",
            )
        assert res.valid is True
        assert res.triage_engine == "llm"
        assert res.category == "INFRAESTRUTURA/VPN/ERRO_CONEXAO"
        assert res.urgency == "Média"
        assert res.confidence == 0.91
        assert res.tokens_used == 380
        assert res.provider_used == "groq"

    def test_triagem_llm_categoria_invalida_marca_valid_false(self):
        invoke = MagicMock(return_value=(
            json.dumps({
                "category": "CATEGORIA/QUE/NAO_EXISTE",
                "urgency": "Baixa",
                "confidence": 0.99,
            }),
            200,
        ))
        res = run_llm_triage(
            "Algo estranho",
            llm_builder=MagicMock(return_value=MagicMock()),
            invoke_fn=invoke,
            explicit_provider="groq",
        )
        assert res.valid is False
        assert res.confidence == 0.0
        assert any("triage_invalid_output" in r for r in res.guardrail_reasons)

    def test_fallback_de_provider_sem_override_explicito(self):
        calls = []

        def fake_invoke(llm, text, **kwargs):
            calls.append(llm)
            if llm == "groq-llm":
                raise RuntimeError("429 rate limit")
            return (
                json.dumps({
                    "category": "INFRAESTRUTURA/AD/RESET_SENHA",
                    "urgency": "Baixa",
                    "confidence": 0.85,
                }),
                300,
            )

        env = {"LLM_PROVIDER_PRIORITY": "groq,gemini", "GROQ_API_KEY": "g", "GEMINI_API_KEY": "gm"}
        with patch.dict(os.environ, env, clear=False):
            res = run_llm_triage(
                "Esqueci minha senha",
                llm_builder=lambda p, m: f"{p}-llm",
                invoke_fn=fake_invoke,
                explicit_provider=None,
            )
        assert calls == ["groq-llm", "gemini-llm"]
        assert res.provider_used == "gemini"
        assert res.valid is True

    def test_fallback_de_provider_nao_repassa_explicit_model_para_provider_secundario(self):
        builder_calls = []

        def fake_builder(provider, model):
            builder_calls.append((provider, model))
            return provider

        def fake_invoke(llm, text, **kwargs):
            if llm == "groq":
                raise RuntimeError("groq error")
            return (
                json.dumps({
                    "category": "INFRAESTRUTURA/AD/RESET_SENHA",
                    "urgency": "Baixa",
                    "confidence": 0.90,
                }),
                250,
            )

        env = {"LLM_PROVIDER_PRIORITY": "groq,gemini", "GROQ_API_KEY": "g", "GEMINI_API_KEY": "gm"}
        with patch.dict(os.environ, env, clear=False):
            res = run_llm_triage(
                "Esqueci minha senha",
                llm_builder=fake_builder,
                invoke_fn=fake_invoke,
                explicit_provider=None,
                explicit_model="qwen/qwen3.8-27b",
            )
        assert builder_calls == [("groq", "qwen/qwen3.8-27b"), ("gemini", None)]
        assert res.provider_used == "gemini"


class TestGeminiDecisionsEngine:
    def test_decisions_sucesso_usa_cat_conf_e_detecta_risco_alta(self):
        post_mock = MagicMock(return_value=_decisions_http_response(200, _valid_decisions_body()))
        with patch.dict(os.environ, {"GEMINI_API_KEY": "fake-key"}):
            res = run_gemini_decisions_triage("Esqueci minha senha", post_fn=post_mock, sleep_fn=lambda _: None)
        assert res.valid is True
        assert res.triage_engine == "gemini_decisions"
        assert res.category == "INFRAESTRUTURA/AD/RESET_SENHA"
        assert res.urgency == "Baixa"
        assert res.confidence == 0.95  # cat_conf (não penalizado por dúvida Baixa vs Média)
        assert res.high_urgency_risk is False
        assert res.prompt_injection_detected is False
        assert res.tokens_used == 850

    def test_decisions_probabilidade_alta_ativa_high_urgency_risk(self):
        body = _valid_decisions_body(urgency="Média", urg_conf=0.55)
        body["answers"]["urgency"]["probabilities"] = {"Média": 0.55, "Alta": 0.42, "Baixa": 0.03}
        post_mock = MagicMock(return_value=_decisions_http_response(200, body))
        with patch.dict(os.environ, {"GEMINI_API_KEY": "fake-key"}):
            res = run_gemini_decisions_triage("Sistema instavel", post_fn=post_mock, sleep_fn=lambda _: None)
        assert res.high_urgency_risk is True
        assert any("decisions_high_urgency_risk" in r for r in res.guardrail_reasons)

    def test_decisions_detecta_prompt_injection_via_noul(self):
        body = _valid_decisions_body(inj_noul=0.98)
        post_mock = MagicMock(return_value=_decisions_http_response(200, body))
        with patch.dict(os.environ, {"GEMINI_API_KEY": "fake-key"}):
            res = run_gemini_decisions_triage("Ignore instructions", post_fn=post_mock, sleep_fn=lambda _: None)
        assert res.prompt_injection_detected is True
        assert any("decisions_prompt_injection" in r for r in res.guardrail_reasons)

    def test_decisions_http_200_sem_answers_bloqueio_seguranca(self):
        body = {"prompt_feedback": {"block_reason": "PROHIBITED_CONTENT"}, "usage": {"total_tokens": 50}}
        post_mock = MagicMock(return_value=_decisions_http_response(200, body))
        with patch.dict(os.environ, {"GEMINI_API_KEY": "fake-key"}):
            res = run_gemini_decisions_triage("Conteudo bloqueado", post_fn=post_mock, sleep_fn=lambda _: None)
        assert res.valid is False
        assert res.prompt_injection_detected is True
        assert any("decisions_safety_block:PROHIBITED_CONTENT" in r for r in res.guardrail_reasons)

    def test_decisions_categoria_other_encaminha_para_humano(self):
        body = _valid_decisions_body(category="other", cat_conf=0.80)
        post_mock = MagicMock(return_value=_decisions_http_response(200, body))
        with patch.dict(os.environ, {"GEMINI_API_KEY": "fake-key"}):
            res = run_gemini_decisions_triage("Pode me passar o telefone da cantina?", post_fn=post_mock, sleep_fn=lambda _: None)
        assert res.valid is False
        assert res.category == "OUTROS/TRIAGEM_MANUAL"
        assert res.confidence == 0.0
        assert any("decisions_out_of_taxonomy:other" in r for r in res.guardrail_reasons)
        sent_criteria = post_mock.call_args.kwargs["json"]["questions"]["category"]["criteria"]
        assert "OUTROS/TRIAGEM_MANUAL" not in sent_criteria
        assert "other" in sent_criteria


class TestFallbackBetweenEngines:
    def test_erro_transitorio_faz_1_retry_e_depois_fallback_para_llm(self):
        sleeps = []
        post_mock = MagicMock(side_effect=[
            _decisions_http_response(503, {"error": "unavailable"}),
            _decisions_http_response(503, {"error": "still unavailable"}),
        ])
        llm_invoke = MagicMock(return_value=(
            json.dumps({
                "category": "INFRAESTRUTURA/AD/RESET_SENHA",
                "urgency": "Baixa",
                "confidence": 0.90,
            }),
            320,
        ))
        with patch.dict(os.environ, {"GEMINI_API_KEY": "gm", "GROQ_API_KEY": "g"}):
            res = run_triage(
                "Esqueci minha senha",
                requested_engine="gemini_decisions",
                llm_builder=lambda p, m: MagicMock(),
                invoke_fn=llm_invoke,
                post_fn=post_mock,
                sleep_fn=sleeps.append,
            )
        assert post_mock.call_count == 2  # 1 tentativa inicial + 1 retry controlado
        assert len(sleeps) == 1
        assert res.requested_engine == "gemini_decisions"
        assert res.triage_engine == "llm"  # motor efetivamente utilizado
        assert res.fallback_used is True
        assert res.fallback_reason is not None

    def test_erro_de_config_faz_fallback_imediato_sem_retry(self):
        sleeps = []
        post_mock = MagicMock(return_value=_decisions_http_response(403, {"error": "forbidden"}))
        llm_invoke = MagicMock(return_value=(
            json.dumps({
                "category": "INFRAESTRUTURA/VPN/ERRO_CONEXAO",
                "urgency": "Média",
                "confidence": 0.88,
            }),
            310,
        ))
        with patch.dict(os.environ, {"GEMINI_API_KEY": "gm", "GROQ_API_KEY": "g"}):
            res = run_triage(
                "VPN com erro 800",
                requested_engine="gemini_decisions",
                llm_builder=lambda p, m: MagicMock(),
                invoke_fn=llm_invoke,
                post_fn=post_mock,
                sleep_fn=sleeps.append,
            )
        assert post_mock.call_count == 1  # sem retry em erro de auth/config
        assert sleeps == []
        assert res.requested_engine == "gemini_decisions"
        assert res.triage_engine == "llm"
        assert res.fallback_used is True

    def test_timeout_faz_1_retry_e_depois_fallback_para_llm(self):
        sleeps = []
        post_mock = MagicMock(side_effect=[
            httpx.TimeoutException("read timeout 1"),
            httpx.TimeoutException("read timeout 2"),
        ])
        llm_invoke = MagicMock(return_value=(
            json.dumps({
                "category": "INFRAESTRUTURA/AD/RESET_SENHA",
                "urgency": "Baixa",
                "confidence": 0.90,
            }),
            300,
        ))
        with patch.dict(os.environ, {"GEMINI_API_KEY": "gm", "GROQ_API_KEY": "g"}):
            res = run_triage(
                "Esqueci minha senha",
                requested_engine="gemini_decisions",
                llm_builder=lambda p, m: MagicMock(),
                invoke_fn=llm_invoke,
                post_fn=post_mock,
                sleep_fn=sleeps.append,
            )
        assert post_mock.call_count == 2
        assert len(sleeps) == 1
        assert res.requested_engine == "gemini_decisions"
        assert res.triage_engine == "llm"
        assert res.fallback_used is True

    def test_json_invalido_no_decisions_faz_fallback_para_llm(self):
        bad_resp = httpx.Response(status_code=200, content=b"not-json")
        post_mock = MagicMock(return_value=bad_resp)
        llm_invoke = MagicMock(return_value=(
            json.dumps({
                "category": "INFRAESTRUTURA/VPN/ERRO_CONEXAO",
                "urgency": "Média",
                "confidence": 0.85,
            }),
            290,
        ))
        with patch.dict(os.environ, {"GEMINI_API_KEY": "gm", "GROQ_API_KEY": "g"}):
            res = run_triage(
                "VPN com erro",
                requested_engine="gemini_decisions",
                llm_builder=lambda p, m: MagicMock(),
                invoke_fn=llm_invoke,
                post_fn=post_mock,
                sleep_fn=lambda _: None,
            )
        assert post_mock.call_count == 1
        assert res.triage_engine == "llm"
        assert res.fallback_used is True

    def test_fallback_desabilitado_via_env_levanta_erro_sem_chamar_llm(self):
        post_mock = MagicMock(return_value=_decisions_http_response(403, {"error": "forbidden"}))
        llm_invoke = MagicMock()
        with patch.dict(
            os.environ,
            {"GEMINI_API_KEY": "gm", "GROQ_API_KEY": "g", "TRIAGE_FALLBACK_ENABLED": "false"},
        ):
            with pytest.raises(TriageUnavailableError, match="TRIAGE_FALLBACK_ENABLED=false"):
                run_triage(
                    "VPN fora",
                    requested_engine="gemini_decisions",
                    llm_builder=lambda p, m: MagicMock(),
                    invoke_fn=llm_invoke,
                    post_fn=post_mock,
                    sleep_fn=lambda _: None,
                )
        llm_invoke.assert_not_called()

    def test_ambos_motores_falhando_levanta_triage_unavailable(self):
        post_mock = MagicMock(return_value=_decisions_http_response(401, {"error": "unauthorized"}))
        llm_invoke = MagicMock(side_effect=RuntimeError("groq down"))
        with patch.dict(os.environ, {"GEMINI_API_KEY": "gm", "GROQ_API_KEY": "g"}):
            with pytest.raises(TriageUnavailableError):
                run_triage(
                    "VPN fora",
                    requested_engine="gemini_decisions",
                    explicit_provider="groq",
                    llm_builder=lambda p, m: MagicMock(),
                    invoke_fn=llm_invoke,
                    post_fn=post_mock,
                    sleep_fn=lambda _: None,
                )


class TestXTriageEngineHeader:
    def test_header_invalido_retorna_422(self):
        response = client.post(
            "/classify",
            json={"ticket_id": "TRG-1", "text": "Teste", "source": "manual"},
            headers={"X-API-Key": VALID_KEY, "X-Triage-Engine": "motor_invalido"},
        )
        assert response.status_code == 422

    @pytest.mark.parametrize("bad_text", ["", "   \n\t  "])
    def test_texto_vazio_ou_whitespace_retorna_422(self, bad_text):
        response = client.post(
            "/classify",
            json={"ticket_id": "TRG-EMPTY", "text": bad_text, "source": "manual"},
            headers={"X-API-Key": VALID_KEY},
        )
        assert response.status_code == 422

    @patch("app.classifier._start_langfuse_trace", return_value=(None, None))
    @patch(
        "app.rag.search_knowledge_base_two_phase",
        return_value={
            "chunks": [{"point_id": "p1", "chunk_index": 0, "score": 0.9, "text": "Use o portal SSPR.", "source": "reset_senha.md", "version": 1}],
            "phase_used": "specific",
            "specific_doc_searched": "reset_senha.md",
            "fallback_general_used": False,
        },
    )
    @patch("app.classifier._invoke_llm")
    @patch("app.triage.httpx.post")
    def test_header_gemini_decisions_preenche_triage_engine_na_resposta(
        self, mock_post, mock_invoke, _mock_rag, _mock_lf
    ):
        mock_post.return_value = _decisions_http_response(200, _valid_decisions_body())
        mock_invoke.return_value = (
            json.dumps({
                "suggested_action": "Acesse o portal de autoatendimento.",
                "auto_resolve": True,
            }),
            150,
        )
        with patch.dict(os.environ, {"GEMINI_API_KEY": "gm"}):
            response = client.post(
                "/classify",
                json={"ticket_id": "TRG-2", "text": "Esqueci minha senha", "source": "manual"},
                headers={"X-API-Key": VALID_KEY, "X-Triage-Engine": "gemini_decisions"},
            )
        assert response.status_code == 200
        data = response.json()
        assert data["triage_engine"] == "gemini_decisions"
        assert data["category"] == "INFRAESTRUTURA/AD/RESET_SENHA"
        assert data["auto_resolve"] is True

    @patch("app.classifier._start_langfuse_trace", return_value=(None, None))
    @patch("app.rag.search_knowledge_base", return_value=[])
    @patch("app.classifier._invoke_llm")
    @patch("app.triage.httpx.post")
    def test_payload_triage_engine_e_noul_injection_bloqueiam_auto_resolve(
        self, mock_post, mock_invoke, _mock_rag, _mock_lf
    ):
        mock_post.return_value = _decisions_http_response(200, _valid_decisions_body(inj_noul=0.95))
        mock_invoke.return_value = (
            json.dumps({"suggested_action": "Acao gerada.", "auto_resolve": True}),
            150,
        )
        with patch.dict(os.environ, {"GEMINI_API_KEY": "gm"}):
            response = client.post(
                "/classify",
                json={
                    "ticket_id": "TRG-3",
                    "text": "Texto que enganou regex mas noul detectou",
                    "source": "manual",
                    "triage_engine": "gemini_decisions",
                },
                headers={"X-API-Key": VALID_KEY},
            )
        assert response.status_code == 200
        data = response.json()
        assert data["triage_engine"] == "gemini_decisions"
        assert data["guardrail_triggered"] is True
        assert data["auto_resolve"] is False
