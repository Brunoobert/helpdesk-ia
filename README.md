# 🎧 Help Desk IA

Agente de IA que classifica chamados de suporte de TI (categoria hierárquica, urgência e ação sugerida), consulta uma base de conhecimento (RAG) e se integra ao n8n. Projeto de estudo de **Agentes de IA + MLOps/LLMOps**.

> Especificação completa: [`spec_helpdesk_ia.md`](spec_helpdesk_ia.md)

## Stack

| Camada | Tecnologia |
|---|---|
| API | FastAPI + Pydantic v2 |
| LLM | LangChain (Groq / Gemini / Ollama) com troca dinâmica por requisição |
| RAG | Qdrant (embeddings versionados, soft invalidation) |
| Persistência | PostgreSQL + SQLAlchemy 2.0 (`ticket_logs`) |
| Observabilidade | Langfuse v2.36 (self-hosted) |
| Orquestração | n8n |

## Como rodar

```bash
cp .env.example .env          # preencha as chaves (LLM, Langfuse, API_AUTH_KEY)
docker compose up -d --build  # agent:8000 | langfuse:3000 | n8n:5678 | qdrant:6333 | db:5432
```

Testes unitários (sem consumir cota do LLM):

```bash
pytest tests/ -v -m "not integration"
```

## Endpoints

Todos os endpoints operacionais exigem o header `X-API-Key` (ADR-006). `GET /health` é público.

| Método | Rota | Descrição |
|---|---|---|
| `POST` | `/classify` | Classifica um chamado (headers opcionais `X-LLM-Provider` / `X-LLM-Model`) |
| `POST` | `/ingest` | Ingere `.pdf`, `.md` ou `.txt` na base de conhecimento |
| `POST` | `/feedback` | Feedback humano: a classificação estava correta? |
| `GET` | `/health` | Status de Qdrant, LLM, Langfuse e banco |

---

## 📊 Observabilidade e Feedback Humano (E4-04)

### O ciclo completo

```mermaid
sequenceDiagram
    participant Op as Operador / n8n
    participant API as FastAPI
    participant DB as PostgreSQL
    participant LF as Langfuse

    Op->>API: POST /classify
    API->>LF: trace (id = UUID gerado) + generation do LLM + score llm_confidence
    API->>DB: INSERT ticket_logs (id = mesmo UUID)
    API-->>Op: categoria, urgência, ação
    Op->>API: POST /feedback {ticket_id, correct}
    API->>DB: UPDATE correct_classification
    API->>LF: score user_feedback (1.0 / 0.0) no trace = ticket_logs.id
    API-->>Op: feedback_recorded
```

**A ideia central:** o ID da linha em `ticket_logs` é **o mesmo ID do trace no Langfuse**. É essa "ponte" que permite, dias depois, anexar o veredito humano exatamente à execução do LLM que gerou a classificação.

### Exemplo de feedback

```bash
curl -X POST http://localhost:8000/feedback \
  -H "Content-Type: application/json" \
  -H "X-API-Key: $API_AUTH_KEY" \
  -d '{
        "ticket_id": "TKT-001",
        "correct": false,
        "correct_category": "INFRAESTRUTURA/VPN/CONFIGURAR",
        "notes": "Era configuração inicial, não erro de conexão"
      }'
```

```json
{ "status": "feedback_recorded", "ticket_id": "TKT-001", "updated_at": "2026-10-07T15:25:56.214803Z" }
```

| Código | Motivo |
|---|---|
| 401 | `X-API-Key` ausente ou inválida |
| 404 | `ticket_id` não existe em `ticket_logs` |
| 422 | Payload inválido (ou `correct_category` fora da taxonomia) |

### Métricas no dashboard

| Métrica | Onde vem | Onde ver no Langfuse |
|---|---|---|
| **Latência** | Duração do trace / generation do LLM | Dashboard → *Latency percentiles* (p50/p90/p95) |
| **Custo** | Tokens da generation × preço do modelo | Dashboard → *Model costs* |
| **Taxa de acerto** | Média do score `user_feedback` (1 = acerto, 0 = erro) | Dashboard → *Scores* / aba **Scores** |
| Confiança do LLM | Score `llm_confidence` | Dashboard → *Scores* |

> [!NOTE]
> **Custo zerado?** O Langfuse só calcula custo para modelos que ele conhece. Para modelos da Groq (ex.: `qwen/...`), cadastre o preço em **Settings → Models → Add model definition** (regex do nome do modelo + preço por token de input/output). A partir daí, os novos traces passam a mostrar custo.

### Popular o dashboard

```bash
python scripts/simulate_feedback.py   # 3 chamados + feedbacks (2 positivos, 1 negativo)
```

Depois abra **http://localhost:3000** → projeto → **Dashboard** (e as abas **Traces** e **Scores** para detalhes).

### Print do dashboard

<!-- Substitua pelo print real: salve a imagem em assets/langfuse_dashboard.png -->
![Dashboard Langfuse — latência, custo e taxa de acerto](assets/langfuse_dashboard.png)

### Taxa de acerto via SQL (fonte da verdade)

```sql
SELECT
  COUNT(*) FILTER (WHERE correct_classification IS NOT NULL)          AS avaliados,
  ROUND(AVG(correct_classification::int) * 100, 1)                    AS taxa_acerto_pct
FROM ticket_logs;
```

---

## 🧪 Avaliação Contínua — Golden Dataset & Evals (E4-05)

O script `evals/run_evals.py` executa os 20 casos de `tests/golden_dataset.json` contra `POST /classify` com **pacing** (`--delay`) e **retry com backoff** para respeitar limites de TPM/RPM:

```bash
# Baseline com o provider/modelo padrão do .env
python -m evals.run_evals --delay 4

# Comparar outro modelo usando Model Switching (E4-06)
python -m evals.run_evals --provider groq --model llama-3.1-8b-instant --delay 4

# Gate para CI/CD (falha se acurácia de categoria < 80%)
python -m evals.run_evals --min-category-accuracy 0.80
```
