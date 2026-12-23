"""
Testes unitarios para E4-11: RAG Controlado (2 fases), Groundedness-First,
tabela de 4 estados (rag_context_used vs rag_gap) e spans no Langfuse.
Rodam 100% offline.
"""
import json
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from app.classifier import HUMAN_ESCALATION_MESSAGE, classify_ticket
from app.guardrails import SAFE_ESCALATION_MESSAGE
from app.rag import search_knowledge_base, search_knowledge_base_two_phase
from app.schemas import TicketInput


FAKE_CHUNK = {
    "point_id": "pt-123",
    "chunk_index": 0,
    "score": 0.88,
    "text": "Acesse https://myaccount.microsoft.com e clique em Esqueci minha senha.",
    "source": "reset_senha.md",
    "version": 2,
    "created_at": "2026-10-07T00:00:00+00:00",
}


class TestRAGTwoPhaseAndMetadata:
    @patch("app.rag.qdrant_client")
    @patch("app.rag.embeddings_model")
    def test_search_retorna_point_id_chunk_index_e_aplica_filtro_source(self, mock_emb, mock_qdrant):
        mock_emb.embed_query.return_value = [0.1] * 10
        hit = SimpleNamespace(
            id="uuid-ponto-1",
            score=0.91,
            payload={
                "text": "Passo 1 do reset",
                "source": "reset_senha.md",
                "chunk_index": 3,
                "version": 2,
                "created_at": "2026-10-07T00:00:00+00:00",
            },
        )
        mock_qdrant.query_points.return_value = SimpleNamespace(points=[hit])

        results = search_knowledge_base("esqueci senha", top_k=2, source="reset_senha.md")
        assert len(results) == 1
        assert results[0]["point_id"] == "uuid-ponto-1"
        assert results[0]["chunk_index"] == 3
        assert results[0]["version"] == 2

        qfilter = mock_qdrant.query_points.call_args.kwargs["query_filter"]
        keys = {c.key: c.match.value for c in qfilter.must}
        assert keys == {"is_active": True, "source": "reset_senha.md"}

    @patch("app.rag.search_knowledge_base")
    def test_two_phase_usa_fase_especifica_quando_encontra_chunk_relevante(self, mock_search):
        mock_search.return_value = [FAKE_CHUNK]
        res = search_knowledge_base_two_phase("esqueci senha", documento_referencia="reset_senha.md")
        assert res["phase_used"] == "specific"
        assert res["fallback_general_used"] is False
        assert len(res["chunks"]) == 1
        mock_search.assert_called_once_with("esqueci senha", top_k=4, source="reset_senha.md")

    @patch("app.rag.search_knowledge_base")
    def test_two_phase_descarta_chunk_de_cabecalho_quando_ha_secoes(self, mock_search):
        header_chunk = {
            "point_id": "pt-hdr",
            "chunk_index": 0,
            "score": 0.72,
            "text": "# Reset de Senha - Público-alvo: Equipe de Helpdesk (Nível 1)",
            "source": "reset_senha.md",
            "version": 1,
            "secao": None,
        }
        sspr_chunk = dict(FAKE_CHUNK, chunk_index=1, secao="1. Self-Service vs. Abertura de Chamado")
        mock_search.return_value = [header_chunk, sspr_chunk]
        res = search_knowledge_base_two_phase("esqueci senha", documento_referencia="reset_senha.md")
        assert [c["chunk_index"] for c in res["chunks"]] == [1]

    @patch("app.rag.search_knowledge_base")
    def test_two_phase_faz_fallback_para_busca_geral_quando_especifica_nao_atinge_threshold(self, mock_search):
        low_hit = dict(FAKE_CHUNK, score=0.35)
        mock_search.side_effect = [[low_hit], [FAKE_CHUNK]]
        res = search_knowledge_base_two_phase("problema", documento_referencia="outro.md")
        assert res["phase_used"] == "general"
        assert res["fallback_general_used"] is True
        assert len(res["chunks"]) == 1
        assert mock_search.call_count == 2
        assert mock_search.call_args_list[0].kwargs["source"] == "outro.md"
        assert mock_search.call_args_list[1].kwargs["source"] is None


class TestStage2ConditionalAndFourStates:
    @patch("app.classifier._start_langfuse_trace", return_value=(None, None))
    @patch("app.rag.search_knowledge_base_two_phase")
    @patch("app.classifier._invoke_llm")
    def test_estado_1_escalado_pula_rag_e_pula_gerador(self, mock_invoke, mock_rag, _mock_lf):
        # Categoria não elegível para auto_resolve
        mock_invoke.return_value = (
            json.dumps({
                "category": "INFRAESTRUTURA/VPN/ERRO_CONEXAO",
                "urgency": "Média",
                "confidence": 0.95,
            }),
            300,
        )
        result = classify_ticket(TicketInput(ticket_id="E11-1", text="Erro 809 na VPN", source="manual"))
        assert result.auto_resolve is False
        assert result.rag_context_used is False
        assert result.rag_gap is False
        assert result.suggested_action == HUMAN_ESCALATION_MESSAGE
        mock_rag.assert_not_called()
        assert mock_invoke.call_count == 1  # Apenas Etapa 1 (triagem), zero geração!

    @patch("app.classifier._start_langfuse_trace")
    @patch("app.rag.search_knowledge_base_two_phase")
    @patch("app.classifier._invoke_llm")
    def test_estado_2_candidato_com_rag_gera_orientacao_e_registra_spans(self, mock_invoke, mock_rag, mock_lf):
        fake_trace = MagicMock()
        mock_lf.return_value = (fake_trace, None)
        mock_rag.return_value = {
            "chunks": [FAKE_CHUNK],
            "phase_used": "specific",
            "specific_doc_searched": "reset_senha.md",
            "fallback_general_used": False,
        }
        mock_invoke.side_effect = [
            (json.dumps({"category": "INFRAESTRUTURA/AD/RESET_SENHA", "urgency": "Baixa", "confidence": 0.95}), 300),
            ("Olá! Acesse https://myaccount.microsoft.com para redefinir sua senha.", 180),
        ]

        result = classify_ticket(TicketInput(ticket_id="E11-2", text="Esqueci minha senha", source="email"))
        assert result.auto_resolve is True
        assert result.rag_context_used is True
        assert result.rag_gap is False
        assert "myaccount.microsoft.com" in result.suggested_action
        assert mock_invoke.call_count == 2

        span_names = [call.kwargs["name"] for call in fake_trace.span.call_args_list]
        assert span_names == ["stage1_triage", "stage2_rag", "stage2_generate_action"]
        trace_meta = fake_trace.update.call_args.kwargs["metadata"]
        assert trace_meta["rag_chunks"][0]["point_id"] == "pt-123"
        assert trace_meta["rag_chunks"][0]["version"] == 2

    @patch("app.classifier._start_langfuse_trace", return_value=(None, None))
    @patch("app.rag.search_knowledge_base_two_phase")
    @patch("app.classifier._invoke_llm")
    def test_estado_3_candidato_sem_documentacao_ativa_rag_gap(self, mock_invoke, mock_rag, _mock_lf):
        mock_rag.return_value = {
            "chunks": [],
            "phase_used": "none",
            "specific_doc_searched": "reset_senha.md",
            "fallback_general_used": True,
        }
        mock_invoke.return_value = (
            json.dumps({"category": "INFRAESTRUTURA/AD/RESET_SENHA", "urgency": "Baixa", "confidence": 0.95}),
            300,
        )
        result = classify_ticket(TicketInput(ticket_id="E11-3", text="Esqueci minha senha", source="email"))
        assert result.auto_resolve is False
        assert result.rag_context_used is False
        assert result.rag_gap is True
        assert result.suggested_action == SAFE_ESCALATION_MESSAGE
        assert mock_invoke.call_count == 1  # Não chama gerador sem documentação!

    @patch("app.classifier._start_langfuse_trace", return_value=(None, None))
    @patch("app.rag.search_knowledge_base_two_phase")
    @patch("app.classifier._invoke_llm")
    def test_falha_na_geracao_nao_improvisa_e_encaminha_para_humano(self, mock_invoke, mock_rag, _mock_lf):
        mock_rag.return_value = {
            "chunks": [FAKE_CHUNK],
            "phase_used": "specific",
            "specific_doc_searched": "reset_senha.md",
            "fallback_general_used": False,
        }
        mock_invoke.side_effect = [
            (json.dumps({"category": "INFRAESTRUTURA/AD/RESET_SENHA", "urgency": "Baixa", "confidence": 0.95}), 300),
            RuntimeError("Groq 500 durante geracao"),
        ]
        result = classify_ticket(TicketInput(ticket_id="E11-4", text="Esqueci minha senha", source="email"))
        assert result.auto_resolve is False
        assert result.rag_context_used is False
        assert result.rag_gap is False
        assert result.suggested_action == HUMAN_ESCALATION_MESSAGE

    @patch("app.classifier._start_langfuse_trace", return_value=(None, None))
    @patch("app.rag.search_knowledge_base_two_phase")
    @patch("app.classifier._invoke_llm")
    def test_sentinela_no_applicable_solution_converte_em_rag_gap_e_escalacao(self, mock_invoke, mock_rag, _mock_lf):
        mock_rag.return_value = {
            "chunks": [dict(FAKE_CHUNK, text="Guia de disco cheio", source="troubleshooting-disco-cheio-maquina-lenta.md")],
            "phase_used": "specific",
            "specific_doc_searched": "troubleshooting-disco-cheio-maquina-lenta.md",
            "fallback_general_used": False,
        }
        mock_invoke.side_effect = [
            (json.dumps({"category": "HELPDESK/SO/CORRIGIR_ERRO_WINDOWS", "urgency": "Média", "confidence": 0.93}), 300),
            ("NO_APPLICABLE_SOLUTION", 20),
        ]
        result = classify_ticket(TicketInput(ticket_id="E11-5", text="Tela azul CRITICAL_PROCESS_DIED", source="manual"))
        assert result.auto_resolve is False
        assert result.rag_context_used is False
        assert result.rag_gap is True
        assert result.suggested_action == HUMAN_ESCALATION_MESSAGE
