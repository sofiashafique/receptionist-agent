# AI Receptionist Agent

An AI receptionist for small businesses, shipped as an **embeddable chat widget**. The demo is
a fictional dental clinic: the assistant answers from the clinic's own documents (Markdown and
PDF) with citations, books, reschedules and cancels appointments, captures leads, and hands off
to a human, all through LLM tool calling.

| Page | What it shows |
|---|---|
| `/` | Demo clinic website with the chat widget embedded, as a client would use it |
| `/console` | Agent console: every tool call, token count and latency per message |
| `/widget.js` | The widget. Add it to any site with one `<script>` tag |
| `/docs` | API documentation (OpenAPI) |

![CI](https://github.com/sofiashafique/receptionist-agent/actions/workflows/ci.yml/badge.svg)

![Chat widget booking an appointment](docs/screenshots/widget.png)

## What it does

| Capability | How |
|---|---|
| Answers questions with sources | RAG with semantic search (fastembed) over 20 Markdown docs and a PDF price list; keyword and hybrid modes available, chosen by evaluation → `search_docs`, cites `[insurance.md]` |
| Books appointments | `check_availability` → confirm with user → `book_appointment` |
| Cancels and reschedules | `find_my_bookings` → `cancel_appointment`, verified by the contact used to book; reschedule books the new slot before cancelling the old |
| Captures leads | `create_lead`, de-duplicated by contact |
| Escalates to a human | `handoff_to_human` sends a notification to staff |
| Stays safe | No diagnoses, emergency guidance, prompt-injection rules, tool errors never crash a request |
| Observable | Every request returns a trace: steps, tool calls, tokens, latency |
| Guardrails | Booking IDs enforced in code (never trusts the model to copy them), glitched output cleaned, dates computed in code |
| Embeddable | Shadow-DOM widget with CORS allow-list; one script tag on any website |
| Production-ready | Rate limiting, bounded memory, Docker, Cloud Run, secrets in Secret Manager |

## Architecture

```mermaid
flowchart LR
    U[Website widget<br/>or console] --> API[FastAPI /chat]
    API --> A[Agent loop]
    A <--> LLM[LLM client<br/>OpenAI / swappable]
    A --> R[Tool registry<br/>validation + error handling]
    R --> D[search_docs] --> VS[(Retriever<br/>semantic / BM25 / hybrid)]
    DOCS[Markdown + PDF docs] --> VS
    R --> C[check_availability<br/>book / find / cancel] --> CAL[(Calendar)]
    R --> L[create_lead] --> CRM[(CRM)]
    R --> H[handoff_to_human] --> N[Notifier]
```

- **Agent loop** (`app/agent.py`): calls the LLM, runs requested tools, feeds results back, and
  repeats until the model answers or `MAX_AGENT_STEPS` is reached.
- **Tool registry** (`app/tools/base.py`): validates arguments against each tool's schema and turns
  every failure into a structured error, so the model can recover (e.g. "closed on Sundays").
- **Backends behind interfaces**: calendar, CRM and notifier are protocols. In-memory versions run
  locally and in tests; Google Calendar, HubSpot and email/n8n plug in without changing the agent.
- **LLM behind an interface** (`app/llm.py`): swap OpenAI for Claude, Azure OpenAI or a local model.

## Retrieval quality

`scripts/eval_retrieval.py` scores retrieval on 52 labelled questions with no LLM calls (free and
instant). **hit@3** = the right document is in the top 3 results the agent sees; **MRR** = how
high the first right document ranks (1.0 = always first). Questions are grouped as *direct*
(the documents' own words), *paraphrase* (everyday wording, e.g. "tooth pulled" for
"extraction") and *exact* (insurer, staff and street names, bus routes, phone numbers).

| Retrieval (embedder: fastembed bge-small) | Direct | Paraphrase | Exact | All hit@3 | MRR |
|---|---|---|---|---|---|
| Keyword only (BM25) | 96% | 50% | 100% | 81%* | 0.81* |
| Hybrid (BM25 + semantic, RRF, keyword weight 1.0) | 100% | 86% | 100% | 96% | 0.95 |
| Hybrid, tuned keyword weight 0.25 | 100% | 93% | 100% | 98% | 0.95 |
| **Semantic only (shipped)** | **100%** | **100%** | **100%** | **100%** | **0.96** |

\*measured on the first 42 questions, before the exact-term set was added.

**How the choice was made**
1. Keyword search missed half of paraphrased questions, so semantic search was added.
2. Hybrid scored *below* semantic: BM25 pulled wrong documents up on paraphrases. The fusion
   weight was made a parameter and tuned with a sweep (`--sweep`).
3. The test set had no questions where exact matching should matter, so 10 were added to make
   the comparison fair. Semantic still won, so it ships as the default; hybrid stays a config
   option (`RETRIEVAL_MODE=hybrid`, `HYBRID_KEYWORD_WEIGHT`) to re-test as the content grows.
4. One question failed in every mode ("I'm scared of the dentist"). That was a content gap,
   fixed by adding an FAQ, not by changing the model.

The set is small (one question ≈ 2%), so differences of one or two questions are within noise.
A CI test fails the build if retrieval quality drops.

```bash
python scripts/eval_retrieval.py --embedder fastembed --show-misses
python scripts/eval_retrieval.py --embedder fastembed --sweep
```

## Testing strategy

```
tests/
  test_chunking.py       unit: markdown chunking, windowing, edge cases
  test_retrieval.py      unit: BM25, hybrid fusion, PDF row repair + retrieval quality gate
  test_guardrails.py     reply cleanup and enforced booking IDs (inputs are real glitches)
  test_calendar.py       unit: hours, closed days, past times, double booking, bad input
  test_tools.py          unit: registry validation, error handling, CRM de-duplication
  test_agent.py          agent loop with a scripted fake LLM (tool chaining, recovery, limits)
  test_api.py            HTTP: sessions, isolation, input validation
  test_wiring.py         configuration and end-to-end assembly
  test_eval_checker.py   the eval checker itself + golden set validation
evals/golden.yaml        behaviour checks against the real model
```

**Manual testing feeds the automated suites.** Bugs found by hand become regression tests and
eval cases, e.g. the model once called Tuesday "Thursday" and offered a non-existent Saturday
slot, so dates now come from code (a 14-day calendar in the prompt, weekdays in tool results)
and both a unit test and an eval case guard it.

**Two layers, on purpose:**

1. **Deterministic tests (pytest, run in CI on every push).** No network, no real LLM, frozen
   clock. A `FakeLLM` returns scripted tool calls, so the tests check *our* orchestration logic:
   is the tool result fed back correctly, does a failed booking let the agent recover, does the
   loop stop at the step limit, are tokens counted. Retrieval uses a deterministic hashing
   embedder so results are reproducible.
2. **Evals (real model, run manually).** `scripts/run_evals.py` runs multi-turn scenarios against
   the real LLM and checks behaviour: did it call the right tools, cite the source, refuse to
   invent a price, refuse to book on a closed day, resist prompt injection. It reports pass rate,
   tokens and latency so changes to prompts or models can be compared.

```bash
pytest --cov                       # 170+ tests, coverage gate 85%
python scripts/run_evals.py --save # needs OPENAI_API_KEY
```

## Run locally

```bash
python -m venv .venv && source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -r requirements-dev.txt
cp .env.example .env                                 # Windows: copy .env.example .env
uvicorn app.main:app --reload
```

Works with any OpenAI-compatible provider. The default `.env.example` uses **Groq's free tier**
(`OPENAI_BASE_URL=https://api.groq.com/openai/v1`); switch to OpenAI, Azure OpenAI or a local
Ollama model by changing three lines in `.env`.

```bash
curl -X POST localhost:8000/chat -H "Content-Type: application/json" \
  -d '{"message": "Are you open on Saturday?"}'
```

Open http://127.0.0.1:8000/ for the demo website with the widget, or /console for the agent console.

The response includes `reply`, `session_id` (send it back to continue the conversation) and `trace`.

## Roadmap

- [x] RAG over business docs with citations
- [x] Tool calling: availability, booking, leads, human handoff
- [x] Agent loop with step limit, error recovery and tracing
- [x] Unit/integration tests, eval set, CI
- [x] Rate limiting, bounded session store, per-request system prompt (production hardening)
- [x] Docker image + Google Cloud Run deployment (see [docs/DEPLOY.md](docs/DEPLOY.md))
- [ ] Google Calendar backend (OAuth 2.0)
- [ ] HubSpot CRM backend
- [ ] n8n webhook for lead notifications (email + Slack)
- [ ] Persistent memory in Supabase
- [ ] MCP server exposing the tools
- [x] Realistic knowledge base (20 docs + PDF), PDF ingestion, hybrid retrieval, retrieval evals
- [x] Landing page, embeddable widget, agent console

## Tech

Python, FastAPI, OpenAI-compatible LLM APIs (tool calling), BM25 + fastembed hybrid search, pypdf, pytest, GitHub Actions, Docker, Google Cloud Run, Secret Manager.
