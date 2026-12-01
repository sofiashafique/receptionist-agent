# AI Receptionist Agent

An embeddable AI receptionist for small businesses. It answers customer questions from the
business's own documents with citations, and books, reschedules and cancels appointments, all
through LLM tool calling. Add it to any website with one script tag.

**[Live demo →](https://sofiashafique.github.io/receptionist-agent/)**

![CI](https://github.com/sofiashafique/receptionist-agent/actions/workflows/ci.yml/badge.svg)

![Chat widget booking an appointment](docs/screenshots/widget.png)

> Demo business: **Bright Smile Dental**, a fictional clinic.

## Highlights

- **Tool-calling agent built from first principles.** A custom agent loop and tool registry,
  with no framework, so every step is visible and testable.
- **Grounded answers with citations.** Semantic RAG over Markdown and PDF documents; every
  answer cites its source.
- **Evaluated, not guessed.** Retrieval strategies were compared on 52 labelled questions.
  Semantic search reached **100% hit@3** against 81% for keyword search.
- **Guardrails in code.** Dates, booking IDs and contact details are verified by code, not
  left to the model.
- **Production-ready.** 178 automated tests (98% coverage), 16 LLM evaluation scenarios, CI
  with a Docker build check, rate limiting, and secrets kept out of the code.
- **Model-agnostic.** Works with any OpenAI-compatible provider (OpenAI, Azure OpenAI, Groq,
  local models) by changing three settings.

## What it can do

| Capability | Tools |
|---|---|
| Answer questions about services, prices, insurance and policies | `search_docs` |
| Check availability and book appointments | `check_availability`, `book_appointment` |
| Find, reschedule and cancel bookings, verified by the patient's contact | `find_my_bookings`, `cancel_appointment` |
| Capture leads for follow-up | `create_lead` |
| Hand off to a human when needed | `handoff_to_human` |

## Architecture

```mermaid
flowchart LR
    U[Website widget<br/>or console] --> API[FastAPI /chat]
    API --> A[Agent loop]
    A <--> LLM[LLM<br/>OpenAI-compatible]
    A --> R[Tool registry]
    R --> D[search_docs] --> VS[(Semantic retriever)]
    DOCS[Markdown + PDF docs] --> VS
    R --> C[Calendar tools] --> CAL[(Calendar)]
    R --> L[create_lead] --> CRM[(CRM)]
    R --> H[handoff_to_human] --> N[Notifier]
```

| Page | Purpose |
|---|---|
| `/` | Demo clinic website with the chat widget |
| `/console` | Agent console showing every tool call, token count and latency |
| `/widget.js` | The embeddable widget |
| `/docs` | API documentation |

## Embed it on any website

```html
<script src="https://YOUR-SERVICE/widget.js" defer
        data-name="Your Business" data-color="#0f766e"></script>
```

## Tech stack

Python · FastAPI · OpenAI-compatible LLM APIs (tool calling) · fastembed (semantic search) ·
pypdf · pytest · GitHub Actions · Docker · Azure Container Apps

## Run locally

```bash
python -m venv .venv && source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -r requirements-dev.txt
cp .env.example .env                                 # add your API key
uvicorn app.main:app --reload
```

Open http://127.0.0.1:8000 for the demo website, or `/console` for the agent console.

## Tests and evaluation

```bash
pytest --cov                                              # unit and integration tests
python scripts/eval_retrieval.py --embedder fastembed     # retrieval quality
python scripts/run_evals.py                               # agent behaviour against the real model
```

Deployment guides: [Azure Container Apps](docs/DEPLOY_AZURE.md) · [Google Cloud Run](docs/DEPLOY.md).
