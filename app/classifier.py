import json
import math
import os
import re
import time
import uuid
from typing import Any, Optional

from dotenv import load_dotenv
from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import HumanMessage, SystemMessage

from app.guardrails import SAFE_ESCALATION_MESSAGE, check_input_guardrail, check_output_guardrail
from app.observability import CONFIDENCE_SCORE_NAME, get_langfuse
from app.prompts import CATEGORIES_METADATA, CLASSIFY_SYSTEM_PROMPT, USER_RESOLUTION_SYSTEM_PROMPT
from app.schemas import ClassificationResult, TicketInput
from app.triage import TriageUnavailableError, run_triage

# Mensagem cordial padrão quando o chamado é encaminhado para atendimento humano (Spec v1.8.3, Seção 1.4)
HUMAN_ESCALATION_MESSAGE = (
    "Recebemos sua solicitação e vamos encaminhá-la para nossa equipe de suporte, "
    "que poderá analisar o caso e ajudar você."
)
NO_APPLICABLE_SOLUTION_SENTINEL = "NO_APPLICABLE_SOLUTION"
EMBEDDING_MODEL_NAME = "models/gemini-embedding-001"
from sqlalchemy.orm import Session

load_dotenv()

_llm: BaseChatModel | None = None


class LLMUnavailableError(Exception):
    """Raised when the LLM API is unavailable or times out."""


def _start_langfuse_trace(trace_id: str, ticket: TicketInput):
    """
    E4-04 — Cria o trace no Langfuse com um ID CONHECIDO por nós.

    Antes, o CallbackHandler gerava um trace_id aleatório e nunca sabíamos qual era.
    Sem o ID, é impossível anexar o feedback humano (score) depois.
    Agora usamos o mesmo UUID da linha em `ticket_logs.id`, criando a ponte:
        ticket_logs.id  ==  Langfuse trace.id

    Retorna (trace, callbacks) — ambos None se o Langfuse estiver desativado.
    """
    client = get_langfuse()
    if client is None:
        return None, None
    try:
        trace = client.trace(
            id=trace_id,
            name="classify_ticket",
            input={"ticket_id": ticket.ticket_id, "text": ticket.text, "source": ticket.source},
            metadata={
                "ticket_id": ticket.ticket_id,
                "llm_provider": ticket.llm_provider or os.getenv("LLM_PROVIDER", "gemini"),
                "llm_model": ticket.llm_model or "default",
            },
            tags=["classify", ticket.source],
        )
        # O handler LangChain "pendura" a chamada do LLM (generation) dentro deste trace,
        # trazendo tokens, modelo e latência do LLM automaticamente.
        return trace, [trace.get_langchain_handler()]
    except Exception as e:
        print(f"Aviso: Falha ao criar trace no Langfuse: {e}")
        return None, None


def _build_llm(provider: str, model: Optional[str] = None) -> BaseChatModel:
    """
    Cria um objeto LLM para o provider e modelo informados.
    Se `model` for None, usa o modelo padrão definido nas variáveis de ambiente.
    """
    provider = provider.lower()

    if provider == "groq":
        from langchain_groq import ChatGroq

        return ChatGroq(
            model=model or os.getenv("GROQ_MODEL", "openai/gpt-oss-120b"),
            api_key=os.getenv("GROQ_API_KEY"),
            temperature=0,
            max_tokens=int(os.getenv("GROQ_MAX_TOKENS", "800")),
        )

    if provider == "ollama":
        from langchain_ollama import ChatOllama

        return ChatOllama(
            model=model or os.getenv("OLLAMA_MODEL", "llama3.2"),
            base_url=os.getenv("OLLAMA_BASE_URL", "http://localhost:11434"),
            temperature=0,
        )

    if provider == "gemini":
        from langchain_google_genai import ChatGoogleGenerativeAI

        return ChatGoogleGenerativeAI(
            model=model or os.getenv("GEMINI_MODEL", "gemini-3.5-flash-lite"),
            google_api_key=os.getenv("GEMINI_API_KEY"),
            temperature=0,
        )

    raise ValueError(f"LLM_PROVIDER nao suportado: {provider}")


def _get_default_llm() -> BaseChatModel:
    """
    Retorna o LLM padrão (singleton cacheado), configurado pelo .env.
    Instanciado apenas uma vez durante a vida do servidor para economizar recursos.
    """
    global _llm
    if _llm is None:
        _llm = _build_llm(provider=os.getenv("LLM_PROVIDER", "gemini"))
    return _llm


def _resolve_llm(provider: Optional[str] = None, model: Optional[str] = None) -> BaseChatModel:
    """
    E4-06 — Seleção dinâmica de LLM por requisição.

    Lógica de decisão:
    - Se `provider` foi informado na requisição (via header X-LLM-Provider ou campo payload):
        → Cria um LLM descártável (não cacheado) para essa requisição específica.
        → `model` opcional permite especificar o modelo exato dentro do provider.
    - Se nenhum provider vier na requisição:
        → Usa o singleton cacheado do .env (comportamento original, sem regressão).
    """
    if provider:
        print(f"[Model Switching] Override da requisição: provider={provider}, model={model or 'padrao'}")
        return _build_llm(provider=provider, model=model)
    return _get_default_llm()


def _message_content_to_str(content: Any) -> str:
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts = []
        for block in content:
            if isinstance(block, str):
                parts.append(block)
            elif isinstance(block, dict) and "text" in block:
                parts.append(block["text"])
            else:
                parts.append(str(block))
        return "".join(parts)
    return str(content)


def _invoke_llm(
    llm: BaseChatModel,
    text: str,
    context: str = "",
    callbacks: list = None,
    system_prompt: str = CLASSIFY_SYSTEM_PROMPT,
) -> tuple[str, int]:
    """
    Executa a chamada ao LLM recebido. O objeto `llm` já é resolvido antes
    por `_resolve_llm()`, mantendo a separação de responsabilidades.
    """
    human_text = f"Chamado do usuário:\n{text}"
    if context:
        human_text += f"\n\n--- CONTEXTO DA BASE DE CONHECIMENTO ---\n{context}"

    config = {}
    if callbacks:
        config["callbacks"] = callbacks

    response = llm.invoke(
        [
            SystemMessage(content=system_prompt),
            HumanMessage(content=human_text),
        ],
        config=config
    )

    # Tenta extrair quantidade total de tokens consumidos
    tokens = 0
    if hasattr(response, "usage_metadata") and response.usage_metadata:
        tokens = response.usage_metadata.get("total_tokens", 0)
    elif hasattr(response, "response_metadata") and "token_usage" in response.response_metadata:
        token_usage = response.response_metadata["token_usage"]
        if isinstance(token_usage, dict):
            tokens = token_usage.get("total_tokens", 0)

    return _message_content_to_str(response.content).strip(), tokens


def _clean_json_text(text: str) -> str:
    text = text.strip()
    # Extrai estritamente a partir do primeiro '{' até o último '}'
    # Isso evita que blocos markdown internos no suggested_action confundam o parser
    first_brace = text.find("{")
    last_brace = text.rfind("}")
    if first_brace != -1 and last_brace != -1 and last_brace > first_brace:
        return text[first_brace : last_brace + 1].strip()
    return text


def _extract_suggested_action(raw_text: str) -> str:
    """Extrai texto da orientação da Etapa 2 (aceita texto livre ou JSON legado com suggested_action)."""
    cleaned = _clean_json_text(raw_text)
    if cleaned.startswith("{") and cleaned.endswith("}"):
        try:
            parsed = json.loads(cleaned)
            if isinstance(parsed, dict) and isinstance(parsed.get("suggested_action"), str):
                return parsed["suggested_action"].strip()
        except Exception:
            pass
    return raw_text.strip()


def _start_span(trace, name: str, input_data: dict, metadata: Optional[dict] = None):
    if trace is None:
        return None
    try:
        return trace.span(name=name, input=input_data, metadata=metadata or {})
    except Exception:
        return None


def _end_span(span, output_data: dict, metadata: Optional[dict] = None) -> None:
    if span is None:
        return
    try:
        span.end(output=output_data, metadata=metadata or {})
    except Exception:
        pass


def classify_ticket(ticket: TicketInput, db: Session = None) -> ClassificationResult:
    start = time.perf_counter()  # relógio monotônico de alta resolução (ideal p/ medir latência)

    # 0. E4-09: Guardrail determinístico de entrada (entrada tratada como não confiável)
    input_guard = check_input_guardrail(ticket.text)
    guardrail_triggered = input_guard.blocked_auto_resolve
    guardrail_reasons = list(input_guard.reasons)
    if guardrail_triggered:
        print(f"[Guardrail Entrada] ticket='{ticket.ticket_id}' motivos={guardrail_reasons}")

    # 1. Cria o trace do Langfuse com ID = futuro ticket_logs.id (ponte para o feedback)
    log_id = str(uuid.uuid4())
    trace, callbacks = _start_langfuse_trace(log_id, ticket)

    # 2. E4-10: Etapa 1 — Triagem intercambiável sem RAG (span `stage1_triage`)
    triage_span = _start_span(
        trace,
        name="stage1_triage",
        input_data={"text": ticket.text, "requested_engine": ticket.triage_engine},
    )
    try:
        triage = run_triage(
            ticket.text,
            requested_engine=ticket.triage_engine,
            explicit_provider=ticket.llm_provider,
            explicit_model=ticket.llm_model,
            llm_builder=lambda p, m: _build_llm(provider=p, model=m),
            invoke_fn=_invoke_llm,
            callbacks=callbacks,
        )
    except TriageUnavailableError as exc:
        _end_span(triage_span, output_data={"error": str(exc)})
        print(f"Erro na triagem: {exc}")
        raise LLMUnavailableError("LLM API indisponivel") from exc

    _end_span(
        triage_span,
        output_data={
            "category": triage.category,
            "urgency": triage.urgency,
            "confidence": triage.confidence,
            "valid": triage.valid,
        },
        metadata={
            "triage_engine": triage.triage_engine,
            "requested_engine": triage.requested_engine,
            "fallback_used": triage.fallback_used,
            "fallback_reason": triage.fallback_reason,
            "provider_used": triage.provider_used,
            "model_used": triage.model_used,
            "tokens_used": triage.tokens_used,
        },
    )

    if triage.prompt_injection_detected:
        guardrail_triggered = True
    guardrail_reasons.extend(triage.guardrail_reasons)

    category = triage.category
    urgency = triage.urgency
    confidence = triage.confidence
    cat_meta = CATEGORIES_METADATA.get(category, {})
    is_eligible = bool(cat_meta.get("auto_resolve_elegivel", False))
    threshold = float(os.getenv("AUTO_RESOLVE_CONFIDENCE_THRESHOLD", "0.7"))

    # Decisão determinística de elegibilidade para Etapa 2 (autoatendimento)
    auto_resolve_candidate = (
        triage.valid
        and is_eligible
        and urgency != "Alta"
        and not triage.high_urgency_risk
        and confidence >= threshold
        and not input_guard.blocked_auto_resolve
        and not triage.prompt_injection_detected
    )

    rag_used = False
    rag_gap = False
    rag_phase = "skipped"
    rag_chunks_audit: list[dict[str, Any]] = []
    gen_tokens = 0
    auto_resolve = False
    suggested_action = HUMAN_ESCALATION_MESSAGE

    # 3. E4-11: Etapa 2 condicional — RAG em 2 fases + Geração fundamentada (só se candidato=True)
    if auto_resolve_candidate:
        doc_ref = cat_meta.get("documento_referencia")
        min_score = float(os.getenv("RAG_MIN_SIMILARITY_SCORE", "0.50"))
        rag_span = _start_span(
            trace,
            name="stage2_rag",
            input_data={"query": ticket.text, "documento_referencia": doc_ref, "min_score": min_score},
            metadata={"embedding_model": EMBEDDING_MODEL_NAME},
        )
        relevant_chunks: list[dict[str, Any]] = []
        rag_fallback_general = False
        try:
            from app.rag import search_knowledge_base_two_phase

            rag_res = search_knowledge_base_two_phase(
                ticket.text,
                documento_referencia=doc_ref,
                top_k=int(os.getenv("RAG_TOP_K", "4")),
                min_score=min_score,
            )
            relevant_chunks = rag_res["chunks"]
            rag_phase = rag_res["phase_used"]
            rag_fallback_general = rag_res["fallback_general_used"]
        except Exception as e:
            rag_phase = "error"
            print(f"Aviso: Erro ao buscar na base de conhecimento (encaminhando para humano): {e}")

        rag_chunks_audit = [
            {
                "point_id": r.get("point_id"),
                "chunk_index": r.get("chunk_index"),
                "source": r.get("source"),
                "version": r.get("version"),
                "score": round(float(r["score"]), 4) if r.get("score") is not None else None,
            }
            for r in relevant_chunks
        ]
        _end_span(
            rag_span,
            output_data={"chunks_found": len(relevant_chunks), "phase_used": rag_phase},
            metadata={
                "embedding_model": EMBEDDING_MODEL_NAME,
                "documento_referencia": doc_ref,
                "fallback_general_used": rag_fallback_general,
                "chunks": rag_chunks_audit,
            },
        )

        if not relevant_chunks:
            # Groundedness-first: sem documentação suficiente -> rag_gap=True, auto_resolve=False
            rag_gap = True
            rag_used = False
            auto_resolve = False
            suggested_action = SAFE_ESCALATION_MESSAGE
        else:
            rag_context = "\n\n".join(
                f"Fonte: {r['source']} (v{r.get('version', 1)})\nConteúdo: {r['text']}"
                for r in relevant_chunks
            )
            gen_span = _start_span(
                trace,
                name="stage2_generate_action",
                input_data={"category": category, "chunks_count": len(relevant_chunks)},
            )
            try:
                llm = _resolve_llm(provider=ticket.llm_provider, model=ticket.llm_model)
                raw_text, gen_tokens = _invoke_llm(
                    llm,
                    ticket.text,
                    context=rag_context,
                    callbacks=callbacks,
                    system_prompt=USER_RESOLUTION_SYSTEM_PROMPT,
                )
                extracted = _extract_suggested_action(raw_text)
                if not extracted:
                    raise ValueError("Resposta vazia na geracao de orientacao.")
                if extracted.strip().upper().startswith(NO_APPLICABLE_SOLUTION_SENTINEL):
                    # Abstinência fundamentada: o contexto não cobria o problema específico do usuário
                    rag_used = False
                    rag_gap = True
                    auto_resolve = False
                    suggested_action = HUMAN_ESCALATION_MESSAGE
                    _end_span(
                        gen_span,
                        output_data={"generated": False, "no_applicable_solution": True, "tokens_used": gen_tokens},
                    )
                else:
                    suggested_action = extracted
                    rag_used = True
                    auto_resolve = True
                    _end_span(gen_span, output_data={"generated": True, "tokens_used": gen_tokens})
            except Exception as exc:
                # Matriz de Falhas (Spec v1.8.3, Seção 5.8): falha na geração -> não improvisar, encaminhar
                print(f"Aviso: Falha na geracao de orientacao ({type(exc).__name__}): {exc}")
                _end_span(gen_span, output_data={"generated": False, "error": str(exc)})
                rag_used = False
                auto_resolve = False
                suggested_action = HUMAN_ESCALATION_MESSAGE

    # E4-09: Guardrail determinístico de saída (só atua quando auto_resolve=True)
    output_guard = check_output_guardrail(suggested_action, auto_resolve=auto_resolve)
    if not output_guard.passed:
        print(f"[Guardrail Saída] ticket='{ticket.ticket_id}' termos_vazados={output_guard.leaked_terms}")
        auto_resolve = False
        suggested_action = output_guard.safe_message
        guardrail_triggered = True
        guardrail_reasons.extend(f"output_leak:{term}" for term in output_guard.leaked_terms)

    tokens_used = triage.tokens_used + gen_tokens
    elapsed_ms = math.ceil((time.perf_counter() - start) * 1000)

    # 4. Grava histórico na tabela do Postgres (se a sessão do banco estiver disponível)
    if db:
        try:
            from app.models import TicketLogModel
            log = TicketLogModel(
                id=log_id,  # mesmo ID do trace no Langfuse
                ticket_id=ticket.ticket_id,
                input_text=ticket.text,
                category=category,
                urgency=urgency,
                suggested_action=suggested_action,
                auto_resolved=auto_resolve,
                tokens_used=tokens_used,
                cost_usd=0.0,  # Deixamos zerado; Langfuse cuidará de calcular o custo no painel
                processing_ms=elapsed_ms
            )
            db.add(log)
            db.commit()
            print(f"Log do ticket '{ticket.ticket_id}' salvo com sucesso no banco de dados.")
        except Exception as db_err:
            print(f"Aviso: Erro ao persistir ticket no banco de dados: {db_err}")
            db.rollback()

    result = ClassificationResult(
        ticket_id=ticket.ticket_id,
        category=category,
        urgency=urgency,
        suggested_action=suggested_action,
        auto_resolve=auto_resolve,
        confidence=confidence,
        rag_context_used=rag_used,
        processing_ms=elapsed_ms,
        guardrail_triggered=guardrail_triggered,
        triage_engine=triage.triage_engine,
        rag_gap=rag_gap,
    )

    # 5. Fecha o trace com a saída e registra a confiança do motor como score
    if trace is not None:
        try:
            trace.update(
                output=result.model_dump(),
                metadata={
                    "ticket_id": ticket.ticket_id,
                    "category": category,
                    "urgency": urgency,
                    "auto_resolved": auto_resolve,
                    "rag_context_used": rag_used,
                    "rag_gap": rag_gap,
                    "rag_phase": rag_phase,
                    "rag_chunks": rag_chunks_audit,
                    "embedding_model": EMBEDDING_MODEL_NAME,
                    "triage_engine": triage.triage_engine,
                    "triage_requested_engine": triage.requested_engine,
                    "triage_fallback_used": triage.fallback_used,
                    "triage_fallback_reason": triage.fallback_reason,
                    "triage_provider": triage.provider_used,
                    "triage_model": triage.model_used,
                    "guardrail_triggered": guardrail_triggered,
                    "guardrail_reasons": guardrail_reasons,
                    "tokens_used": tokens_used,
                    "processing_ms": elapsed_ms,
                },
            )
            trace.score(name=CONFIDENCE_SCORE_NAME, value=confidence)
        except Exception as e:
            print(f"Aviso: Falha ao atualizar trace no Langfuse: {e}")

    return result
