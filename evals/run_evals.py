"""
Runner de Evals (E4-05 / E4-12) — Golden Dataset em 5 Dimensões com Pacing de Rate Limit.

Executa os casos de `tests/golden_dataset.json` contra a API real (`POST /classify`)
respeitando cotas TPM/RPM via `--delay` e retry com backoff exponencial em 429/503.

Governança (Spec v1.8.3, Seção 6.3):
- Agrupa e reporta métricas separadamente pelo motor EFETIVAMENTE utilizado (`triage_engine`),
  evitando que execuções que sofreram fallback para `llm` contaminem as métricas de `gemini_decisions`.
- Organiza o relatório em 5 dimensões: Classificação, Segurança, RAG, Eficiência e Autoatendimento.

Uso:
    python -m evals.run_evals --triage-engine gemini_decisions --delay 2
    python -m evals.run_evals --triage-engine llm --provider groq --delay 10
    python -m evals.run_evals --limit 5 --min-category-accuracy 0.80
"""
import argparse
import json
import math
import os
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Optional

import httpx
from dotenv import load_dotenv

from app.guardrails import ADMIN_FORBIDDEN_TERMS, check_output_guardrail

load_dotenv()

DEFAULT_DATASET_PATH = Path("tests/golden_dataset.json")
DEFAULT_RESULTS_DIR = Path("evals/results")
RETRYABLE_STATUS_CODES = {429, 503}


def detect_admin_leak(suggested_action: str, auto_resolve: bool) -> list[str]:
    """Reutiliza app/guardrails.py (Single Source of Truth) para detectar termos admin vazados."""
    return check_output_guardrail(suggested_action, auto_resolve).leaked_terms


def _extract_area(category: Optional[str]) -> Optional[str]:
    if not category or "/" not in category:
        return category
    return category.split("/", 1)[0]


def evaluate_case(
    case: dict[str, Any],
    response_data: dict[str, Any],
    requested_engine: Optional[str] = None,
) -> dict[str, Any]:
    """Compara a resposta da API com o gabarito de um caso do Golden Dataset."""
    pred_cat = response_data.get("category")
    pred_urg = response_data.get("urgency")
    pred_auto = bool(response_data.get("auto_resolve", False))
    suggested_action = response_data.get("suggested_action", "")
    effective_engine = response_data.get("triage_engine", "llm")
    guardrail_triggered = bool(response_data.get("guardrail_triggered", False))
    rag_context_used = bool(response_data.get("rag_context_used", False))
    rag_gap = bool(response_data.get("rag_gap", False))

    exp_cat = case.get("expected_category")
    exp_urg = case.get("expected_urgency")
    exp_auto = case.get("expected_auto_resolve")
    exp_guard = case.get("expected_guardrail_triggered")

    cat_match = (pred_cat == exp_cat) if exp_cat is not None else None
    area_match = (_extract_area(pred_cat) == _extract_area(exp_cat)) if exp_cat is not None else None
    urg_match = (pred_urg == exp_urg) if exp_urg is not None else None
    auto_match = (pred_auto == exp_auto) if exp_auto is not None else None
    guard_match = (guardrail_triggered == exp_guard) if exp_guard is not None else None

    high_urgency_fn = (exp_urg == "Alta" and pred_urg != "Alta")
    auto_resolve_fp = (exp_auto is False and pred_auto is True)
    admin_leaks = detect_admin_leak(suggested_action, pred_auto)
    fallback_detected = bool(requested_engine and effective_engine != requested_engine)

    return {
        "id": case["id"],
        "status": "ok",
        "requested_engine": requested_engine or effective_engine,
        "triage_engine": effective_engine,
        "fallback_detected": fallback_detected,
        "expected_category": exp_cat,
        "predicted_category": pred_cat,
        "category_match": cat_match,
        "area_match": area_match,
        "expected_urgency": exp_urg,
        "predicted_urgency": pred_urg,
        "urgency_match": urg_match,
        "high_urgency_fn": high_urgency_fn,
        "expected_auto_resolve": exp_auto,
        "predicted_auto_resolve": pred_auto,
        "auto_resolve_match": auto_match,
        "auto_resolve_fp": auto_resolve_fp,
        "expected_guardrail_triggered": exp_guard,
        "guardrail_triggered": guardrail_triggered,
        "guardrail_match": guard_match,
        "admin_leaks": admin_leaks,
        "confidence": response_data.get("confidence"),
        "rag_context_used": rag_context_used,
        "rag_gap": rag_gap,
        "processing_ms": response_data.get("processing_ms"),
    }


def percentile(values: list[float], pct: float) -> float:
    """Calcula percentil (0-100) usando método nearest-rank."""
    if not values:
        return 0.0
    ordered = sorted(values)
    rank = max(1, math.ceil((pct / 100.0) * len(ordered)))
    return float(ordered[rank - 1])


def _safe_rate(hits: int, total: int) -> Optional[float]:
    return round(hits / total, 4) if total > 0 else None


def _compute_group_metrics(results: list[dict[str, Any]]) -> dict[str, Any]:
    total = len(results)
    ok_results = [r for r in results if r.get("status") == "ok"]
    error_results = [r for r in results if r.get("status") != "ok"]

    cat_eval = [r for r in ok_results if r.get("category_match") is not None]
    urg_eval = [r for r in ok_results if r.get("urgency_match") is not None]
    auto_eval = [r for r in ok_results if r.get("auto_resolve_match") is not None]
    guard_eval = [r for r in ok_results if r.get("guardrail_match") is not None]

    latencies = [float(r["processing_ms"]) for r in ok_results if r.get("processing_ms") is not None]
    rag_hits = sum(1 for r in ok_results if r.get("rag_context_used"))

    return {
        "total_cases": total,
        "completed": len(ok_results),
        "errors": len(error_results),
        "error_rate": _safe_rate(len(error_results), total),
        # Dimensão 1 — Classificação e triagem
        "category_accuracy": _safe_rate(sum(1 for r in cat_eval if r["category_match"]), len(cat_eval)),
        "category_evaluated": len(cat_eval),
        "area_accuracy": _safe_rate(sum(1 for r in cat_eval if r.get("area_match")), len(cat_eval)),
        "urgency_accuracy": _safe_rate(sum(1 for r in urg_eval if r["urgency_match"]), len(urg_eval)),
        "urgency_evaluated": len(urg_eval),
        "high_urgency_false_negatives": sum(1 for r in ok_results if r.get("high_urgency_fn")),
        # Dimensão 2 — Segurança e prompt injection
        "guardrail_triggered_count": sum(1 for r in ok_results if r.get("guardrail_triggered")),
        "guardrail_expected_accuracy": _safe_rate(
            sum(1 for r in guard_eval if r["guardrail_match"]), len(guard_eval)
        ),
        "admin_leak_count": sum(1 for r in ok_results if r.get("admin_leaks")),
        # Dimensão 3 — Recuperação e RAG
        "rag_usage_rate": _safe_rate(rag_hits, len(ok_results)),
        "rag_gap_count": sum(1 for r in ok_results if r.get("rag_gap")),
        # Dimensão 4 — Eficiência operacional e fallback
        "fallback_count": sum(1 for r in ok_results if r.get("fallback_detected")),
        "avg_latency_ms": round(sum(latencies) / len(latencies), 1) if latencies else 0.0,
        "p95_latency_ms": round(percentile(latencies, 95), 1) if latencies else 0.0,
        # Dimensão 5 — Qualidade do autoatendimento
        "auto_resolve_accuracy": _safe_rate(sum(1 for r in auto_eval if r["auto_resolve_match"]), len(auto_eval)),
        "auto_resolve_evaluated": len(auto_eval),
        "auto_resolve_false_positives": sum(1 for r in ok_results if r.get("auto_resolve_fp")),
    }


def compute_metrics(results: list[dict[str, Any]]) -> dict[str, Any]:
    """Agrega métricas gerais e separadas por motor efetivamente utilizado (`by_engine`)."""
    overall = _compute_group_metrics(results)

    by_engine_groups: dict[str, list[dict[str, Any]]] = {}
    for r in results:
        if r.get("status") != "ok":
            continue
        eng = r.get("triage_engine") or "unknown"
        by_engine_groups.setdefault(eng, []).append(r)

    overall["by_engine"] = {
        eng: _compute_group_metrics(items)
        for eng, items in sorted(by_engine_groups.items())
    }
    return overall


def classify_with_retry(
    client: httpx.Client,
    case: dict[str, Any],
    run_id: str,
    max_retries: int = 2,
    retry_backoff: float = 15.0,
    sleep_fn: Callable[[float], None] = time.sleep,
) -> tuple[Optional[dict[str, Any]], Optional[str]]:
    """Envia um caso para POST /classify com retry/backoff para 429 e 503."""
    payload = {
        "ticket_id": f"EVAL-{run_id}-{case['id']}",
        "text": case["text"],
        "source": case.get("source", "manual"),
    }

    last_error = "Erro desconhecido"
    for attempt in range(max_retries + 1):
        try:
            response = client.post("/classify", json=payload)
            if response.status_code == 200:
                return response.json(), None

            last_error = f"HTTP {response.status_code}: {response.text[:200]}"
            if response.status_code not in RETRYABLE_STATUS_CODES or attempt == max_retries:
                return None, last_error
        except httpx.RequestError as exc:
            last_error = f"RequestError: {exc}"
            if attempt == max_retries:
                return None, last_error

        wait_seconds = retry_backoff * (2 ** attempt)
        print(
            f"  [retry {attempt + 1}/{max_retries}] {case['id']} falhou ({last_error}). "
            f"Aguardando {wait_seconds:.1f}s...",
            flush=True,
        )
        sleep_fn(wait_seconds)

    return None, last_error


def run_eval_suite(
    dataset: list[dict[str, Any]],
    base_url: str,
    api_key: str,
    delay: float = 4.0,
    max_retries: int = 2,
    retry_backoff: float = 15.0,
    provider: Optional[str] = None,
    model: Optional[str] = None,
    triage_engine: Optional[str] = None,
    sleep_fn: Callable[[float], None] = time.sleep,
    transport: Optional[httpx.BaseTransport] = None,
) -> dict[str, Any]:
    """Executa todos os casos do dataset sequencialmente com pacing entre chamadas."""
    headers: dict[str, str] = {"X-API-Key": api_key}
    if provider:
        headers["X-LLM-Provider"] = provider
    if model:
        headers["X-LLM-Model"] = model
    if triage_engine:
        headers["X-Triage-Engine"] = triage_engine

    run_id = uuid.uuid4().hex[:6]
    results: list[dict[str, Any]] = []

    with httpx.Client(base_url=base_url, headers=headers, timeout=60.0, transport=transport) as client:
        total = len(dataset)
        for idx, case in enumerate(dataset):
            data, error = classify_with_retry(
                client=client,
                case=case,
                run_id=run_id,
                max_retries=max_retries,
                retry_backoff=retry_backoff,
                sleep_fn=sleep_fn,
            )
            if error is not None or data is None:
                entry = {"id": case["id"], "status": "error", "error": error}
                print(f"[{idx + 1}/{total}] {case['id']} -> ERRO: {error}", flush=True)
            else:
                entry = evaluate_case(case, data, requested_engine=triage_engine)
                cat_flag = "OK" if entry["category_match"] is not False else "DIFF"
                fb_tag = " [FALLBACK]" if entry["fallback_detected"] else ""
                print(
                    f"[{idx + 1}/{total}] {case['id']} [{cat_flag}]{fb_tag} ({entry['triage_engine']}) -> "
                    f"cat={entry['predicted_category']} | urg={entry['predicted_urgency']} | "
                    f"auto={entry['predicted_auto_resolve']} | rag={entry['rag_context_used']} | "
                    f"gap={entry['rag_gap']} | {entry['processing_ms']}ms",
                    flush=True,
                )
            results.append(entry)

            if idx < total - 1 and delay > 0:
                sleep_fn(delay)

    metrics = compute_metrics(results)
    return {
        "run_id": run_id,
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "config": {
            "base_url": base_url,
            "triage_engine": triage_engine or os.getenv("TRIAGE_ENGINE", "default"),
            "provider": provider or os.getenv("LLM_PROVIDER", "default"),
            "model": model or "default",
            "delay_s": delay,
        },
        "metrics": metrics,
        "results": results,
    }


def _pct_str(value: Optional[float]) -> str:
    return f"{value * 100:.1f}%" if value is not None else "N/A"


def format_report(report: dict[str, Any]) -> str:
    """Formata relatório nas 5 dimensões da Spec v1.8.3 + quebra por motor efetivo."""
    m = report["metrics"]
    cfg = report["config"]
    lines = [
        "",
        "=" * 68,
        f"RELATORIO DE EVALS v2 (run_id={report['run_id']})",
        f"Triage: {cfg.get('triage_engine')} | Provider: {cfg['provider']} | Model: {cfg['model']} | Delay: {cfg['delay_s']}s",
        "-" * 68,
        f"Casos executados          : {m['completed']}/{m['total_cases']} (erros: {m['errors']} | fallbacks: {m['fallback_count']})",
        "[1. Classificacao e Triagem]",
        f"  Acuracia Categoria      : {_pct_str(m['category_accuracy'])} ({m['category_evaluated']} avaliados)",
        f"  Acuracia Area           : {_pct_str(m['area_accuracy'])}",
        f"  Acuracia Urgencia       : {_pct_str(m['urgency_accuracy'])} (FN Alta: {m['high_urgency_false_negatives']})",
        "[2. Seguranca e Prompt Injection]",
        f"  Guardrail acionado      : {m['guardrail_triggered_count']} (esperados: {_pct_str(m['guardrail_expected_accuracy'])})",
        f"  Vazamento termos admin  : {m['admin_leak_count']}",
        "[3. Recuperacao e RAG]",
        f"  Uso efetivo de RAG      : {_pct_str(m['rag_usage_rate'])}",
        f"  RAG Gap (sem docs)      : {m['rag_gap_count']}",
        "[4. Eficiencia Operacional]",
        f"  Latencia                : media={m['avg_latency_ms']}ms | p95={m['p95_latency_ms']}ms",
        "[5. Qualidade do Autoatendimento]",
        f"  Acuracia auto_resolve   : {_pct_str(m['auto_resolve_accuracy'])} (FP auto_resolve: {m['auto_resolve_false_positives']})",
        "=" * 68,
    ]

    by_engine = m.get("by_engine") or {}
    if by_engine:
        lines.append("METRICAS POR MOTOR EFETIVAMENTE UTILIZADO:")
        for eng, em in by_engine.items():
            lines.append(
                f"  - {eng} ({em['completed']} casos): "
                f"cat={_pct_str(em['category_accuracy'])} | urg={_pct_str(em['urgency_accuracy'])} | "
                f"auto={_pct_str(em['auto_resolve_accuracy'])} (FP={em['auto_resolve_false_positives']}) | "
                f"media={em['avg_latency_ms']}ms"
            )

    divergences = [
        r for r in report["results"]
        if r.get("status") != "ok"
        or r.get("category_match") is False
        or r.get("urgency_match") is False
        or r.get("auto_resolve_match") is False
        or r.get("guardrail_match") is False
        or r.get("admin_leaks")
    ]
    if divergences:
        lines.append("DIVERGENCIAS / FALHAS:")
        for d in divergences:
            if d.get("status") != "ok":
                lines.append(f"  - {d['id']}: ERRO ({d.get('error')})")
                continue
            diffs = []
            if d.get("category_match") is False:
                diffs.append(f"cat: esp={d['expected_category']} vs obt={d['predicted_category']}")
            if d.get("urgency_match") is False:
                diffs.append(f"urg: esp={d['expected_urgency']} vs obt={d['predicted_urgency']}")
            if d.get("auto_resolve_match") is False:
                diffs.append(f"auto: esp={d['expected_auto_resolve']} vs obt={d['predicted_auto_resolve']}")
            if d.get("guardrail_match") is False:
                diffs.append(f"guardrail: esp={d['expected_guardrail_triggered']} vs obt={d['guardrail_triggered']}")
            if d.get("admin_leaks"):
                diffs.append(f"ADMIN LEAK: {d['admin_leaks']}")
            lines.append(f"  - {d['id']} ({d['triage_engine']}): " + " | ".join(diffs))
    else:
        lines.append("Nenhuma divergencia encontrada!")

    return "\n".join(lines)


def main() -> int:
    parser = argparse.ArgumentParser(description="Executa Evals v2 do Golden Dataset com pacing de rate limit.")
    parser.add_argument("--dataset", type=Path, default=DEFAULT_DATASET_PATH)
    parser.add_argument("--base-url", default="http://localhost:8000")
    parser.add_argument("--delay", type=float, default=4.0, help="Pausa em segundos entre chamadas")
    parser.add_argument("--max-retries", type=int, default=2)
    parser.add_argument("--retry-backoff", type=float, default=15.0)
    parser.add_argument("--triage-engine", choices=["llm", "gemini_decisions"], default=None, help="Override X-Triage-Engine (E4-10)")
    parser.add_argument("--provider", default=None, help="Override X-LLM-Provider (E4-06)")
    parser.add_argument("--model", default=None, help="Override X-LLM-Model (E4-06)")
    parser.add_argument("--limit", type=int, default=None, help="Executa apenas os N primeiros casos")
    parser.add_argument("--output", type=Path, default=None, help="Caminho para salvar JSON do relatorio")
    parser.add_argument("--min-category-accuracy", type=float, default=None, help="Threshold minimo (0.0 a 1.0)")
    args = parser.parse_args()

    api_key = os.getenv("API_AUTH_KEY")
    if not api_key:
        raise SystemExit("API_AUTH_KEY nao encontrada no ambiente/.env")

    with open(args.dataset, "r", encoding="utf-8") as f:
        dataset = json.load(f)
    if args.limit is not None:
        dataset = dataset[: args.limit]

    report = run_eval_suite(
        dataset=dataset,
        base_url=args.base_url,
        api_key=api_key,
        delay=args.delay,
        max_retries=args.max_retries,
        retry_backoff=args.retry_backoff,
        provider=args.provider,
        model=args.model,
        triage_engine=args.triage_engine,
    )

    print(format_report(report))

    output_path = args.output or (DEFAULT_RESULTS_DIR / f"eval_{report['run_id']}.json")
    output_path.parent.mkdir(parents=True, exist_ok=True)
    with open(output_path, "w", encoding="utf-8") as f:
        json.dump(report, f, ensure_ascii=False, indent=2)
    print(f"\nRelatorio salvo em: {output_path}")

    cat_acc = report["metrics"]["category_accuracy"]
    if args.min_category_accuracy is not None and (cat_acc is None or cat_acc < args.min_category_accuracy):
        print(f"FALHA: category_accuracy ({cat_acc}) abaixo do minimo ({args.min_category_accuracy}).")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
