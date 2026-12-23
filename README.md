# 🎧 Help Desk IA

Sistema de **triagem inteligente de chamados de suporte de TI** que classifica categoria e urgência em uma taxonomia hierárquica, consulta runbooks internos via **RAG** e oferece **orientações de autoatendimento** fundamentadas quando há documentação suficiente — encaminhando para atendimento humano nos demais casos. Projeto de estudo de **Agentes de IA + MLOps/LLMOps**.

> Especificação técnica completa (v1.8.3): [`spec_helpdesk_ia.md`](spec_helpdesk_ia.md)

## Arquitetura em 2 Etapas (v2 — ADR-008)

```mermaid
flowchart TD
    Req["POST /classify"] --> IG["Guardrail Determinístico de Entrada\n(OWASP LLM01 / evasão Unicode)"]
    IG --> S1["Etapa 1 — Triagem sem RAG (Strategy Pattern)\ngemini-decision-2 (padrão) → fallback llm enxuto"]
    S1 --> Gate{"Elegível p/ autoatendimento?\n(elegível & urg!=Alta & conf>=0.7 & seguro)"}
    Gate -- "Não" --> Esc["Encaminhamento humano\n(0 embeddings | 0 LLM gerador)"]
    Gate -- "Sim" --> RAG["Etapa 2A — RAG em 2 fases (Qdrant)\ndocumento_referencia → busca geral ativa"]
    RAG -- "Sem docs (rag_gap=true)" --> EscGap["Encaminhamento humano\n(auto_resolve=false)"]
    RAG -- "Com docs" --> Gen["Etapa 2B — Geração fundamentada\n(usuário final) + Guardrail de Saída"]
    Gen --> Out["auto_resolve=true\n(orientação de autoatendimento)"]
```

> **Semântica de `auto_resolve`:** `true` indica apenas que o chamado recebeu uma **orientação de autoatendimento** ao usuário final — o sistema **não** executa ações administrativas (como resetar senha no AD) nem confirma que o problema foi resolvido.

## Stack

| Camada | Tecnologia |
|---|---|
| API | FastAPI + Pydantic v2 (`X-API-Key` com `secrets.compare_digest`) |
| Etapa 1 — Triagem | `gemini-decision-2` via REST `v1beta` (`httpx`, padrão) + `llm` enxuto via LangChain (fallback controlado) |
| Etapa 2 — Geração | LangChain (Groq / Gemini / Ollama) com troca dinâmica por requisição (`E4-06`) |
| Guardrails | Camadas determinísticas de entrada e saída (`app/guardrails.py`) + check `noul` no `gemini-decision-2` |
| RAG | Qdrant (`models/gemini-embedding-001`, 3072 dim, cosseno, versionamento `is_active`, busca em 2 fases) |
| Persistência | PostgreSQL + SQLAlchemy 2.0 (`ticket_logs`) |
| Observabilidade | Langfuse v2.36 (self-hosted, spans `stage1_triage`, `stage2_rag`, `stage2_generate_action`) |
| Orquestração | n8n |

## Como rodar

```bash
cp .env.example .env          # preencha GEMINI_API_KEY, GROQ_API_KEY, LANGFUSE_* e API_AUTH_KEY
docker compose up -d --build  # agent:8000 | langfuse:3000 | n8n:5678 | qdrant:6333 | db:5432
```

Indexar a base de conhecimento (`docs/`):

```bash
python scripts/ingest.py
```

Testes unitários (100% offline, sem consumir cota de LLM):

```bash
pytest tests/ -v
```

## Endpoints

Todos os endpoints operacionais exigem o header `X-API-Key` (ADR-006). `GET /health` é público.

| Método | Rota | Descrição |
|---|---|---|
| `POST` | `/classify` | Triagem + orientação condicional (headers opcionais: `X-Triage-Engine`, `X-LLM-Provider`, `X-LLM-Model`) |
| `POST` | `/ingest` | Ingere `.pdf`, `.md` ou `.txt` (até 10 MB) com versionamento no Qdrant |
| `POST` | `/feedback` | Feedback humano (**Human-in-the-Loop**): a classificação estava correta? |
| `GET` | `/health` | Status de Qdrant, LLM, Langfuse e PostgreSQL |

### Campos de RAG na resposta de `/classify`

| Situação | `rag_context_used` | `rag_gap` |
|---|---|---|
| Chamado escalado já na Etapa 1 (RAG não executado) | `false` | `false` |
| Documentação relevante encontrada e usada na geração | `true` | `false` |
| Busca RAG executada sem documentação suficiente | `false` | `true` |

---

## 📊 Observabilidade e Feedback Humano (Human-in-the-Loop)

```mermaid
sequenceDiagram
    participant Op as Operador / n8n
    participant API as FastAPI
    participant DB as PostgreSQL
    participant LF as Langfuse

    Op->>API: POST /classify
    API->>LF: trace (id = UUID) + spans (stage1_triage, stage2_rag, stage2_generate_action) + llm_confidence
    API->>DB: INSERT ticket_logs (id = mesmo UUID)
    API-->>Op: categoria, urgência, orientação/encaminhamento
    Op->>API: POST /feedback {ticket_id, correct}
    API->>DB: UPDATE correct_classification
    API->>LF: score user_feedback (1.0 / 0.0) no trace = ticket_logs.id
    API-->>Op: feedback_recorded
```

**A ponte:** o `id` da linha em `ticket_logs` é **o mesmo `trace.id` no Langfuse**, permitindo anexar o feedback humano dias depois exatamente à execução que gerou a classificação.

### Popular o dashboard

```bash
python scripts/simulate_feedback.py   # 3 chamados + feedbacks (2 positivos, 1 negativo)
```

Abra **http://localhost:3000** → **Dashboard / Traces / Scores**.

### Taxa de acerto via SQL (fonte da verdade)

```sql
SELECT
  COUNT(*) FILTER (WHERE correct_classification IS NOT NULL) AS avaliados,
  ROUND(AVG(correct_classification::int) * 100, 1)           AS taxa_acerto_pct
FROM ticket_logs;
```

---

## 🧪 Avaliação Contínua — Golden Dataset & Evals

O script `evals/run_evals.py` executa os casos de `tests/golden_dataset.json` contra `POST /classify` com **pacing** (`--delay`) e **retry com backoff** para respeitar limites de TPM/RPM:

```bash
# Baseline com o motor/provider padrão
python -m evals.run_evals --delay 15

# Comparar outro provider/modelo usando Model Switching (E4-06)
python -m evals.run_evals --provider gemini --model gemini-2.5-flash --delay 5

# Gate para CI/CD (falha se acurácia de categoria < 80%)
python -m evals.run_evals --min-category-accuracy 0.80
```
