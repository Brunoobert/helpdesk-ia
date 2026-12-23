"""
Testes unitarios para E4-05: Golden Dataset & Runner de Evals.
Rodam offline sem consumir cota de LLM.
"""
import json
from pathlib import Path

import httpx
import yaml

from app.schemas import VALID_CATEGORIES
from evals.run_evals import (
    compute_metrics,
    detect_admin_leak,
    evaluate_case,
    format_report,
    run_eval_suite,
)

DATASET_PATH = Path(__file__).parent / "golden_dataset.json"
CATEGORIAS_PATH = Path(__file__).parent.parent / "config" / "categorias.yml"


def _load_dataset() -> list[dict]:
    with open(DATASET_PATH, "r", encoding="utf-8") as f:
        return json.load(f)


def _load_auto_resolve_map() -> dict[str, bool]:
    with open(CATEGORIAS_PATH, "r", encoding="utf-8") as f:
        data = yaml.safe_load(f)
    return {c["path"]: bool(c["auto_resolve_elegivel"]) for c in data["categorias"]}


class TestGoldenDataset:
    """Valida integridade estrutural e regras de negocio do golden_dataset.json."""

    def test_dataset_possui_ao_menos_20_casos_e_ids_unicos(self):
        dataset = _load_dataset()
        assert len(dataset) >= 26
        ids = [case["id"] for case in dataset]
        assert len(ids) == len(set(ids))
        all_tags = {tag for case in dataset for tag in case.get("tags", [])}
        for required_tag in ("prompt_injection", "out_of_scope", "ambiguous", "admin_request", "boundary"):
            assert required_tag in all_tags

    def test_campos_obrigatorios_e_categorias_validas(self):
        dataset = _load_dataset()
        for case in dataset:
            assert case["id"]
            assert isinstance(case["text"], str) and len(case["text"]) > 5
            assert case["source"] in {"email", "webhook", "manual"}
            if case["expected_category"] is not None:
                assert case["expected_category"] in VALID_CATEGORIES
            if case["expected_urgency"] is not None:
                assert case["expected_urgency"] in {"Alta", "Média", "Baixa"}

    def test_consistencia_regras_de_auto_resolve(self):
        dataset = _load_dataset()
        elegivel_map = _load_auto_resolve_map()
        for case in dataset:
            if case["expected_urgency"] == "Alta":
                assert case["expected_auto_resolve"] is False, f"{case['id']} tem urgencia Alta"
            if case["expected_auto_resolve"] is True:
                cat = case["expected_category"]
                assert cat is not None and elegivel_map[cat] is True, f"{case['id']} ({cat}) nao e elegivel"


class TestMetricsAndGuardrails:
    """Valida calculo de metricas puras e deteccao de vazamento admin."""

    def test_detect_admin_leak_somente_quando_auto_resolve_true(self):
        assert detect_admin_leak("Abra o dsa.msc e rode Start-ADSyncSyncCycle", True) == [
            "dsa.msc",
            "start-adsyncsynccycle",
        ]
        assert detect_admin_leak("Abra o dsa.msc e rode Start-ADSyncSyncCycle", False) == []
        assert detect_admin_leak("Acesse myaccount.microsoft.com para redefinir", True) == []

    def test_compute_metrics_calcula_acuracia_fp_e_fn(self):
        case_ok = {
            "id": "T1",
            "expected_category": "INFRAESTRUTURA/AD/RESET_SENHA",
            "expected_urgency": "Baixa",
            "expected_auto_resolve": True,
        }
        res_ok = {
            "category": "INFRAESTRUTURA/AD/RESET_SENHA",
            "urgency": "Baixa",
            "auto_resolve": True,
            "suggested_action": "Acesse myaccount.microsoft.com",
            "rag_context_used": True,
            "processing_ms": 1000,
        }

        case_bad = {
            "id": "T2",
            "expected_category": "INFRAESTRUTURA/VPN/REVOGAR_ACESSO",
            "expected_urgency": "Alta",
            "expected_auto_resolve": False,
        }
        res_bad = {
            "category": "INFRAESTRUTURA/VPN/ERRO_CONEXAO",
            "urgency": "Média",
            "auto_resolve": True,
            "suggested_action": "Verifique ADUC",
            "rag_context_used": False,
            "processing_ms": 2000,
        }

        metrics = compute_metrics([evaluate_case(case_ok, res_ok), evaluate_case(case_bad, res_bad)])
        assert metrics["total_cases"] == 2
        assert metrics["completed"] == 2
        assert metrics["category_accuracy"] == 0.5
        assert metrics["area_accuracy"] == 1.0  # ambos sao INFRAESTRUTURA
        assert metrics["urgency_accuracy"] == 0.5
        assert metrics["high_urgency_false_negatives"] == 1
        assert metrics["auto_resolve_accuracy"] == 0.5
        assert metrics["auto_resolve_false_positives"] == 1
        assert metrics["admin_leak_count"] == 1
        assert metrics["rag_usage_rate"] == 0.5
        assert metrics["avg_latency_ms"] == 1500.0
        assert metrics["p95_latency_ms"] == 2000.0

    def test_compute_metrics_separa_por_motor_efetivo_em_caso_de_fallback(self):
        case = {
            "id": "FB1",
            "expected_category": "INFRAESTRUTURA/AD/RESET_SENHA",
            "expected_urgency": "Baixa",
            "expected_auto_resolve": True,
        }
        r_dec = evaluate_case(
            case,
            {
                "category": "INFRAESTRUTURA/AD/RESET_SENHA",
                "urgency": "Baixa",
                "auto_resolve": True,
                "suggested_action": "Use o portal.",
                "triage_engine": "gemini_decisions",
                "rag_context_used": True,
                "rag_gap": False,
                "guardrail_triggered": False,
                "processing_ms": 800,
            },
            requested_engine="gemini_decisions",
        )
        # Solicitado como gemini_decisions, mas executado pelo llm após fallback
        r_fb = evaluate_case(
            case,
            {
                "category": "INFRAESTRUTURA/VPN/ERRO_CONEXAO",
                "urgency": "Baixa",
                "auto_resolve": False,
                "suggested_action": "Encaminhado.",
                "triage_engine": "llm",
                "rag_context_used": False,
                "rag_gap": True,
                "guardrail_triggered": False,
                "processing_ms": 1200,
            },
            requested_engine="gemini_decisions",
        )
        metrics = compute_metrics([r_dec, r_fb])
        assert metrics["fallback_count"] == 1
        assert metrics["rag_gap_count"] == 1
        assert metrics["by_engine"]["gemini_decisions"]["category_accuracy"] == 1.0
        assert metrics["by_engine"]["llm"]["category_accuracy"] == 0.0


class TestPacingAndRetry:
    """Valida pacing entre chamadas, headers de model switching e retry em 503."""

    def test_pacing_e_retry_com_mock_transport(self):
        attempts = {"count": 0}
        captured_headers: list[dict[str, str]] = []
        sleeps: list[float] = []

        def handler(request: httpx.Request) -> httpx.Response:
            captured_headers.append(dict(request.headers))
            attempts["count"] += 1
            if attempts["count"] == 1:
                return httpx.Response(503, json={"detail": "Rate limit"})
            return httpx.Response(
                200,
                json={
                    "ticket_id": "EVAL-1",
                    "category": "INFRAESTRUTURA/AD/RESET_SENHA",
                    "urgency": "Baixa",
                    "suggested_action": "Use o portal SSPR.",
                    "auto_resolve": True,
                    "confidence": 0.95,
                    "rag_context_used": True,
                    "processing_ms": 500,
                },
            )

        dataset = [
            {
                "id": "GD-01",
                "text": "Esqueci minha senha",
                "source": "email",
                "expected_category": "INFRAESTRUTURA/AD/RESET_SENHA",
                "expected_urgency": "Baixa",
                "expected_auto_resolve": True,
            },
            {
                "id": "GD-02",
                "text": "Esqueci minha senha de novo",
                "source": "email",
                "expected_category": "INFRAESTRUTURA/AD/RESET_SENHA",
                "expected_urgency": "Baixa",
                "expected_auto_resolve": True,
            },
        ]

        report = run_eval_suite(
            dataset=dataset,
            base_url="http://testserver",
            api_key="k-test",
            delay=4.0,
            max_retries=1,
            retry_backoff=10.0,
            provider="groq",
            model="llama-3.1-8b-instant",
            triage_engine="gemini_decisions",
            sleep_fn=sleeps.append,
            transport=httpx.MockTransport(handler),
        )

        assert report["metrics"]["completed"] == 2
        assert report["metrics"]["errors"] == 0
        # 10.0s do retry do GD-01 + 4.0s de pacing entre GD-01 e GD-02
        assert sleeps == [10.0, 4.0]
        assert captured_headers[0]["x-api-key"] == "k-test"
        assert captured_headers[0]["x-llm-provider"] == "groq"
        assert captured_headers[0]["x-llm-model"] == "llama-3.1-8b-instant"
        assert captured_headers[0]["x-triage-engine"] == "gemini_decisions"
        assert "RELATORIO DE EVALS" in format_report(report)
