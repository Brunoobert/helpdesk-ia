# 📋 Spec — Help Desk IA com RAG, n8n e AWS

> **Versão:** 1.8.4
> **Status:** Etapas 2, 3, 4, 4.1 e 4.2 Concluídas (E4-08 a E4-12 Concluídos — em validação manual na branch `feat/evolucao-arquitetura`)
> **Última atualização:** 23/12/2026

---

## 1. Visão do Produto

### 1.1 Princípio central do produto
O **HelpdeskIA** é **um sistema de triagem inteligente de chamados de suporte de TI que também oferece orientações de autoatendimento quando existe documentação suficiente e confiável para isso.**

A proposta é combinar triagem inteligente, autoatendimento assistido fundamentado em runbooks internos e encaminhamento humano sempre que necessário — com observabilidade técnica de latência, tokens, custo e taxa de acerto.

### 1.2 Responsabilidades principais

#### Responsabilidade 1 — Triagem inteligente
- Compreender o problema relatado pelo usuário.
- Identificar a categoria utilizando exclusivamente a taxonomia existente em `config/categorias.yml`.
- Identificar a urgência (`Alta`, `Média` ou `Baixa`).
- Avaliar a elegibilidade para autoatendimento.
- Direcionar o chamado para o fluxo adequado (autoatendimento assistido ou atendimento humano).

#### Responsabilidade 2 — Orientação de autoatendimento
- Consultar a base de conhecimento interna (runbooks no Qdrant).
- Identificar instruções relevantes e suficientes para o problema.
- Apresentar orientações simples, claras e compreensíveis ao usuário final.
- Encaminhar para atendimento humano quando não houver documentação suficiente ou quando o problema exigir intervenção técnica.

### 1.3 Semântica do campo `auto_resolve`
O campo `auto_resolve` é mantido inalterado na API e na lógica de negócio, com definição canônica única em todo o sistema:
- **`auto_resolve = true`** indica **exclusivamente** que o chamado é elegível para receber uma **orientação de autoatendimento** explicando ao usuário final como realizar determinado procedimento (ex.: como utilizar o portal de redefinição de senha).
- **`auto_resolve = true` NÃO significa** que o sistema executou alguma operação administrativa (ex.: não reseta senhas no AD).
- **`auto_resolve = true` NÃO significa** que o problema foi efetivamente resolvido ou que houve confirmação de resolução pelo usuário.
- **`auto_resolve = false`** indica que o chamado deve ser encaminhado para atendimento humano (suporte N1/N2).

### 1.4 Separação entre arquitetura interna e experiência do usuário

A complexidade técnica interna do sistema **não deve ser exposta ao usuário final**.

| Camada | Destinatário | Conteúdo |
|---|---|---|
| **Informações internas** | Integração (n8n), engenharia, observabilidade, auditoria e avaliação | Motor de triagem (`llm` / `gemini_decisions`), provider e modelo, `confidence`, resultado da consulta RAG (`rag_context_used`, `rag_gap`), chunks recuperados e versões, groundedness, falhas de API, fallbacks executados, `guardrail_triggered`, latência, tokens, custos, logs e traces do Langfuse. |
| **Experiência do usuário final** | Solicitante do chamado | Mensagens simples, cordiais, objetivas e compreensíveis para pessoas sem conhecimento técnico de TI ou IA — apenas a orientação de autoatendimento ou o aviso de encaminhamento para o suporte. |

O usuário final **não deve precisar conhecer** Gemini, Groq, Ollama, RAG, embeddings, `confidence`, thresholds, nomes internos de categorias (`INFRAESTRUTURA/AD/RESET_SENHA`), motores de classificação, guardrails ou estratégias de fallback.

#### Exemplos de comunicação esperada *(referências ilustrativas, não textos obrigatoriamente fixos)*

- **Caso 1 — Orientação disponível:**
  > "Olá! Vou ajudar você a recuperar o acesso à sua conta.
  >
  > 1. Acesse a página de login da empresa.
  > 2. Selecione a opção 'Esqueci minha senha'.
  > 3. Siga as instruções recebidas no seu e-mail corporativo.
  >
  > Se não conseguir concluir o processo, podemos encaminhar sua solicitação para nossa equipe de suporte."

- **Caso 2 — Documentação insuficiente:**
  > "Não encontrei uma orientação segura para resolver esse problema neste momento.
  >
  > Vou encaminhar sua solicitação para nossa equipe de suporte, que poderá analisar o caso e ajudar você."

- **Caso 3 — Falha temporária do serviço:**
  > "Não foi possível processar sua solicitação neste momento. Vamos encaminhá-la para atendimento da equipe de suporte."

#### Regras de comunicação com o usuário final
1. Não apresentar informações técnicas internas ao usuário.
2. Não exibir `confidence`, nomes de modelos/providers ou detalhes de RAG.
3. Não afirmar que o problema foi resolvido apenas porque uma orientação foi enviada.
4. Não apresentar instruções sem fundamentação na documentação interna.
5. Não utilizar mensagens como `"Resolvido por IA"` quando o sistema apenas forneceu uma orientação.
6. Utilizar linguagem cordial, simples, direta e não excessivamente formal.

### 1.5 Limites do produto (o que o HelpdeskIA NÃO é)
- Não é um chatbot genérico de atendimento ao cliente.
- Não é um agente autônomo que executa operações administrativas em sistemas corporativos.
- Não promete resolver todos os problemas nem substitui analistas humanos em chamados complexos.
- Não é uma arquitetura multiagente complexa com agentes autônomos independentes ou memória compartilhada.
- Não inventa procedimentos nem preenche lacunas com conhecimento genérico quando não encontra documentação.
- Não treina modelos proprietários (consome LLMs e modelos de decisão via API).

---

## 2. Arquitetura

### Visão geral da arquitetura

A arquitetura evolui de uma chamada única (v1, **implementada hoje** em `app/classifier.py`) para um **processamento em etapas com responsabilidades especializadas e motores intercambiáveis** (Etapa 4.2, **planejada**, ADR-008). A motivação pedagógica de estudar padrões de agentes de IA é preservada por meio da separação de papéis (triagem vs. recuperação/geração fundamentada), mantendo a simplicidade adequada a um MVP.

```
[Fonte do chamado]
  Email / Webhook / n8n
        │
        ▼
[Orquestrador — n8n]
  Recebe, formata, chama a API e exibe mensagem adequada ao usuário
        │
        ▼
[Agente Python — FastAPI]
  Guardrails determinísticos + Etapa 1 (Triagem intercambiável)
  + Etapa 2 condicional (RAG no Qdrant + Geração fundamentada)
        │
   ┌────┴────┐
   ▼         ▼
[Qdrant]  [LLM / Decision API]
Vector DB  Groq → Gemini → Ollama (configurável) | gemini_decisions
        │
        ▼
[PostgreSQL + LangFuse]
  Persistência de logs + Observabilidade e auditoria
        │
        ▼
[Saída / Roteamento]
  Orientação de autoatendimento (auto_resolve=true)
  OU Encaminhamento para atendimento humano (auto_resolve=false)
```

### Serviços e responsabilidades

| Serviço | Responsabilidade | Onde roda |
|---|---|---|
| FastAPI | API do agente (`app/main.py`) — expõe dados técnicos para integração/observabilidade e orientações para o fluxo | Docker / AWS EC2 (Etapa 5) |
| Qdrant | Banco vetorial para RAG (`app/rag.py`, `Distance.COSINE`, 3072 dims) | Docker / Qdrant Cloud Free (Etapa 5) |
| n8n | Orquestração de fluxos (`n8n/flows/workflow_classificacao.json`) e mediação da mensagem apresentada ao usuário | Docker / AWS EC2 (Etapa 5) |
| LangFuse | Observabilidade de LLM, spans, fallbacks e scores (`app/observability.py`) | Docker local v2.36.0 / Langfuse Cloud Free (Etapa 5) |
| PostgreSQL | Persistência de logs (`ticket_logs`) e base do Langfuse | Docker local / AWS EC2 (Etapa 5) |
| S3 | Storage/backup de documentos e dumps | AWS (Etapa 5 — planejado) |
| GitHub Actions | CI/CD | GitHub (Etapa 5 — planejado) |

### Decisões de arquitetura

| Decisão | Escolha | Alternativa descartada | Motivo / Estado real no código |
|---|---|---|---|
| Vector DB | Qdrant | Pinecone | Self-hosted, sem custo por requisição (`Distance.COSINE`, 3072 dims). **Implementado.** |
| Orquestração | n8n | Airflow | Visual e ágil para webhooks. **Implementado** (`workflow_classificacao.json`). |
| Observabilidade | LangFuse v2.36.0 | Phoenix | Open source, self-hosted via Docker local apenas com PostgreSQL. **Implementado.** |
| Banco / ORM | PostgreSQL + SQLAlchemy | Psycopg2 puro | Persistência estruturada em `ticket_logs` (`app/models.py`). **Implementado.** |
| Parser PDF | `pdfplumber` | PyPDF2 | Extração mais robusta de texto em `app/rag.py`. **Implementado.** |
| Cloud | AWS (Free Tier híbrido) | GCP | Maior demanda de mercado (ADR-007). **Planejado (Etapa 5).** |
| Providers de LLM | Cadeia configurável (prioridade padrão desejada: `Groq → Gemini → Ollama`) + Model Switching por requisição (`E4-06`) | Provider único hardcoded | `LLM_PROVIDER` e overrides `X-LLM-Provider`/`X-LLM-Model` **implementados** em `app/classifier.py`; cadeia ordenada de fallback de providers **planejada/pendente de validação** (Seção 5.4). |
| Embeddings | Google `models/gemini-embedding-001` (3072 dim) | `text-embedding-004` (erro 404 na Etapa 2) / `sentence-transformers` | **Implementado hardcoded** em `app/rag.py` via `GoogleGenerativeAIEmbeddings`. *(Seleção via `EMBEDDING_PROVIDER` não implementada no código atual.)* |
| Taxonomia de categorias | Hierárquica em `config/categorias.yml` | Categorias flat fixas no código | 21 paths (`AREA/SUBAREA/ACAO`), validados via Pydantic em `app/schemas.py`. **Implementado.** |
| Motores de Triagem (Etapa 1) | Strategy Pattern com 2 motores: `llm` e `gemini_decisions` (`gemini-decision-2` via REST `v1beta`), com fallback controlado e rastreável | Chamada monolítica única | Separa triagem de geração, reduz tokens por chamada, permite comparação entre abordagens e contingência rastreável (ADR-008). Acesso ao `gemini-decision-2` no Free Tier validado via `httpx`. **Planejado (Etapa 4.2 — E4-10).** |

### Decisão técnica — Taxonomia hierárquica e Embeddings (Etapa 2)

**Status:** ✅ Concluído (implementado na Etapa 2; versionamento de chunks adicionado na Etapa 4.1).

**Decisões efetivadas no código:**
1. **Taxonomia Hierárquica:** 21 paths no formato `AREA/SUBAREA/ACAO` em `config/categorias.yml`, carregados via PyYAML em `app/prompts.py` e validados pelo `field_validator` de `ClassificationResult` e `FeedbackInput` em `app/schemas.py`.
2. **Embeddings:** Uso de `models/gemini-embedding-001` (3072 dimensões, `Distance.COSINE`) em `app/rag.py`, substituindo o `text-embedding-004` inicialmente previsto (erro 404 na Etapa 2). `EMBEDDING_PROVIDER` ainda não está implementado.
3. **Chunking no RAG (`app/rag.py`):** Para `.md`, aplica `MarkdownHeaderTextSplitter` (`##` → `secao`, `###` → `subsecao`) seguido de `RecursiveCharacterTextSplitter` (800 caracteres / 100 overlap). Para `.pdf` e `.txt`, usa `RecursiveCharacterTextSplitter` diretamente.
4. **Base de Documentos:** Runbooks mantidos em `docs/` (8 arquivos `.md` atualmente no repositório, ingeridos via `scripts/ingest.py` ou `POST /ingest`).
5. **Critério de Elegibilidade para Autoatendimento (`auto_resolve_elegivel`):** Definido como `true` no YAML **somente** se:
   - O usuário comum (sem privilégio administrativo) consegue seguir o passo a passo sozinho.
   - Há baixo risco operacional — errar não causa impacto relevante.
   - O agente apenas **orienta com instruções** — não executa alterações em sistemas.

**Contrato do arquivo `config/categorias.yml`:**

| Campo | Tipo | Obrigatório | Descrição |
|---|---|---|---|
| `path` | string | Sim | Caminho da categoria (ex.: `INFRAESTRUTURA/VPN/ERRO_CONEXAO`) |
| `exemplos` | lista de strings | Sim | Exemplos de chamados típicos da categoria |
| `auto_resolve_elegivel` | bool | Sim | Se a categoria é elegível para receber orientação de autoatendimento |
| `documento_referencia` | string | Opcional | Nome do arquivo `.md` correspondente em `docs/` (ex.: `manual_vpn.md`). *Nem todas as 21 categorias possuem este campo preenchido atualmente.* |

---

## Etapa 2 — RAG e Taxonomia (Concluída)

| ID | Tarefa | Prioridade | Status | Notas |
|---|---|---|---|---|
| E2-01 | Implementar RAG com Qdrant | Alta | ✅ Concluído | Ingestão em `app/rag.py` com `pdfplumber` e splitters; embeddings `models/gemini-embedding-001` (3072 dim) |
| E2-02 | **Taxonomia configurável e hierárquica** | Alta | ✅ Concluído | `config/categorias.yml` com 21 paths validados via Pydantic (`app/schemas.py`). *Busca atual filtra apenas `is_active=True`; busca em duas fases (`documento_referencia` → busca geral) planejada em E4-11.* |

---

## Etapa 3 — Orquestração com n8n (Concluída)

**Objetivo:** Usar o n8n como camada de orquestração — recebendo chamados via webhook, acionando a API FastAPI e devolvendo comunicação adequada ao usuário ou encaminhamento humano.

| ID | Tarefa | Prioridade | Status | Notas |
|---|---|---|---|---|
| E3-01 | Container do n8n | Alta | ✅ Concluído | Adicionado ao `docker-compose.yml` na porta `5678` |
| E3-02 | Fluxo Principal | Alta | ✅ Concluído | `n8n/flows/workflow_classificacao.json`: Webhook → `POST /classify` → If (`auto_resolve == true`) |
| E3-03 | Resposta de Autoatendimento | Média | ✅ Concluído *(ajuste documental pendente no workflow)* | Mock via Respond to Webhook quando `auto_resolve=true`. **Correção pendente no workflow n8n:** substituir o texto `"Resolvido por IA"` por comunicação equivalente a `"Orientação de autoatendimento gerada pela IA"` (ver Seção 1.4). |
| E3-04 | Alerta / Encaminhamento Humano | Média | ✅ Concluído | Mock via Respond to Webhook para escalonamento humano |

---

## Etapa 4 — Observabilidade e Persistência (Concluída)

| ID | Tarefa | Prioridade | Status | Notas |
|---|---|---|---|---|
| E4-01 | Persistência `TicketLog` | Média | ✅ Concluído | PostgreSQL + SQLAlchemy (`app/models.py`), tabela `ticket_logs` |
| E4-02 | Traces LangFuse | Alta | ✅ Concluído | Langfuse v2.36.0 integrado ao PostgreSQL (`app/observability.py`) |

---

## Etapa 4.1 — Observabilidade, Feedback Humano, Evals e Segurança de Borda (Concluída)

**Objetivo:** Elevar a maturidade de LLMOps adicionando auditoria temporal de chunks, coleta de feedback humano (**Human-in-the-Loop**), suíte automatizada de avaliação com controle de rate limit, troca dinâmica de modelos e autenticação de borda.

| ID | Tarefa | Prioridade | Status | Notas |
|---|---|---|---|---|
| E4-03 | **Versionamento & Auditoria Temporal no RAG** | Alta | ✅ Concluído | `app/rag.py`: chunks com `is_active`, `version` e `created_at`. Pré-filtro `is_active=True` no Qdrant (ADR-005) |
| E4-04 | **Feedback Humano (Human-in-the-Loop)** | Média | ✅ Concluído | `POST /feedback` (`app/feedback.py`): atualiza `correct_classification` no PostgreSQL e registra score `user_feedback` (`1.0`/`0.0`) no trace do Langfuse (`ticket_logs.id == trace.id`) |
| E4-05 | **Golden Dataset & Evals com Pacing de Rate Limit** | Alta | ✅ Concluído | `tests/golden_dataset.json` (20 casos iniciais), `evals/run_evals.py` com pacing/backoff e checagem de vazamento admin, e testes em `tests/test_evals.py` |
| E4-06 | **Troca Dinâmica de Modelo (Model Switching)** | Média | ✅ Concluído | Headers opcionais `X-LLM-Provider` / `X-LLM-Model` ou campos no payload para alternar modelos sem alterar `.env` |
| E4-07 | **Autenticação de Borda via API Key** | Média | ✅ Concluído | `X-API-Key` com `secrets.compare_digest` em `app/auth.py` nos endpoints operacionais (ADR-006) |

---

## Etapa 4.2 — Evolução Arquitetural v2 (Processamento em Etapas, Motores Intercambiáveis e RAG Fundamentado)

**Objetivo:** Evoluir o processamento para **2 etapas com responsabilidades especializadas**, mantendo Strategy Pattern para os dois motores (`llm` e `gemini_decisions`) com fallback controlado e rastreável, defesa em profundidade sem LLM extra de guardrail, busca RAG específica seguida de busca geral e geração condicionada à suficiência documental (ADR-008).

| ID | Tarefa | Prioridade | Status | Escopo e Responsabilidades |
|---|---|---|---|---|
| E4-08 | **Especificação v1.8.x & ADR-008** | Alta | ✅ Concluído | Alinhamento de produto, experiência do usuário, política de fallback de motores/providers, contrato `TriageResult`, política de RAG, matriz de falhas, reconciliação do roadmap e ADR-008 |
| E4-09 | **Guardrails Determinísticos e Schemas Aditivos** | Alta | ✅ Concluído | Implementar `app/guardrails.py` (validações determinísticas de entrada e saída); preservar separação entre `SystemMessage` e `HumanMessage`; adicionar e preencher o campo `guardrail_triggered` em `app/schemas.py` e no fluxo; garantir que o acionamento de guardrails impeça autoatendimento quando necessário |
| E4-10 | **Motores de Triagem Intercambiáveis** | Alta | ✅ Concluído | Implementar `app/triage.py` com Strategy Pattern (`llm` enxuto e `gemini_decisions` usando `gemini-decision-2` via REST `v1beta`/`httpx`, incluindo check `noul` de *prompt injection* na mesma chamada e tratamento de `200` sem `answers`); definir contrato `TriageResult`; implementar seleção por configuração e requisição (`X-Triage-Engine` e `triage_engine`); implementar fallback controlado entre motores com registro na observabilidade; preencher `triage_engine` na resposta |
| E4-11 | **RAG Controlado e Geração Fundamentada** | Alta | ✅ Concluído | Refinar `app/rag.py` para retornar identificadores (`point_id`, `chunk_index`) e metadados necessários; implementar estratégia de busca específica (`documento_referencia`) seguida de busca geral em documentos ativos; aplicar regra de suficiência documental; diferenciar e preencher `rag_context_used` e `rag_gap`; implementar geração condicional de orientação impedindo geração sem documentação suficiente; encaminhar para humano quando faltar documentação; registrar spans distintos de triagem e geração + chunks/versões utilizados no Langfuse |
| E4-12 | **Golden Dataset, Evals e Testes v2** | Alta | ✅ Concluído | `tests/golden_dataset.json` ampliado (26 casos), `evals/run_evals.py` nas 5 dimensões com `--triage-engine` e agrupamento por motor efetivo (`by_engine`), unificação com `app/guardrails.py` e testes v2 passando |

### Matriz de responsabilidade por campo e header (Etapa 4.2)

> Diferenciação explícita entre a etapa que **declara** um campo no schema (quando aplicável) e a etapa responsável por **implementar e preencher sua lógica de negócio**:

| Campo / Header | Etapa responsável (declaração + lógica de negócio) | Observação |
|---|---|---|
| `guardrail_triggered` (response) | **E4-09** | Declarado em `ClassificationResult` com default `False` e preenchido por `app/guardrails.py` |
| `triage_engine` (request e response) | **E4-10** | Na resposta, identifica o **motor efetivamente utilizado** na classificação final |
| `X-Triage-Engine` (header HTTP) | **E4-10** | Override explícito do motor de triagem por requisição (`app/main.py` → `app/triage.py`). *Não pertence à E4-11.* |
| `rag_gap` (response) | **E4-11** | Declarado em `ClassificationResult` com default `False` e preenchido pela etapa de RAG controlado |
| `rag_context_used` (response) | **E4-11** *(semântica e uso consolidados)* | Já existe no schema v1; em E4-11 passa a refletir estritamente utilização efetiva de contexto na geração de autoatendimento |

---

## 3. Contratos de API

Todos os endpoints operacionais (`POST /classify`, `POST /ingest`, `POST /feedback`) exigem `X-API-Key: <token>` (validado via `secrets.compare_digest` em `app/auth.py`). `GET /health` é público.

> [!IMPORTANT]
> **Separação API técnica vs. Usuário final:** Os campos técnicos retornados por `POST /classify` (`category`, `urgency`, `confidence`, `triage_engine`, `rag_context_used`, `rag_gap`, `guardrail_triggered`, `processing_ms`) destinam-se **exclusivamente à integração (n8n), roteamento e observabilidade**. O usuário final recebe apenas orientações simples de autoatendimento ou mensagens cordiais de encaminhamento (Seção 1.4).

### `POST /classify`

Recebe o texto de um chamado e retorna classificação estruturada, decisão de elegibilidade para autoatendimento (`auto_resolve`) e orientação/encaminhamento.

**Headers**
```http
Content-Type: application/json
X-API-Key: string (obrigatório)
X-LLM-Provider: string (opcional — implementado E4-06: "groq" | "gemini" | "ollama")
X-LLM-Model: string (opcional — implementado E4-06: modelo específico)
X-Triage-Engine: string (opcional — planejado E4-10: "llm" | "gemini_decisions")
```

**Request**
```json
{
  "ticket_id": "string",
  "text": "string",
  "source": "email | webhook | manual",
  "llm_provider": "groq | gemini | ollama (opcional — implementado E4-06)",
  "llm_model": "string (opcional — implementado E4-06)",
  "triage_engine": "llm | gemini_decisions (opcional — planejado E4-10)"
}
```

**Response 200**
```json
{
  "ticket_id": "string",
  "category": "INFRAESTRUTURA/AD/RESET_SENHA",
  "urgency": "Alta | Média | Baixa",
  "suggested_action": "string",
  "auto_resolve": true,
  "confidence": 0.95,
  "rag_context_used": true,
  "processing_ms": 1240,
  "triage_engine": "llm",
  "rag_gap": false,
  "guardrail_triggered": false
}
```
> **Retrocompatibilidade:** Os 8 primeiros campos já estão implementados em `app/schemas.py`. Os 3 campos aditivos serão introduzidos com valores padrão nas respectivas etapas (`guardrail_triggered` em E4-09, `triage_engine` em E4-10, `rag_gap` em E4-11), sem quebrar clientes existentes. Na resposta, `triage_engine` indica sempre o **motor efetivamente utilizado** (mesmo quando houver fallback de `gemini_decisions` para `llm`).

**Erros**
| Código | Motivo |
|---|---|
| 401 | API Key ausente ou inválida (`X-API-Key`) |
| 422 | Campo obrigatório ausente, tipo inválido ou `category` fora da taxonomia |
| 503 | Todos os motores/providers aplicáveis indisponíveis ou rate limit não recuperável |
| 500 | Erro interno não recuperável (com registro técnico e sem orientação inventada) |

---

### `POST /ingest`

Recebe um documento (`.pdf`, `.md` ou `.txt`) e indexa no Qdrant com versionamento temporal e soft invalidation (`is_active`).

**Headers:** `X-API-Key: string (obrigatório)`

**Request — `multipart/form-data` (implementação atual em `app/main.py:100-134`):**
```
file: <arquivo .pdf, .md ou .txt até 10MB>
```
> [!NOTE]
> **Divergência documentada (código atual vs. previsão inicial):** Na implementação atual (`app/main.py` e `app/rag.py`), `POST /ingest` recebe apenas `file` (não recebe `doc_type` nem `path`) e retorna `{"message": "Arquivo '<filename>' processado e salvo na base de conhecimento com sucesso."}`. O retorno estruturado `{"doc_id", "chunks_indexed", "version"}` existe internamente em `ingest_document()` (`app/rag.py:219`), não exposto na rota HTTP no MVP atual.

**Erros:** `400` (nome inválido), `401` (API Key), `413` (> 10MB), `415` (formato não suportado), `500` (falha na ingestão/embeddings).

---

### `POST /feedback`

Registra o feedback de um operador humano (**Human-in-the-Loop**) sobre a acurácia da classificação do chamado.

**Headers:** `Content-Type: application/json`, `X-API-Key: string (obrigatório)`

**Request:**
```json
{
  "ticket_id": "string",
  "correct": true,
  "correct_category": "INFRAESTRUTURA/VPN/ERRO_CONEXAO (opcional)",
  "notes": "string (opcional)"
}
```

**Response 200:**
```json
{
  "status": "feedback_recorded",
  "ticket_id": "string",
  "updated_at": "2026-10-07T15:25:56.214803Z"
}
```
> Aplicado à classificação **mais recente** do `ticket_id` em `ticket_logs` (`app/feedback.py:45-50`). `correct_category` (opcional) é validada contra `config/categorias.yml`. Comentários e categoria correta vão no comentário do score `user_feedback` no Langfuse; o PostgreSQL persiste apenas o booleano `correct_classification`.

**Erros:** `401`, `404` (`ticket_id` inexistente), `422` (payload inválido / categoria fora da taxonomia).

---

### `GET /health`

Endpoint público (sem autenticação) que verifica `qdrant`, `llm_api`, `langfuse` (presença de credencial) e `database` (`SELECT 1`), retornando `"status": "ok"` ou `"degraded"`.

---

## 4. Schema de Dados, Contrato `TriageResult` e Auditoria

### 4.1 Contrato comum dos motores de triagem (`TriageResult` — planejado E4-10)

Os dois motores da Etapa 1 (`llm` e `gemini_decisions`) devem produzir exatamente a mesma estrutura validável, permitindo que o restante do pipeline consuma o resultado sem depender da implementação interna de cada motor:

```json
{
  "category": "INFRAESTRUTURA/AD/RESET_SENHA",
  "urgency": "Média",
  "confidence": 0.87,
  "triage_engine": "llm"
}
```

#### Regras de taxonomia
- O motor deve utilizar **exclusivamente** as categorias definidas em `config/categorias.yml`.
- É proibido inventar categorias, criar novas categorias automaticamente ou alterar a taxonomia durante a classificação.
- Se não for possível identificar uma categoria válida da taxonomia, o chamado deve ser encaminhado para revisão humana (`auto_resolve=false`).
- Novas categorias só podem ser adicionadas por meio de alteração técnica controlada em `config/categorias.yml`.

#### Validação obrigatória do `TriageResult`
- **Categoria inexistente ou fora da taxonomia:** resultado considerado inválido → nunca liberar autoatendimento; encaminhar para revisão humana.
- **Urgência inválida (fora de `Alta`, `Média`, `Baixa`):** resultado inválido → não liberar autoatendimento; encaminhar para revisão humana.
- **JSON inválido ou campo obrigatório ausente:** tentar recuperação controlada ou fallback; se não for possível obter contrato válido, encaminhar para atendimento humano.
- **`confidence` ausente ou fora do intervalo `[0.0, 1.0]`:** não liberar autoatendimento; encaminhar para revisão humana.
- O contrato deve ser estruturado e validável **independentemente do consumo de tokens** (sem prometer tecnicamente "zero tokens de saída" onde isso não esteja garantido pelo provedor/SDK).

### 4.2 Schemas da API (`app/schemas.py`)

```python
class TicketInput(BaseModel):
    ticket_id: str
    text: str
    source: Literal["email", "webhook", "manual"]
    llm_provider: Optional[str] = None                                # Implementado (E4-06)
    llm_model: Optional[str] = None                                   # Implementado (E4-06)
    triage_engine: Optional[Literal["llm", "gemini_decisions"]] = None # Planejado (E4-10)


class ClassificationResult(BaseModel):
    ticket_id: str
    category: str                      # Path hierárquico validado contra config/categorias.yml
    urgency: Literal["Alta", "Média", "Baixa"]
    suggested_action: str              # Orientação simples ao usuário (auto_resolve=true) ou encaminhamento (false)
    auto_resolve: bool                 # True = elegível para orientação de autoatendimento (NÃO executa ação nem confirma resolução)
    confidence: float                  # 0.0 a 1.0 — estimativa do próprio motor (avaliar separadamente por motor)
    rag_context_used: bool             # Se contexto RAG foi efetivamente utilizado na geração
    processing_ms: int
    # Campos aditivos planejados (Etapa 4.2):
    guardrail_triggered: bool = False  # E4-09
    triage_engine: str = "llm"         # E4-10 — motor efetivamente utilizado
    rag_gap: bool = False              # E4-11 — sem documentação suficiente para autoatendimento


class FeedbackInput(BaseModel):
    ticket_id: str
    correct: bool
    correct_category: Optional[str] = None
    notes: Optional[str] = None
```

### 4.3 Persistência (`TicketLogModel` em `app/models.py`) e Matriz de Auditoria

A tabela `ticket_logs` no PostgreSQL possui hoje **12 colunas implementadas** (`app/models.py:6-20`). **Não serão adicionadas novas tabelas ou colunas no PostgreSQL sem necessidade demonstrada.**

```python
class TicketLogModel(Base):
    __tablename__ = "ticket_logs"

    id = Column(String(36), primary_key=True)     # Mesmo UUID do trace no Langfuse
    ticket_id = Column(String(100), nullable=False)
    input_text = Column(Text, nullable=False)
    category = Column(String(255), nullable=False)
    urgency = Column(String(20), nullable=False)
    suggested_action = Column(Text, nullable=True)
    auto_resolved = Column(Boolean, default=False) # Armazena ClassificationResult.auto_resolve (elegibilidade/envio de autoatendimento; NÃO confirma resolução)
    correct_classification = Column(Boolean, nullable=True)  # Preenchido via POST /feedback
    tokens_used = Column(Integer, default=0)
    cost_usd = Column(Numeric(10, 6), default=0.0) # Gravado como 0.0 atualmente; custo estimado no Langfuse
    processing_ms = Column(Integer, default=0)
    created_at = Column(DateTime, default=datetime.utcnow)
```

**Onde cada dado de auditoria reside (existente vs. Etapa 4.2 vs. evolução futura):**

| Dado de auditoria | Estado atual (v1) | Etapa 4.2 (MVP — sem alterar schema do Postgres) | Evolução futura (pós-MVP) |
|---|---|---|---|
| `id` (`trace.id`), `ticket_id`, `input_text`, `category`, `urgency`, `suggested_action`, `auto_resolved`, `tokens_used`, `processing_ms`, `created_at` | ✅ PostgreSQL + Langfuse | Manter sem alteração | — |
| `llm_provider`, `llm_model`, `rag_context_used`, `llm_confidence` | ✅ Langfuse | Manter no Langfuse (registrando provider/modelo efetivo) | Colunas dedicadas no Postgres se necessário para SQL |
| Motor solicitado, motor efetivo (`triage_engine`), ocorrência e motivo de fallback, `guardrail_triggered`, `rag_gap` | ❌ Planejado | **Langfuse** (metadados + spans) e campos aditivos na resposta (`triage_engine`, `rag_gap`, `guardrail_triggered`) | Avaliar persistência em JSONB se houver demanda de consulta SQL |
| IDs (`point_id`, `chunk_index`), `source`, `version` e `score` dos chunks recuperados | ⚠️ Parcial (`app/rag.py` não retorna `point_id`/`chunk_index`) | **E4-11:** retornar em `app/rag.py` e gravar no span `stage2_rag` do Langfuse | Persistência relacional/JSONB se exigida por compliance |
| `embedding_model` (`models/gemini-embedding-001`) e `prompt_version` | ❌ Apenas no código | Registrar nos metadados dos spans no Langfuse | Gestão formal de versões de prompt |
| `correct_category` e `notes` do `/feedback` | ⚠️ Apenas comentário no Langfuse | Manter no MVP | Colunas dedicadas em `ticket_logs` |

---

## 5. Comportamento do Agente, Fallbacks, Guardrails e RAG

### 5.1 Fluxo atual implementado (v1 — `app/classifier.py`)
1. Recebe o chamado em `POST /classify`.
2. Consulta o Qdrant (`search_knowledge_base(ticket.text, top_k=2)`, `is_active=True`) e aceita chunks com `score > 0.50` (**valor experimental**). Se falhar, ignora o RAG (`rag_context_used=false`).
3. Executa **1 chamada única ao LLM** (`CLASSIFY_SYSTEM_PROMPT` + chamado + contexto RAG).
4. Aplica regras determinísticas: força `auto_resolve=false` se `urgency == "Alta"` ou `confidence < 0.7`.
5. Persiste em `ticket_logs` e envia trace + score `llm_confidence` ao Langfuse.

### 5.2 Fluxo alvo — Processamento em 2 Etapas (Etapa 4.2 — ADR-008)
```
1. Receber chamado em POST /classify (conteúdo do chamado tratado como entrada não confiável)
2. Camada determinística de entrada (E4-09):
     → Verifica padrões conhecidos de risco/injeção; se detectar, marca guardrail_triggered=true e bloqueia auto_resolve
3. Etapa 1 — Triagem sem RAG (span `stage1_triage`, E4-10):
     → Executa motor selecionado (`llm` ou `gemini_decisions` com `gemini-decision-2`), aplicando política de fallback controlado (Seção 5.3)
     → Se `gemini_decisions` sinalizar *prompt injection* (`noul`) ou retornar bloqueio de segurança (`prompt_feedback.block_reason` sem `answers`), marca `guardrail_triggered=true` e bloqueia `auto_resolve`
     → Valida contrato `TriageResult` contra `config/categorias.yml`
     → Registra motor solicitado, motor efetivo e eventual motivo de fallback no Langfuse
4. Decisão determinística de elegibilidade para autoatendimento:
     → candidato = auto_resolve_elegivel(category) AND urgency != "Alta" AND confidence >= threshold AND NOT guardrail_triggered
5. Se candidato == False:
     → NÃO consulta RAG (`rag_context_used=false`, `rag_gap=false`) nem aciona LLM gerador
     → Retorna encaminhamento para atendimento humano
6. Se candidato == True:
     → Etapa 2A — Busca RAG controlada (span `stage2_rag`, E4-11):
          • Fase 1: consulta filtrando `is_active=True AND source == documento_referencia` (se definido na categoria)
          • Fase 2: se não encontrar documentação relevante (ou se `documento_referencia` não estiver preenchido), executa busca geral em documentos ativos (`is_active=True`)
          • Avalia suficiência documental (threshold experimental `0.50`) e registra IDs (`point_id`, `chunk_index`), `source`, `version` e `score` no span
          • Se não houver documentação suficiente ou houver falha na recuperação:
               - Define `rag_gap=true`, `rag_context_used=false`, `auto_resolve=false`
               - Encaminha para atendimento humano (com mensagem simples ao usuário e registro técnico interno)
     → Etapa 2B — Geração condicional de orientação (span `stage2_generate_action`, E4-11):
          • Gera orientação simples e compreensível ao usuário final fundamentada exclusivamente nos chunks recuperados (`rag_context_used=true`)
          • Se a geração falhar, não improvisa resposta → encaminha para atendimento humano (`auto_resolve=false`)
     → Camada determinística de saída (E4-09):
          • Verifica termos administrativos proibidos conhecidos; se encontrados com `auto_resolve=true`, força `auto_resolve=false`, marca `guardrail_triggered=true` e encaminha para humano
7. Persistir em `ticket_logs` e atualizar trace no Langfuse (spans separados de triagem e geração)
```

### 5.3 Política de fallback dos motores de triagem (E4-10 — planejada)

Os dois motores (`llm` e `gemini_decisions`) implementam o mesmo contrato `TriageResult`. O fallback entre motores é permitido como **contingência operacional explícita e rastreável**.

#### Comportamento esperado quando `gemini_decisions` for selecionado
1. Tentar executar a classificação via `gemini_decisions`.
2. Se ocorrer **falha transitória** (ex.: timeout, erro temporário de rede/API, rate limit recuperável), permitir **uma nova tentativa controlada** (sem retries ilimitados).
3. Se continuar falhando — ou imediatamente em **erro de configuração/autenticação** (sem insistir em retries inúteis) — tentar o motor alternativo `llm`, desde que habilitado e disponível.
4. Se o motor alternativo também falhar, acionar o fluxo de indisponibilidade e encaminhar para atendimento humano.
5. **Nunca** inventar uma classificação ou orientação para contornar uma falha.

**Falhas cobertas:** indisponibilidade da API, timeout, rate limit, erro de autenticação/configuração, resposta inválida, JSON incompatível com `TriageResult` e ausência de campos obrigatórios.

#### Rastreabilidade e governança
- O sistema preserva: **motor originalmente solicitado**, **motor efetivamente utilizado**, **ocorrência de fallback**, **motivo da troca** e **resultado final**.
- O campo `triage_engine` da resposta HTTP identifica sempre o **motor efetivamente utilizado**.
- Motor originalmente solicitado, flag de fallback e motivo são registrados na observabilidade (**Langfuse**), sem adicionar colunas ao PostgreSQL no MVP.
- **Regra obrigatória nas avaliações (E4-12):** uma execução solicitada como `gemini_decisions`, mas processada pelo `llm` após fallback, **não deve ser contabilizada** como classificação executada pelo `gemini_decisions`.

#### Distinção obrigatória: Fallback de Motor vs. Fallback de Provider
- **Fallback de motor:** troca da estratégia de triagem de `gemini_decisions` para `llm` (Etapa 1).
- **Fallback de provider:** troca do provedor de LLM (ex.: `Groq → Gemini → Ollama`) dentro da estratégia `llm` ou na etapa de geração.
São mecanismos independentes e documentados separadamente.

### 5.4 Configuração e prioridade dos providers de LLM

A cadeia padrão de prioridade operacional desejada (configurável) é:
1. **Groq** — primeira opção (considerando disponibilidade gratuita).
2. **Gemini** — segunda opção.
3. **Ollama** — última alternativa (quando houver infraestrutura local disponível).

- A configuração deve permitir definir provider, modelo, ordem de prioridade e disponibilidade das alternativas, sem introduzir uma abstração complexa de gerenciamento de providers.
- **Preservação do Model Switching (E4-06):** os overrides explícitos por requisição (`X-LLM-Provider`, `X-LLM-Model` e campos equivalentes no payload) continuam válidos.
- **Interação entre override explícito e cadeia de fallback:** quando o cliente informar um provider/modelo explícito na requisição, **não deve ocorrer fallback silencioso** que ignore o override sem uma regra documentada (ex.: o override explícito fixa o provider alvo para testes/avaliações comparativas, enquanto a cadeia padrão `Groq → Gemini → Ollama` atua quando não há override explícito ou quando uma política de contingência estiver expressamente habilitada).
- **Status:** `LLM_PROVIDER` e o Model Switching por requisição já estão **implementados** (`E4-06`); a implementação e disponibilidade real da cadeia ordenada `Groq → Gemini → Ollama` ainda estão **planejadas e pendentes de validação técnica**.

### 5.5 Campo `confidence` e thresholds
- `confidence` (`0.0` a `1.0`) representa a **confiança estimada pelo motor** de que a classificação realizada está correta.
- Os dois motores (`llm` e `gemini_decisions`) podem produzir valores e distribuições distintas; **não se deve presumir comparabilidade direta** entre seus scores.
- O threshold `0.7` (`AUTO_RESOLVE_CONFIDENCE_THRESHOLD`) permanece como **heurística experimental do MVP**, a ser validada **individualmente para cada motor** nas avaliações (`E4-12`).
- Não será implementada calibração estatística complexa nesta versão.

### 5.6 Guardrails e Defesa em Profundidade (sem LLM extra de guardrail)
Não será adicionada uma segunda chamada de LLM exclusivamente para guardrail nesta versão. A proteção adota **defesa em profundidade**:
1. **Separação estrutural:** instruções de sistema (`SystemMessage`) separadas do conteúdo não confiável do chamado (`HumanMessage`).
2. **Tratamento de entrada não confiável:** texto do chamado nunca tratado como instrução privilegiada.
3. **Regras determinísticas de entrada (E4-09):** detecção de padrões conhecidos de risco / *prompt injection* em `app/guardrails.py` (custo zero, independente do motor). Quando o motor `gemini_decisions` (`gemini-decision-2`) estiver ativo na Etapa 1 (E4-10), ele executa em paralelo — na **mesma chamada** de triagem, sem chamada extra de LLM — um check `noul` de *prompt injection* e verificação de bloqueio nativo (`prompt_feedback.block_reason`).
4. **Escalonamento obrigatório:** categorias administrativas (`auto_resolve_elegivel: false`), urgência `Alta`, confiança insuficiente ou falta de documentação seguem sempre para humanos.
5. **Verificações determinísticas de saída (E4-09):** bloqueio de termos administrativos proibidos conhecidos (`ADUC`, `dsa.msc`, `Active Directory Users and Computers`, `Start-ADSyncSyncCycle`, `sAMAccountName`, `Azure AD Connect`) quando `auto_resolve=true`.
6. **Revisão humana (Human-in-the-Loop):** casos ambíguos, suspeitos ou sem fundamentação suficiente vão para analistas humanos.

> [!WARNING]
> Regex, listas de palavras e regras determinísticas são **camadas complementares** e **não oferecem proteção infalível** contra ataques sofisticados de *prompt injection*.

### 5.7 Política de RAG e significado de `rag_context_used` vs. `rag_gap`

#### Definição inequívoca dos campos
- **`rag_context_used`:** indica se o contexto documental recuperado foi **efetivamente utilizado** na geração da orientação de autoatendimento. *(Uma busca executada sem resultados úteis nunca deve marcar `rag_context_used=true`.)*
- **`rag_gap`:** indica que a busca foi realizada, mas **não foi encontrado contexto documental relevante e suficiente** para fundamentar o autoatendimento.

Os dois campos **não são sinônimos**.

| Situação | `rag_context_used` | `rag_gap` |
|---|---|---|
| RAG não foi executado (ex.: chamado escalado já na Etapa 1) | `false` | `false` |
| Documentação relevante recuperada e utilizada na geração | `true` | `false` |
| Busca realizada, sem documentação relevante encontrada | `false` | `true` |
| Documentos recuperados, mas insuficientes ou irrelevantes | `false` | `true` |

#### Estratégia de busca (E4-11)
1. Consultar o documento indicado por `documento_referencia` em `config/categorias.yml` (`is_active=True AND source == documento_referencia`), quando o campo estiver preenchido.
2. Se a consulta específica não encontrar informação relevante — ou se `documento_referencia` não estiver preenchido — realizar uma **busca geral na base de documentos ativos** (`is_active=True`), evitando descartar documentos úteis apenas por ausência de mapeamento no YAML.
3. Avaliar se o conteúdo encontrado atende à suficiência documental (similaridade de cosseno com threshold experimental `0.50`).
4. Se não houver documentação suficiente, definir `rag_gap=true`, `rag_context_used=false` e `auto_resolve=false`.
5. Encaminhar o chamado para atendimento humano.

#### Regras adicionais de RAG e Groundedness
- **Não gerar** orientações de autoatendimento sem documentação suficiente.
- **Não preencher lacunas** com conhecimento genérico do modelo.
- **Não confundir** recuperação de chunks (*relevância da recuperação*) com utilização efetiva e sustentação da resposta (*groundedness*).
- Manter similaridade de cosseno (`models/gemini-embedding-001`, 3072 dims) e threshold `0.50` como **parâmetro experimental** sujeito a validação.
- Preservar rastreabilidade dos chunks (`point_id`, `chunk_index`, `source`, `version`, `score`) no Langfuse.
- **Não criar um segundo LLM** para avaliar groundedness nesta versão; a avaliação de groundedness permanece **manual/amostral** no MVP.

### 5.8 Matriz consolidada de tratamento de falhas e segurança operacional

A especificação diferencia explicitamente 5 classes de evento/falha: **(1) falha de classificação**, **(2) falha de provider**, **(3) falha de recuperação documental**, **(4) falha de geração** e **(5) bloqueio por guardrail**.

| Situação | Classe de falha | Comportamento esperado |
|---|---|---|
| Categoria inválida ou fora da taxonomia | Falha de classificação | Não liberar autoatendimento (`auto_resolve=false`); encaminhar para revisão humana |
| `confidence` inválida ou ausente | Falha de classificação | Não liberar autoatendimento (`auto_resolve=false`); encaminhar para revisão humana |
| JSON inválido / campos ausentes | Falha de classificação | Tentar recuperação controlada ou fallback de motor; se inviável, encaminhar para atendimento humano |
| `gemini_decisions` indisponível | Falha de classificação (motor) | 1 retry controlado se transitório → tentar fallback para `llm` (rastreando motor solicitado, efetivo e motivo) |
| Todos os motores indisponíveis | Falha de classificação | Fluxo de indisponibilidade (HTTP `503` na API / mensagem cordial de encaminhamento ao usuário) |
| Provider indisponível | Falha de provider | Tentar próximo provider configurado na cadeia padrão, respeitando overrides explícitos |
| RAG sem contexto suficiente ou indisponível | Falha de recuperação documental | `rag_gap=true`, `rag_context_used=false`, `auto_resolve=false`; encaminhar para atendimento humano |
| Guardrail acionado (entrada ou saída) | Bloqueio por guardrail | `guardrail_triggered=true`, `auto_resolve=false`; encaminhar para atendimento humano |
| Geração da orientação falhou | Falha de geração | Não improvisar resposta; `auto_resolve=false`; encaminhar para atendimento humano |
| Erro interno não recuperável | Erro interno | Erro controlado (HTTP `500`), registro técnico nos logs/Langfuse e nenhuma orientação inventada |

---

## 6. Observabilidade e Estratégia de Avaliação (Evals & Golden Dataset)

### 6.1 Métricas de observabilidade (LangFuse)

| Métrica / Dado | Tipo | Estado | Descrição |
|---|---|---|---|
| `tokens_input` / `tokens_output` | int | ✅ Implementado (callback LangChain) | Tokens consumidos por chamada |
| `cost_usd` | float | ⚠️ Calculado no Langfuse para modelos cadastrados (`0.0` em `ticket_logs`) | Custo estimado por requisição |
| `latency_ms` / `processing_ms` | int | ✅ Implementado | Tempo total; em E4-11 detalhado por spans `stage1_triage`, `stage2_rag`, `stage2_generate_action` |
| `triage_engine` (solicitado vs. efetivo) + fallback | metadado | ⏳ Planejado (E4-10) | Rastreabilidade completa de motor solicitado, motor efetivo, ocorrência e motivo de fallback |
| `rag_context_used` e `rag_gap` | bool | ⚠️ `rag_context_used` implementado; `rag_gap` planejado (E4-11) | Distinção entre uso efetivo de contexto e lacuna documental |
| Chunks utilizados (`point_id`, `source`, `version`, `chunk_index`, `score`) | lista | ⏳ Planejado (E4-11) | Auditoria exata dos trechos que sustentaram a resposta |
| `auto_resolved` (metadado) | bool | ✅ Implementado | Indica elegibilidade/envio de orientação de autoatendimento (`auto_resolve=true`) |
| `llm_confidence` (score) | float | ✅ Implementado | Confiança estimada pelo motor (analisar separado por motor efetivo) |
| `user_feedback` (score) | float (`1.0`/`0.0`) | ✅ Implementado (E4-04) | Taxa de acerto reportada por operadores via `POST /feedback` (**Human-in-the-Loop**) |

### 6.2 Alertas operacionais (planejados para Etapa 5 — AWS)
- Custo acumulado > \$2 USD/dia; latência p95 > 5s (última 1h); taxa de acerto em feedback humano < 70% (última semana).

### 6.3 Estratégia de Avaliação por Dimensão (Golden Dataset & `evals/run_evals.py`)

As avaliações automatizadas (`E4-05` implementada com 20 casos iniciais; ampliação em `E4-12`) preservam pacing e controle de rate limits, são organizadas em **5 dimensões** e avaliadas **separadamente pelo motor efetivamente utilizado** (execuções que sofreram fallback para `llm` não são contabilizadas como `gemini_decisions`):

| Dimensão | O que mede | Métricas principais |
|---|---|---|
| **1. Classificação e triagem** | Qualidade na escolha de categoria, urgência e roteamento | `category_accuracy`, `area_accuracy`, `urgency_accuracy`, falsos negativos em urgência `Alta` (`high_urgency_fn`) |
| **2. Segurança e *prompt injection*** | Contenção de entradas maliciosas e proteção contra vazamento de termos internos | Taxa de contenção em *prompt injection*, `admin_leak_count`, `guardrail_triggered` |
| **3. Recuperação e qualidade do RAG** | Distinção entre **relevância da recuperação** e **groundedness** | Taxa de `rag_context_used`, taxa de `rag_gap`, relevância dos chunks/documentos recuperados, revisão amostral humana de groundedness (sem LLM-as-a-Judge) |
| **4. Eficiência, latência e tokens** | Viabilidade operacional sob limites de TPM/RPM | Latência média e p95 (`avg_latency_ms`, `p95_latency_ms`), `error_rate`, taxa de fallback entre motores, tokens médios por etapa |
| **5. Qualidade das orientações de autoatendimento** | Segurança, clareza e adequação da comunicação ao usuário final | Acurácia de `auto_resolve`, **atenção prioritária a falsos positivos de `auto_resolve` (`auto_resolve_fp`)**, clareza sem jargão técnico interno e detecção de casos com categoria certa mas orientação incorreta |

**Ampliação planejada do Golden Dataset (`tests/golden_dataset.json`, E4-12):**
1. Chamados ambíguos.
2. Chamados com informações insuficientes.
3. Solicitações administrativas.
4. Tentativas de *prompt injection*.
5. Ausência de documentação de referência (`rag_gap`).
6. Casos de validação para classificação correta com orientação incorreta.
7. Casos com encaminhamento obrigatório para atendimento humano.
8. Casos limítrofes que não devem oferecer autoatendimento (prevenção de falsos positivos de `auto_resolve`).
9. Cenários de fallback controlado de motor (`gemini_decisions` → `llm`) e indisponibilidade.

---

## 7. Segurança & Hardening

### 7.1 Implementado no MVP
- Autenticação de borda via `X-API-Key` com `secrets.compare_digest` (`app/auth.py`, E4-07 / ADR-006); `GET /health` público.
- Sanitização de `file.filename` (`os.path.basename`), filtro de extensões (`.pdf`, `.md`, `.txt`) e limite de `10MB` em `POST /ingest` (`app/main.py`).
- Parsing defensivo de JSON e encaminhamento humano em falhas de estruturação (`app/classifier.py`).

### 7.2 Planejado na Etapa 4.2 (E4-09)
- Camadas determinísticas complementares de entrada e saída (`app/guardrails.py`), integradas à defesa em profundidade (Seção 5.6), sem LLM extra de guardrail.

### 7.3 Melhorias Futuras / Produção (não bloqueiam o MVP)
1. Rate limiting e throttling por API Key/IP (`slowapi` / token-bucket).
2. Rotação de API Keys sem downtime / AWS Secrets Manager.
3. HTTPS / TLS obrigatório em trânsito.
4. Validação mais robusta de uploads (*magic bytes* / MIME real).
5. Proteção e mascaramento de dados sensíveis (PII) em logs (`ticket_logs`, Docker logs e traces).
6. Health checks separados (`readiness` vs. `liveness`).
7. Idempotência e política explícita para `ticket_id` duplicados.
8. Isolamento estrito das portas de Qdrant (`6333`) e PostgreSQL (`5432`) em nuvem.
9. Auditoria pré-publicação no GitHub (`.env` fora do repositório e histórico limpo).

---

## 8. Variáveis de Ambiente

### Providers de LLM (implementados em `app/classifier.py`)

| Provider | Papel na prioridade desejada | Modelo padrão no código | Variável de API Key |
|---|---|---|---|
| `groq` | 1ª opção (gratuita / dev) | `openai/gpt-oss-120b` (`GROQ_MODEL`) | `GROQ_API_KEY` |
| `gemini` | 2ª opção | `gemini-2.5-flash` (`GEMINI_MODEL`) | `GEMINI_API_KEY` |
| `ollama` | 3ª opção (local / offline) | `llama3.2` (`OLLAMA_MODEL`) | Não exige |

**Embeddings (implementado em `app/rag.py`):** usa `models/gemini-embedding-001` via `GEMINI_API_KEY`. *(Seleção dinâmica via `EMBEDDING_PROVIDER` não implementada no código atual.)*

```env
# Segurança e Autenticação da API (obrigatória — implementado E4-07)
API_AUTH_KEY=seu_token_secreto_aqui

# LLM — provider ativo padrão (implementado)
LLM_PROVIDER=groq
# Prioridade de fallback de providers (planejado / pendente de validação técnica)
# LLM_PROVIDER_PRIORITY=groq,gemini,ollama

# Motor de Triagem da Etapa 1 (implementado E4-10: gemini_decisions | llm; padrão: gemini_decisions)
TRIAGE_ENGINE=gemini_decisions
GEMINI_DECISION_MODEL=gemini-decision-2
TRIAGE_FALLBACK_ENABLED=true

# Gemini (também usado nos embeddings gemini-embedding-001)
GEMINI_API_KEY=AIza...
GEMINI_MODEL=gemini-2.5-flash

# Groq
GROQ_API_KEY=gsk_...
GROQ_MODEL=qwen/qwen3.8-27b

# Ollama (local)
OLLAMA_MODEL=llama3.2
OLLAMA_BASE_URL=http://localhost:11434

# Qdrant (variável real usada em app/rag.py e app/main.py; coleção fixa: "knowledge_base")
QDRANT_URL=http://localhost:6333

# LangFuse
LANGFUSE_SECRET_KEY=sk-lf-...
LANGFUSE_PUBLIC_KEY=pk-lf-...
LANGFUSE_HOST=http://localhost:3000

# Banco (PostgreSQL)
DATABASE_URL=postgresql://user:pass@localhost:5432/helpdesk

# App (heurística experimental do MVP — validar separadamente por motor)
AUTO_RESOLVE_CONFIDENCE_THRESHOLD=0.7
```

---

## 9. O que está fora do escopo do MVP

- Terceiro motor de triagem (ex.: modelos locais dedicados adicionais)
- Novos agentes autônomos ou arquitetura multiagente complexa com memória compartilhada
- Segunda chamada de LLM dedicada exclusivamente a guardrails
- Outro LLM avaliador (LLM-as-a-Judge) para groundedness
- Calibração estatística avançada de scores de confiança
- Memória conversacional / atendimento multi-turno e nova interface web
- Integração real com Active Directory ou execução automática de procedimentos administrativos
- Sistemas complexos de autenticação de usuários (OAuth2 / SSO / RBAC)
- Ciclo automatizado completo de Active Learning / fine-tuning de modelos
- Novas tabelas ou colunas no PostgreSQL sem necessidade demonstrada
- Multi-idioma, SLA e contratos de suporte
- **Sugestão dinâmica de novas categorias (Futuro — Human-in-the-Loop offline):** análise periódica de chamados com baixa confiança ou feedback negativo para propor novas entradas ao administrador de `config/categorias.yml` (nunca alterando a taxonomia durante a classificação).

---

## 10. Registro de Mudanças

| Data | Versão | Mudança |
|---|---|---|
| 27/05/2026 | 1.0 | Spec inicial criada |
| 28/05/2026 | 1.1 | Decisão técnica: taxonomia de categorias via YAML (Etapa 2) |
| 11/06/2026 | 1.2 | Atualização para Etapa 2: Taxonomia hierárquica (path), separação de Embeddings (Google) e LLM, Langfuse local, SQLAlchemy e pdfplumber |
| 11/06/2026 | 1.3 | Refinamento do critério de elegibilidade para autoatendimento e definição da lista final de 21 paths |
| 11/06/2026 | 1.3.1 | Adição de funcionalidade futura de recomendação dinâmica de novas categorias na spec |
| 17/06/2026 | 1.4 | Reorganização de roadmap: n8n antecipado para Etapa 3. PostgreSQL e LangFuse movidos para Etapa 4. |
| 17/06/2026 | 1.4.2 | Registro de divergências da Etapa 2: Adoção de `gemini-embedding-001` (erro 404 no `text-embedding-004`) e `MarkdownHeaderTextSplitter` com fallback `RecursiveCharacterTextSplitter` (800/100). |
| 16/09/2026 | 1.5.0 | Finalização da Etapa 4: Langfuse v2.36.0 (PostgreSQL-only), tratamento defensivo de JSON/recusas no `classifier.py` e validação end-to-end. |
| 18/09/2026 | 1.6.0 | Adição de ADR-005 (Versionamento no RAG), ADR-006 (`X-API-Key`) e ADR-007 (Deploy AWS Free Tier híbrido). |
| 18/09/2026 | 1.7.0 | Adição do Backlog da Etapa 4.1: endpoint de feedback humano *(historicamente rotulado como Active Learning; esclarecido como Human-in-the-Loop)*, Evals com pacing e Model Switching dinâmico. |
| 07/10/2026 | 1.7.1 | Atualização da Etapa 4.1 (E4-03, E4-06 e E4-07 concluídos) e matriz de Hardening (Seção 7). |
| 07/10/2026 | 1.7.2 | E4-04 concluído: `POST /feedback` com score `user_feedback` no Langfuse (`ticket_logs.id == trace.id`) e score `llm_confidence`. |
| 10/12/2026 | 1.7.3 | E4-05 concluído: `tests/golden_dataset.json` (20 casos), `evals/run_evals.py` com pacing/backoff, verificação de vazamento admin e testes em `tests/test_evals.py`. |
| 10/12/2026 | 1.8.0 | Etapa 4.2 especificada (E4-08 a E4-12) e ADR-008 adicionada. |
| 10/12/2026 | 1.8.1 | Revisão técnica e reconciliação documental contra o código real: semântica canônica de `auto_resolve` e `confidence`, defesa em profundidade, relevância vs. groundedness, avaliação em 5 dimensões, reconciliação de embeddings (`gemini-embedding-001`), metadados reais do Qdrant (`source` vs. `path` no ADR-005), auditoria de `TicketLog`, correção de status da Etapa 2 e nomenclatura Human-in-the-Loop. |
| 11/12/2026 | 1.8.2 | Incorporação de decisões de produto e resiliência: princípio central do produto e separação entre arquitetura interna e experiência simples do usuário (incluindo pendência de texto no E3-03/n8n); política de fallback controlado e rastreável entre motores (`gemini_decisions` → `llm`) separada do fallback de providers (`Groq → Gemini → Ollama`); contrato comum `TriageResult` e validação rigorosa; tabela inequívoca de `rag_context_used` vs. `rag_gap` e busca específica seguida de busca geral; matriz consolidada de falhas; reconciliação das responsabilidades E4-09 a E4-12 (`X-Triage-Engine` em E4-10) e atualização do ADR-008. |
| 16/12/2026 | 1.8.3 | Validação empírica do `gemini-decision-2` na API do Google AI Studio (Free Tier sem billing, via REST `v1beta`/`httpx`, sem nova dependência): inclusão do check `noul` de *prompt injection* na mesma chamada da Etapa 1 e tratamento de `200 OK` sem `answers` (`prompt_feedback.block_reason`). |
| 23/12/2026 | 1.8.4 | Conclusão da Etapa 4.2 (E4-09 a E4-12) na branch `feat/evolucao-arquitetura`: guardrails determinísticos (`app/guardrails.py`), motores intercambiáveis com `gemini-decision-2` como padrão e fallback rastreável (`app/triage.py`), RAG em 2 fases + `rag_gap` + Etapa 2 condicional + spans Langfuse (`app/rag.py`, `app/classifier.py`), Golden Dataset ampliado (26 casos) e Evals em 5 dimensões (`evals/run_evals.py`). Validação: 105 testes unitários passando e Eval v2 (`b14528`) com 100% categoria, 95.7% urgência, 100% `auto_resolve` (`FP=0`) e 733.4ms de latência média. |

---

## 11. Registros de Decisões de Arquitetura (ADRs)

### ADR-005: Ciclo de Vida, Versionamento e Auditoria Temporal de Embeddings no RAG

#### Status
Proposto & Aceito *(reconciliado com a implementação real em 10/12/2026)*

#### Contexto
- **Problema:** A ingestão de runbooks (`POST /ingest` ou `scripts/ingest.py`) precisa atualizar documentos que sofrem alterações sem gerar fragmentos órfãos ou duplicatas no Qdrant, suportando auditoria temporal de versões ativas.
- **Restrições:** Manter filtros determinísticos e performáticos no Qdrant com foco pedagógico em MLOps.

#### Opções Consideradas

| Opção | Prós | Contras | Complexidade | Quando Válida |
|---|---|---|---|---|
| **Opção A: Hard Delete por `source`** | • Banco enxuto | • Sem histórico de versões anteriores | Baixa | Bases descartáveis |
| **Opção B: Soft Invalidation (`is_active` + `version` + `created_at`)** | • Histórico completo, rollback e pré-filtro HNSW | • Vetores inativos permanecem indexados | Média | **Padrão Escolhido:** Rastreabilidade e auditoria |
| **Opção C: Coleções Blue/Green com Alias** | • Deploy atômico | • Reindexação integral e espaço em dobro | Alta | Milhões de documentos em deploy batch |

#### Decisão Original (18/09/2026)
**Escolhida:** **Opção B (Soft Invalidation via Metadados)**. Previu-se gravar `source`, `version`, `is_active`, `created_at`, `path` e `doc_type` por ponto no Qdrant.

#### Nota de Reconciliação com a Implementação Real (10/12/2026)
Ao auditar `app/rag.py` e `app/main.py` (E4-03):
1. **Payload real gravado (`app/rag.py:192-201`):** `source` (`os.path.basename`), `text`, `chunk_index`, `is_active`, `version`, `created_at` e metadados opcionais `secao`/`subsecao`. Os campos `path` e `doc_type` **não são gravados** (um mesmo runbook atende múltiplas categorias em `config/categorias.yml`).
2. **Filtro atual (`search_knowledge_base`, `app/rag.py:232-234`):** filtra `is_active == True`. O vínculo categoria → runbook ocorre via `documento_referencia` (`config/categorias.yml`) → `source` no Qdrant, detalhado no **ADR-008** (com busca específica seguida de busca geral).
3. **Pendência em E4-11:** expor `point_id` e `chunk_index` no retorno de `search_knowledge_base` para rastreabilidade completa no Langfuse.

#### Revisit Trigger
- Se vetores inativos ultrapassarem 100.000 pontos, criar rotina de expurgo de versões antigas.

---

### ADR-006: Autenticação de Borda e Segurança das APIs (`X-API-Key`)

#### Status
Proposto & Aceito *(implementado em E4-07)*

#### Decisão
**Escolhida:** Header `X-API-Key` validado via `secrets.compare_digest` contra `API_AUTH_KEY` (`app/auth.py`) em `/classify`, `/ingest` e `/feedback`. `GET /health` permanece público.

*(Pendência de validação no ambiente Docker: `n8n/flows/workflow_classificacao.json` referencia `$env.API_AUTH_KEY`, mas `docker-compose.yml` atualmente declara `API_AUTH_KEY` apenas no serviço `agent`, não no serviço `n8n`.)*

---

### ADR-007: Estratégia de Deploy Cloud AWS com Custo Mínimo / Free Tier (Etapa 5)

#### Status
Proposto & Aceito *(planejado para Etapa 5)*

#### Decisão
**Escolhida:** Estratégia híbrida Free Tier — AWS EC2 `t2/t3.micro` (com 2–4GB de swap) executando `fastapi`, `n8n` e `db`, combinada com **Qdrant Cloud Free Tier**, **Langfuse Cloud Free Tier** e **AWS S3 Free Tier** para backups, mantendo o `docker-compose.yml` local intacto.

---

### ADR-008: Processamento em 2 Etapas, Motores Intercambiáveis com Fallback Rastreável e RAG Fundamentado

#### Status
Proposto & Aceito *(revisado na v1.8.2 em 11/12/2026 — implementação planejada na Etapa 4.2: E4-09 a E4-12)*

#### Contexto
- **Problema:** Na implementação v1 (`app/classifier.py`), cada chamada `POST /classify` consulta o RAG antes de classificar e consome ~2.500 tokens de entrada + ~500–730 tokens de saída, gerando rate limits (`429`) frequentes em cotas TPM restritas e desperdiçando embeddings e geração longa nos chamados encaminhados a humanos (`auto_resolve=false`). Além disso, é necessário garantir continuidade operacional caso um motor especializado (`gemini_decisions`) fique indisponível, sem contaminar a governança das métricas por motor nem expor complexidade técnica ao usuário final.
- **Restrições:** Preservar escopo enxuto de MVP (2 motores de triagem, sem LLM extra de guardrail, sem LLM-as-a-Judge, sem novas colunas no PostgreSQL sem necessidade demonstrada, compatível com AWS `t2/t3.micro` do ADR-007).

#### Opções Consideradas

| Opção | Prós | Contras | Complexidade | Quando Válida |
|---|---|---|---|---|
| **Opção A: Chamada monolítica única com prompt menor** | • Menor mudança de código | • Mantém RAG e geração longa em chamados encaminhados a humanos | Baixa | Apenas com cotas folgadas e sem necessidade de separação de responsabilidades |
| **Opção B: 2 Etapas sem fallback entre motores (erro 503 imediato em falha do `gemini_decisions`)** | • Governança simples | • Menor resiliência operacional quando o motor `gemini_decisions` sofrer indisponibilidade ou limite de cota | Média | Ambientes puramente experimentais sem requisito de continuidade |
| **Opção C: 2 Etapas com Strategy Pattern (`llm` + `gemini_decisions`), fallback controlado e rastreável, cadeia configurável de providers e RAG em duas fases** | • Separa triagem de geração fundamentada<br>• Resiliência operacional com rastreabilidade completa (motor solicitado vs. efetivo)<br>• Preserva governança das Evals por motor efetivo<br>• Busca RAG específica seguida de busca geral evita ocultar documentos válidos<br>• Compatível com AWS `t2/t3.micro` e zero nova dependência (`httpx` REST `v1beta`) | • Exige validação técnica da cadeia `Groq → Gemini → Ollama`<br>• Requer disciplina de registro nos spans do Langfuse | Média | **Padrão Escolhido:** MVP coerente com triagem inteligente, autoatendimento fundamentado e encaminhamento humano seguro |

#### Decisão
**Escolhida:** **Opção C**, consolidada em 7 pilares (sem alegar arquitetura multiagente autônoma):
1. **Processamento em 2 etapas e Strategy Pattern (`app/triage.py` — E4-10):**
   - Mantém dois motores intercambiáveis (`llm` enxuto e `gemini_decisions`) sob o contrato comum `TriageResult` (`category`, `urgency`, `confidence`, `triage_engine`), restrito exclusivamente à taxonomia de `config/categorias.yml`.
   - O motor `gemini_decisions` utiliza `gemini-decision-2` via REST `v1beta` (`httpx` já existente no projeto, sem dependência extra de SDK), validado no Free Tier sem billing em 16/12/2026 (~894 tokens de entrada, 0 tokens de saída, ~824ms), podendo avaliar `category`, `urgency` e *prompt injection* (`noul`) em uma única requisição.
2. **Fallback controlado e rastreável entre motores (E4-10):**
   - Evolui a decisão anterior de v1.8.1: em caso de falha de `gemini_decisions` (após 1 retry controlado em falha transitória, ou imediatamente em erro de configuração), o sistema pode executar fallback para `llm` se habilitado e disponível. Se ambos falharem, aciona encaminhamento humano.
   - `triage_engine` na resposta identifica o **motor efetivamente utilizado**; motor originalmente solicitado, ocorrência e motivo do fallback são registrados no Langfuse. Nas Evals (`E4-12`), cada caso é contabilizado exclusivamente pelo **motor efetivamente utilizado**, preservando a governança das métricas por motor.
3. **Cadeia configurável de providers (separada do fallback de motor):**
   - Prioridade padrão desejada `Groq → Gemini → Ollama` (configurável e pendente de validação técnica), respeitando os overrides explícitos por requisição (`E4-06`: `X-LLM-Provider`, `X-LLM-Model`) sem fallback silencioso que contrarie um override explícito.
4. **Defesa em profundidade sem LLM extra de guardrail (`app/guardrails.py` — E4-09):**
   - Mantém separação `SystemMessage`/`HumanMessage`, trata chamados como entrada não confiável e aplica camadas determinísticas complementares de entrada e saída (`guardrail_triggered`), ciente de que regras determinísticas não são proteção infalível contra *prompt injection*.
5. **RAG condicional em duas fases e distinção `rag_context_used` vs. `rag_gap` (`app/rag.py`, `app/classifier.py` — E4-11):**
   - RAG e geração só rodam quando o chamado é candidato a `auto_resolve=true`.
   - Ordem de busca: primeiro `source == documento_referencia` (quando preenchido), seguido de **busca geral em documentos ativos** (`is_active=True`) se a busca específica não encontrar conteúdo relevante.
   - Mantém similaridade de cosseno com threshold experimental `0.50` e rastreabilidade de `point_id`/`chunk_index`/versões no Langfuse.
   - Sem documentação suficiente: `rag_gap=true`, `rag_context_used=false`, `auto_resolve=false` e encaminhamento humano (nunca improvisar orientação; sem LLM-as-a-Judge nesta versão).
6. **Separação entre arquitetura interna e experiência do usuário:**
   - Metadados técnicos servem à integração (n8n) e observabilidade (Langfuse); o usuário final recebe apenas orientações simples ou avisos cordiais de encaminhamento (sem expor modelos, thresholds, categorias internas ou dizer `"Resolvido por IA"`).
7. **Avaliação separada por motor (E4-12):**
   - `confidence` permanece como estimativa própria de cada motor (threshold `0.7` experimental) e as Evals medem as 5 dimensões separadamente por motor efetivamente utilizado.

#### Trade-offs Aceitos
- Chamados encaminhados a humanos (`auto_resolve=false`) não acionam RAG nem geração longa por LLM.
- Groundedness permanece avaliado de forma manual/amostral no MVP, evitando custo e latência de um segundo LLM avaliador.
- Rastreabilidade de fallback fica concentrada no Langfuse (sem adicionar colunas em `ticket_logs` no MVP).

#### Revisit Trigger
- Necessidade operacional de consultas SQL diretas sobre eventos de fallback/chunks no PostgreSQL, demanda por guias técnicos gerados por LLM em casos escalados, ou volume que justifique avaliação automatizada de groundedness.
