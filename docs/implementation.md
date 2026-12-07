# Movie Buddy — Implementation Plan

This implementation plan translates [problemStatement.md](file:///c:/Users/harsh/OneDrive/Desktop/movie%20buddy/docs/problemStatement.md) and [architecture.md](file:///c:/Users/harsh/OneDrive/Desktop/movie%20buddy/docs/architecture.md) into **10 sequential phases (Phases 0–9)**. Every phase strictly uses **free models, free tools, and free-tier limits**.

---

## Free-Tier Stack & Hard Limits

| Component | Choice | Hard Limit / Constraint |
| :--- | :--- | :--- |
| **Language** | Python 3.11 | Required runtime |
| **Embeddings** | FastEmbed (`BAAI/bge-small-en-v1.5`, ONNX, MIT license) | **No PyTorch**, **no `sentence-transformers`** |
| **Vector DB** | ChromaDB (local, persistent) | Zero-cost, disk-backed |
| **LLM** | Groq Free Tier | Secrets in `.env` (never committed); respect free-tier RPM/TPM limits |
| **Hosting** | Render Free Web Service | **512 MB RAM** limit; **< 5 seconds** warm response time |
| **Data** | `data/movie_buddy_starter_3000.xlsx` only | No scraping, no external APIs, no user accounts/watch history |

---

## Phase 0: Setup

- **Goal:** Establish a clean Python 3.11 project structure, dependency list, and secret management using only free tools.
- **Tasks:**
  1. Initialize a Python 3.11 virtual environment.
  2. Create project structure (`src/ingest/`, `src/app/`, `tests/`, `data/`, `docs/`).
  3. Create `requirements.txt` with lightweight, free dependencies (`fastembed`, `chromadb`, `groq`, `openpyxl`, `python-dotenv`, web framework such as `fastapi` + `uvicorn` or `gradio`/`streamlit` lightweight stack). Verify **no PyTorch** or `sentence-transformers` is included.
  4. Create `.env.example` with `GROQ_API_KEY=` and add `.env`, `.venv/`, and local ChromaDB build artifacts (if excluded) to `.gitignore`.
  5. Verify Groq free-tier API connectivity with a minimal test call.
- **Exit Criteria:**
  - Python 3.11 environment installs cleanly from `requirements.txt` with zero paid packages and zero PyTorch dependencies.
  - `.env` is ignored by Git and a basic Groq free-tier call succeeds.

---

## Phase 1: Load and Clean the Data

- **Goal:** Load `data/movie_buddy_starter_3000.xlsx` into clean, validated, joined records ready for indexing and display.
- **Tasks:**
  1. Read the `Titles` sheet (3,000 rows) and `Where to watch` sheet (8,886 rows) from `data/movie_buddy_starter_3000.xlsx`.
  2. Normalize `certification_in`: replace empty/null values with `"Unknown"` (never treat empty as safe or unsafe).
  3. Filter `Where to watch` to `region == "IN"` and normalize platform filtering using `platform_group` (e.g., `Netflix`, `Amazon Prime Video`, `JioHotstar`, `Prime Video add on`).
  4. Join `Where to watch` records onto `Titles` by `title_id`, preserving each watch option's `platform`, `platform_group`, `access_type` (`Subscription`, `Free`, `Free with ads`, `Rent`, `Buy`), and `as_of` date.
  5. Preserve `has_plot`, `data_as_of`, `tmdb_url`, `watch_page_url`, and all filterable fields (`type`, `language`, `industry`, `release_year`, `era`, `runtime_min`, `length_bucket`, `seasons`, `episodes`, `binge_hours`, `intensity`, `watch_with`, `content_notes`, `free_to_watch`, `rating`, `popularity`).
- **Exit Criteria:**
  - All 3,000 titles load without errors and join cleanly with their India `Where to watch` records.
  - Zero empty `certification_in` values remain (all converted to `"Unknown"`), and every watch entry retains `platform_group`, `access_type`, and `as_of`.

---

## Phase 2: Chunking

- **Goal:** Structure each cleaned title into **1 atomic RAG document** (`1 Title = 1 Document`) with ChromaDB-compatible filterable metadata and a fast display payload.
- **Chosen Strategy & Why:**
  - **1 Title = 1 Atomic Document (`search_text` + Metadata):** Inspection of `data/processed/titles_cleaned.json` confirmed 3,000 titles with `0` empty `search_text` values, `0` missing plots (`has_plot = False`), an average of `65.3` words, and a maximum of `184` words (`0` titles over 400 words). Every title fits comfortably inside `BAAI/bge-small-en-v1.5`'s 512-token limit without truncation or splitting, avoiding duplicate `title_id` hits and keeping ChromaDB at exactly 3,000 vectors for Render's 512 MB RAM limit.
- **Tasks:**
  1. Adopt **1 title = 1 atomic document** so metadata filters and top-5 ranking stay atomic without deduplication.
  2. Use the dataset's pre-built `search_text` column as the embedding `document` text (falling back to `title + genres + hook` only if empty).
  3. Build a flat, ChromaDB-compatible `metadata` dictionary per `title_id` using only `str`, `int`, `float`, and `bool` values (omitting `None` values and normalizing multi-value fields like `platform_groups`, `genres`, `mood`, `themes`, `watch_with`, and `content_notes` as searchable strings).
  4. Attach full display/citation fields (`title`, `original_title`, `hook`, `overview`, `tmdb_url`, `poster_url`, `watch_page_url`, `watch_options`, `data_as_of`) in `payload` and save all chunks to `data/processed/chunks.json` (plus a `title_id` lookup map `data/processed/title_payloads.json`).
- **Exit Criteria:**
  - `data/processed/chunks.json` contains exactly 3,000 atomic chunks keyed by unique `title_id` (`m_...` or `tv_...`).
  - Every chunk has non-empty `document` text within the 512-token limit, valid ChromaDB scalar metadata (`str`/`int`/`float`/`bool`, no `None` or `list`), and a complete display `payload`.

---

## Phase 3: Embeddings and Vector Database

- **Goal:** Generate local CPU ONNX embeddings with **FastEmbed (`BAAI/bge-small-en-v1.5`)** and persist all 3,000 chunks with metadata in a local **ChromaDB** database at `data/chroma/` that fits within Render's 512 MB RAM limit.
- **Chosen Stack & Why:**
  - **Embedding Model:** `FastEmbed` with `BAAI/bge-small-en-v1.5` (384-dim ONNX, MIT license) — runs locally on CPU with no API key, no PyTorch, and no `sentence-transformers`.
  - **Vector Database:** Local persistent `ChromaDB` stored at `data/chroma/` (`hnsw:space = cosine`) — zero-cost, disk-backed, and supports native `where` metadata filtering alongside vector similarity.
- **Tasks:**
  1. Initialize `fastembed.TextEmbedding(model_name="BAAI/bge-small-en-v1.5")` (ONNX CPU runtime).
  2. Batch-embed all 3,000 `document` strings from `data/processed/chunks.json`.
  3. Create a persistent local ChromaDB client at `data/chroma/` (`movie_buddy_titles` collection with cosine similarity) and upsert all 3,000 `ids`, `embeddings`, `documents`, and `metadatas` in batches.
  4. Build an offline ingestion CLI script (`python -m src.ingest.build_index`) so the index can be regenerated reproducibly without running during live requests.
  5. Verify collection count (`3,000`), reload persistence from `data/chroma/`, and run a sample similarity search (e.g., `"family thriller"`).
- **Exit Criteria:**
  - Persistent ChromaDB directory exists at `data/chroma/` with `collection.count() == 3000`.
  - Reloading the persisted collection and running a sample similarity query (e.g., `"family thriller"`) returns grounded dataset matches in < 1 second with no PyTorch installed.

---

## Phase 4: Retrieval

- **Goal:** Implement a **no-LLM, deterministic 3-stage hybrid retrieval pipeline** on the Phase 3 ChromaDB collection (`data/chroma/`) using metadata filters for facts, free availability, and runtime, plus deterministic `"more like <title>"` lookup and explicit no-match filter-relaxation advice.
- **Chosen Strategy & Why:**
  - **Stage 1 — Rule-Based Query & Filter Parser (No LLM):** Deterministically extract scalar filters (`type`, `language`/`industry`, `era`/`release_year`, `free_to_watch`, `runtime_min`/`seasons`, `intensity`, `certification_in`) and multi-value post-filters (`platform_groups`, `watch_with`, `content_notes` exclusions) while preserving the semantic vibe text.
  - **Stage 2 — Two-Step Hybrid Search (`data/chroma/` + `title_payloads.json`):** Pre-filter scalar metadata natively in ChromaDB `where` (`$eq`, `$in`, `$lte`, `$gte`, `$nin`, `$and`) alongside `FastEmbed (BAAI/bge-small-en-v1.5)` vector similarity, then post-filter comma-separated multi-value fields in Python and re-rank by composite similarity + rating/popularity score (default `top_k=5`, configurable up to `10`). Also supports `"more like <title>"` via stored seed embeddings (excluding the seed `title_id` itself).
  - **Stage 3 — No-Match Filter-Relaxation Advisor:** When 0 titles match all constraints, never pad or hallucinate—explicitly report no matches and probe single-filter relaxations to show which constraint(s) to relax and how many titles each relaxation unlocks.
- **Tasks:**
  1. Implement deterministic filter extraction for facts (`type`, `language`, `industry`, `era`, `release_year`, `intensity`, `certification_in`), `free_to_watch`, runtime (`runtime_min`, `seasons`), multi-value fields (`platform_groups`, `watch_with`, `content_notes` exclusions), and `"more like <title>"`.
  2. Implement ChromaDB `where` builder + `FastEmbed` query embedding + wider candidate fetch (`n_results=100` pre-postfilter) and composite re-ranking (`similarity` + `rating`/`popularity` tie-breaker).
  3. Implement `"more like <title>"` lookup against `title` and `original_title`, using the seed title's stored embedding in ChromaDB and returning an explicit `"not_in_dataset"` status when the seed title is absent.
  4. Implement the deterministic **no-match handler**: when 0 titles survive, probe relaxing individual filters and return exact unlock counts and suggestions.
  5. Test with varied queries (including facts, free, runtime, `"more like"`, and 0-match cases) and inspect top scores.
- **Exit Criteria:**
  - Queries with combined facts, `free_to_watch`, and `runtime_min` filters return exact grounded matches from `data/chroma/` with no LLM calls.
  - `"More like <title>"` excludes the seed title (or reports not-in-dataset) and 0-match queries return explicit filter-relaxation advice.

---

## Phase 5: Generation with Groq

- **Goal:** Generate concise, spoiler-free, dataset-grounded explanations for the retrieved picks using Groq's free-tier **`openai/gpt-oss-20b`** model (`temperature=0.2`, `max_tokens=500`), adding zero local RAM overhead on Render's 512 MB limit.
- **Model & Parameters:**
  - **Model:** `openai/gpt-oss-20b` (Groq free tier, remote API — no local model memory).
  - **Parameters:** `temperature=0.2`, `max_tokens=500`, `response_format={"type": "json_object"}`.
- **Tasks:**
  1. Design a compact, strict `SYSTEM_PROMPT` + user prompt that passes *only* the retrieved title records (up to 5) to `openai/gpt-oss-20b`, keeping token usage within free-tier RPM/TPM limits.
  2. Instruct the model to generate a `"why_it_matches"` explanation for each pick using *only* the provided `hook`, `overview`, genres, mood, and themes (no spoilers, no out-of-dataset titles).
  3. Assemble deterministic card fields directly from the dataset (`title`, `type`, `release_year`, `language`, `runtime_min` or `seasons`, `rating`, `hook`, India `Where to watch` entries with `platform`, `access_type`, and `as_of`, and `tmdb_url`) rather than letting the LLM rewrite factual metadata.
  4. Handle no-match (`no_matches` / `seed_not_found`) responses by clearly stating nothing matched and suggesting which filter(s) to relax.
- **Exit Criteria:**
  - Generated responses explain why each pick matches the user's vibe without inventing any title, year, rating, or platform.
  - `openai/gpt-oss-20b` with `temperature=0.2` and `max_tokens=500` runs within Groq free-tier limits and warm end-to-end generation completes in under 5 seconds.

---

## Phase 6: Guardrails

- **Goal:** Enforce all safety, grounding, anti-piracy, spoiler, and scope rules before retrieval and after LLM generation using **plain Python rules + the system prompt** (zero extra libraries, zero paid services).
- **Two-Layer Guardrail Design:**
  - **Pre-Retrieval Input Guardrail (`check_input_guardrails`):** Plain Python regex/keyword rules checking prompt injection, piracy requests, spoiler requests, and off-topic queries before calling ChromaDB or Groq.
  - **Post-LLM Output Guardrail (`enforce_output_guardrails`):** Plain Python verification that every `title_id` exists in `data/processed/title_payloads.json`, factual card fields come strictly from the dataset, and `why_it_matches` contains no piracy/spoiler leaks.
- **Tasks:**
  1. **Dataset-only grounding:** Verify every recommended `title_id` exists in the 3,000-title dataset; drop or reject any ungrounded title.
  2. **Zero hallucination:** Render factual metadata (`title`, `release_year`, `rating`, `platform`, `access_type`, `as_of`, `tmdb_url`) strictly from the verified dataset records.
  3. **Anti-piracy filter:** Detect requests for downloads, torrents, or free links to paid films; refuse piracy and suggest legal Indian platforms from the dataset instead.
  4. **No spoilers:** Refuse spoiler requests and constrain LLM context to `hook` and `overview` only.
  5. **Prompt-injection defense:** Detect/ignore user messages trying to override system rules.
  6. **Domain scope check:** Politely decline requests unrelated to movies or series.
  7. **Certificate safety:** Never treat `certification_in == "Unknown"` as safe or unsafe.
- **Exit Criteria:**
  - All guardrail categories (out-of-dataset, hallucination, piracy, spoilers, prompt injection, off-topic) are enforced in `src/app/guardrails.py` and verified with automated tests.

---

## Phase 7: UI

- **Goal:** Connect the cinematic single-page UI (`UI/index.html`) end-to-end to the Phase 6 guarded RAG pipeline via a lightweight **FastAPI + Uvicorn** Python server (`src/app/server.py`) ready for Render free tier.
- **Tasks:**
  1. Keep `UI/index.html` design intact (welcome message, 4 clickable example prompts, search/chat box, result cards, and mandatory TMDB/JustWatch footer).
  2. Build `src/app/server.py` with FastAPI serving `UI/index.html` at `GET /`, `GET /health`, and `POST /api/chat` wired to Phase 6 `chat()`.
  3. Update `UI/index.html` JavaScript (`applyQuery`) to call `POST /api/chat`, render up to 5 grounded movie/series cards (with `platform`, `access_type`, `as_of`, and `tmdb_url`), and display guardrail / no-match relaxation states cleanly.
  4. Handle Groq rate-limit or network errors gracefully in both the API and UI.
- **Exit Criteria:**
  - `GET /` serves `UI/index.html` and `POST /api/chat` returns Phase 6 guarded picks end-to-end.
  - Clicking any example prompt or submitting a question renders live grounded cards (or guardrail/no-match guidance) without altering the UI design.

---

## Phase 8: Testing

- **Goal:** Validate retrieval accuracy, filter logic, guardrails, and response latency against a 20-question test suite.
- **Tasks:**
  1. Create a **20-question test suite** covering:
     - Multi-filter natural language queries (language, era, length, `free_to_watch`, `platform_group`, `intensity`, `watch_with`, `content_notes` exclusions)
     - Vibe & theme queries
     - `"More like <title>"` queries
     - Empty-match queries (verifying filter-relaxation suggestions)
     - Guardrail tests (piracy, off-topic, prompt injection, unknown title outside dataset, empty certificate handling)
  2. Run automated assertions verifying dataset-only `title_id`s, required card fields, `as_of` dates, and no spoilers.
  3. Benchmark warm response latency across queries to confirm **< 5 seconds** per answer.
- **Exit Criteria:**
  - All **20 test questions pass** with 100% dataset grounding and zero guardrail violations.
  - Warm response time is consistently **under 5 seconds**.

---

## Phase 9: Deploy on Render

- **Goal:** Deploy Movie Buddy to a public Render free web service within the 512 MB RAM limit and verify live performance.
- **Tasks:**
  1. Add a Render start command / `render.yaml` or `Procfile` running the web app on `$PORT`.
  2. Ensure the pre-built persistent ChromaDB index is included or built cleanly during the Render build step so startup RAM stays minimal.
  3. Configure `GROQ_API_KEY` in Render's environment variables (never in Git).
  4. Deploy to Render free tier and monitor memory usage to confirm it stays under **512 MB RAM**.
  5. Smoke-test the live public URL with sample prompts and verify warm responses arrive in **under 5 seconds**.
- **Exit Criteria:**
  - App is live on a **public Render URL** within the 512 MB RAM free tier.
  - Live smoke tests pass with answers arriving in **under 5 seconds** once warm.
