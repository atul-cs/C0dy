---
title: COdy
emoji: 📚
colorFrom: blue
colorTo: indigo
sdk: docker
app_port: 7860
---
# COdy — Grounded Study Notes Q&A Assistant

A Retrieval-Augmented Generation (RAG) app that answers questions strictly from ingested PDF notes, cites exact source filenames and page numbers, and refuses out-of-scope questions instead of hallucinating.

## Architecture & Stack

- **Frontend:** Streamlit (`ui.py`) — model/reasoning selector, session chat history, deduplicated source citations
- **Backend API:** FastAPI (`main.py`, `src/schemas.py`) — async lifespan resource cleanup, schema validation, `POST /ask`
- **Vector Database:** Qdrant (`KnowledgeBase800` collection, `3072`-dim Cosine similarity, `top_k=8`, `score_threshold=0.57`)
- **Models:** `gemini-embedding-2` for embeddings; Gemini & OpenRouter models via unified OpenAI-compatible async client
- **Ingestion & Evaluation:** PyMuPDF (`src/storefat.py`), synthetic golden dataset (`src/create_questions.py`), LLM-as-a-Judge (`src/eval.py`)

## Key Engineering Challenges Tackled

- **Idempotent PDF Ingestion (`src/storefat.py`):** Cleaned extracted PDF text (dehyphenation, glyph cleanup, whitespace normalization), chunked with a sliding window, handled embedding `RateLimitError` cooldowns, and generated deterministic `uuid5` point IDs so re-ingesting files never creates duplicate vectors.
- **Zero-Leak Grounding & Structured Outputs (`src/models.py`, `src/schemas.py`):** Enforced structured Pydantic responses (`GeminiFormat`: `answer`, `is_answered`, `citations`), gated low-relevance hits with a `0.57` similarity threshold, and routed unanswerable prompts to a safe refusal message.
- **Resilient Serving (`main.py`, `src/schemas.py`):** Built retry loops for `RateLimitError` and transient `503 InternalServerError` responses, plus shared async client teardown via FastAPI's `lifespan` hook.
- **Synthetic Eval & 2×3 Ablation (`src/create_questions.py`, `src/eval.py`):** Generated stratified `factoid`, `multi-hop`, and adversarial `unanswerable` test cases directly from stored chunks, then evaluated chunking and `top_k` trade-offs on faithfulness, correctness, cost, and trap leak rate.

## Evaluation Results (2×3 Ablation)

Evaluated across **38 stratified questions** using `gemini-3.5-flash-lite` (`score_threshold=0.57`) and an LLM judge (`1–5` scale):

| Chunk Size / Overlap | `top_k` | Faithfulness (1–5) | Correctness (1–5) | Trap Leak Rate | Eval Cost |
| :--- | :---: | :---: | :---: | :---: | :---: |
| `500` | `5` | **5.00** | 4.79 | 0.0% | `$0.017` |
| `500` | `8` | **5.00** | 4.75 | 0.0% | `$0.021` |
| `800` (`150` overlap) | `5` | **5.00** | 4.75 | 0.0% | `$0.019` |
| **`800` (`150` overlap)** | **`8`** | **5.00** | **4.86** | **0.0%** | **`$0.025`** |
| `1000` (`150` overlap) | `5` | 4.89 | 4.71 | 0.0% | `$0.021` |
| `1000` (`150` overlap) | `8` | 4.86 | **4.93** | 0.0% | `$0.027` |

**Takeaway:** `KnowledgeBase800` + `top_k=8` was chosen for production—raising `chunk_size` to `1000` nudged correctness up at `k=8` (`4.93`) but introduced context dilution that lowered faithfulness (`4.86`), whereas `800 / k=8` kept **5.00/5 faithfulness** and **0.0% unanswerable leaks**.

## Project Structure

```text
├── main.py              # FastAPI server (POST /ask)
├── ui.py                # Streamlit chat UI
├── src/
│   ├── models.py        # Pydantic schemas & custom exceptions
│   ├── schemas.py       # Querying, retries, and RAG orchestration
│   ├── prompts.py       # Prompt loader (src/prompts/*.md)
│   ├── storefat.py      # PDF chunking & Qdrant ingestion
│   ├── create_questions.py
│   ├── eval.py          # Automated evaluation & LLM-as-a-Judge
│   └── scores/          # Saved ablation scorecard JSONs
├── Dockerfile
└── docker-compose.yml   # Orchestrates qdrant, api, and ui
```

## Quick Start (Docker Compose)

1. **Create `.env`** from `.env.example` in the root folder:
   ```env
   GEMINI_API_KEY=your_gemini_api_key
   OPENROUTER_API_KEY=your_openrouter_api_key   # optional
   ```

2. **Qdrant external volume (`qdrant_data`):**
   `docker-compose.yml` uses `qdrant_data` as an `external: true` volume so it can reuse your existing Qdrant storage. If you don't already have a `qdrant_data` volume, create one first:
   ```bash
   docker volume create qdrant_data
   ```

3. **Start Qdrant, FastAPI, and Streamlit:**
   ```bash
   docker compose up --build
   ```
   - UI: `http://localhost:8501`
   - API Docs: `http://localhost:8000/docs`
   - Qdrant Dashboard: `http://localhost:6333/dashboard`

4. **Ingest PDFs (if starting from an empty volume):**
   Put PDFs in `src/pdfs/` and run:
   ```bash
   uv run python -m src.storefat
   ```

## Local Development (`uv`)

```bash
docker compose up qdrant -d
uv sync
uv run uvicorn main:app --reload
uv run streamlit run ui.py
```
