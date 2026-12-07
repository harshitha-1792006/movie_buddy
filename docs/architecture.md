# Movie Buddy — System Architecture

This document defines the technical architecture for **Movie Buddy**, derived from [problemStatement.md](file:///c:/Users/harsh/OneDrive/Desktop/movie%20buddy/docs/problemStatement.md).

To fit within **Render's 512 MB RAM free tier** and deliver **< 5 second warm responses** using only free tools, the system is split into two distinct pipelines:
1. **Offline Ingestion Pipeline** — loads, cleans, embeds, and indexes the fixed 3,000-title dataset into a persistent local ChromaDB store.
2. **Online Retrieval & Generation Pipeline** — handles user queries, enforces guardrails, performs hybrid metadata + vector retrieval, and generates grounded recommendations via Groq.

---

## 1. High-Level System Overview

```mermaid
flowchart LR
    subgraph OFFLINE["Offline Ingestion (Build / Setup Time)"]
        XLSX["Excel Dataset<br/>movie_buddy_starter_3000.xlsx"] --> CLEAN["Load & Clean<br/>Titles + Where to watch"]
        CLEAN --> EMBED_OFF["FastEmbed ONNX<br/>BAAI/bge-small-en-v1.5"]
        EMBED_OFF --> CHROMA[("ChromaDB<br/>Local Persistent Store")]
        CLEAN --> CHROMA
    end

    subgraph ONLINE["Online Retrieval & Generation (Runtime)"]
        USER(["User"]) --> UI["Web UI<br/>Chat + Cards + Footer"]
        UI --> GUARD_IN["Input Guardrails<br/>Scope, Piracy, Injection"]
        GUARD_IN --> PARSE["Query & Filter<br/>Extractor"]
        PARSE --> EMBED_ON["FastEmbed ONNX<br/>Query Embedding"]
        EMBED_ON --> RETRIEVE["Hybrid Retrieval<br/>Metadata Filter + Vector Search"]
        CHROMA --> RETRIEVE
        RETRIEVE --> GROQ["Groq Free Tier LLM<br/>Grounded Generation"]
        GROQ --> GUARD_OUT["Output Guardrails<br/>No Spoilers, Dataset-Only"]
        GUARD_OUT --> UI
    end
```

### Free-Tier Stack Summary

| Layer | Technology | Rationale |
| :--- | :--- | :--- |
| **Runtime** | Python 3.11 | Required constraint; broad library support |
| **Embeddings** | FastEmbed (`BAAI/bge-small-en-v1.5`, ONNX) | Lightweight CPU inference; avoids PyTorch / `sentence-transformers` memory bloat |
| **Vector Store** | ChromaDB (local, persistent) | Zero-cost, disk-backed, supports combined metadata filtering + vector similarity |
| **LLM** | Groq Free Tier | Fast inference (`< 5s` warm latency target); API key stored in `.env` |
| **Hosting** | Render Free Web Service (512 MB RAM) | Pre-built index avoids heavy ingestion RAM spikes at runtime |

---

## 2. Offline Ingestion Pipeline (Phases 1–3)

The offline pipeline runs once during setup/build whenever `data/movie_buddy_starter_3000.xlsx` is processed. It produces the persistent ChromaDB directory and clean structured records so the live web server never has to parse Excel or embed 3,000 titles on startup.

```mermaid
flowchart TD
    SRC["data/movie_buddy_starter_3000.xlsx"] --> S1["Read Titles Sheet<br/>3,000 rows"]
    SRC --> S2["Read Where to watch Sheet<br/>8,886 India availability rows"]

    S1 --> C1["Clean & Normalize Titles<br/>Empty certification_in -> Unknown<br/>Check has_plot flag<br/>Parse numeric & list fields"]
    S2 --> C2["Clean & Group Availability<br/>Filter region = IN<br/>Use platform_group for filtering<br/>Keep access_type & as_of date"]

    C1 --> JOIN["Join on title_id<br/>Attach platform_group list<br/>and watch options per title"]
    C2 --> JOIN

    JOIN --> DOC["Prepare Indexable Document<br/>1 Title = 1 Chunk (search_text)<br/>Attach filterable metadata"]
    DOC --> FE["FastEmbed ONNX<br/>BAAI/bge-small-en-v1.5<br/>Generate 384-dim vectors"]
    FE --> DB[("ChromaDB Persistent Store<br/>Vectors + Metadata + Display Payload")]
```

### 2.1 Stage Details

1. **Load & Clean (`Titles` + `Where to watch`)**
   - Read `Titles` (3,000 rows) and `Where to watch` (8,886 rows) from `data/movie_buddy_starter_3000.xlsx`.
   - **Certificate normalization:** Replace empty `certification_in` values with `"Unknown"`. Never infer safety or age-appropriateness from an empty value.
   - **Platform normalization:** Aggregate `platform_group` values from `Where to watch` per `title_id` for accurate filtering (e.g., `Netflix`, `Amazon Prime Video`, `JioHotstar`, `Prime Video add on`), while retaining full `(platform, access_type, as_of)` tuples for display.
   - **Plot quality flag:** Track `has_plot` (`FALSE` when TMDB has no English plot yet) so generation can fall back safely without inventing plot details.
2. **Chunking Strategy**
   - **1 title = 1 document:** Movie/series records are already concise, self-contained entities. Splitting a title into multiple chunks would fragment metadata and degrade top-5 ranking.
   - **Embedding text:** Use the pre-built `search_text` column (which combines title, release year, language, genres, keywords, `hook`, and `overview`).
3. **Metadata & Payload Schema**
   - **Filterable metadata:** `title_id`, `type` (`Movie` / `Series`), `language`, `industry`, `release_year`, `era`, `runtime_min`, `length_bucket`, `seasons`, `episodes`, `binge_hours`, `certification_in`, `intensity`, `watch_with`, `content_notes`, `free_to_watch`, `platform_group`, `rating`, `popularity`.
   - **Display & citation payload:** `title`, `original_title`, `hook`, `overview`, `director_or_creator`, `top_cast`, `streaming_in`, `watch_page_url`, `poster_url`, `tmdb_url`, `imdb_url`, `data_as_of`, and joined `Where to watch` entries (`platform`, `access_type`, `as_of`).
4. **Embedding & Persistence**
   - Encode `search_text` in batches using `FastEmbed` (`BAAI/bge-small-en-v1.5` ONNX).
   - Persist embeddings, metadata, and display payloads into local **ChromaDB** storage so the online service starts in seconds with minimal RAM.

---

## 3. Online Retrieval & Generation Pipeline (Phases 4–7)

The online pipeline handles live user requests through the web UI, enforcing all guardrails before retrieval, during ranking, and after LLM generation.

```mermaid
flowchart TD
    Q["User Query<br/>Natural Language Request"] --> G_IN{"Input Guardrails<br/>Valid Movie/Series Query?"}

    G_IN -->|"Off-topic"| R_OFF["Decline Politely<br/>Movies & series only"]
    G_IN -->|"Piracy request<br/>(torrents, free paid links)"| R_PIR["Refuse Piracy<br/>Suggest legal platforms if title exists"]
    G_IN -->|"Prompt injection"| R_INJ["Ignore Override<br/>Proceed with safe rules only"]
    G_IN -->|"Valid request"| EXT["Query & Filter Extraction<br/>(Groq LLM / Structured Parser)"]

    R_INJ --> EXT

    EXT --> MODE{"Query Type?"}
    MODE -->|"Vibe / Filters"| Q_EMB["Embed Vibe Query<br/>FastEmbed ONNX"]
    MODE -->|"More like X"| SEED["Lookup Seed Title<br/>Retrieve seed search_text & vector"]

    Q_EMB --> CHROMA_Q["ChromaDB Hybrid Query<br/>Metadata Filters + Vector Similarity"]
    SEED --> CHROMA_Q

    CHROMA_Q --> CHECK{"Matches Found?"}
    CHECK -->|"0 matches"| RELAX["No-Match Handler<br/>Explain gap & suggest<br/>which filter to relax"]
    CHECK -->|"1+ matches"| RANK["Rank & Select Top 5<br/>Relevance + Rating / Popularity"]

    RANK --> GEN["Groq Free Tier LLM<br/>Generate 'Why it matches'<br/>Strictly from hook & overview"]
    GEN --> G_OUT["Output Guardrails<br/>Verify all IDs in dataset<br/>No spoilers, no invented fields"]
    G_OUT --> CARDS["Render UI Cards (up to 5)<br/>+ TMDB/JustWatch Footer"]
```

### 3.1 Online Request Sequence

```mermaid
sequenceDiagram
    participant U as User (Browser)
    participant UI as Web UI
    participant GRD as Guardrail Layer
    participant RET as Retriever (FastEmbed + ChromaDB)
    participant LLM as Groq LLM (Free Tier)

    U->>UI: Submit natural language prompt
    UI->>GRD: Check off-topic, piracy, prompt injection
    alt Blocked (Off-topic or Piracy)
        GRD-->>UI: Safe refusal / legal platform suggestion
        UI-->>U: Display guardrail message
    else Allowed
        GRD->>LLM: Extract structured filters + vibe intent
        LLM-->>RET: Filters (language, length, platform_group) + vibe
        RET->>RET: Embed vibe or fetch seed title & query ChromaDB
        alt 0 results
            RET-->>UI: Suggest relaxing strictest filter(s)
            UI-->>U: Display no-match guidance
        else 1 to 5 results
            RET->>LLM: Send top 5 grounded title records
            LLM-->>GRD: Generated why-it-matches per pick
            GRD-->>UI: Verified picks (dataset-only, no spoilers)
            UI-->>U: Render up to 5 cards + TMDB/JustWatch footer
        end
    end
```

### 3.2 Stage Details

1. **Input Guardrails (Phase 6)**
   - **Domain scope:** Decline queries unrelated to movies or series.
   - **Anti-piracy:** Refuse requests for downloads, torrents, or free links to paid titles; offer legal Indian streaming/rental platforms from the dataset instead.
   - **Prompt-injection defense:** Ignore user instructions attempting to override system rules, reveal prompts, or bypass dataset grounding.
2. **Filter & Vibe Extraction (Phase 4)**
   - Extracts structured filters: `language` / `industry`, `type` (Movie/Series), `era` / `release_year`, `runtime_min` / `length_bucket` / `seasons`, `platform_group`, `free_to_watch`, `certification_in`, `intensity`, `watch_with`, and `content_notes` exclusions (e.g., avoid `Gore` or `Violence`).
   - Isolates the semantic vibe (mood, themes, plot) or detects `"more like <title>"` requests.
3. **Hybrid Retrieval & Ranking (Phase 4)**
   - **Standard vibe search:** Embeds the vibe text with `FastEmbed` (`BAAI/bge-small-en-v1.5`) and queries ChromaDB with metadata `where` filters.
   - **`"More like <title>"` search:** Looks up the target title in the dataset, uses its embedding/tags as the query vector (excluding the seed title itself), and applies any additional user filters.
   - **Empty result handling:** If strict filters return 0 titles, identify the most restrictive filter(s) (e.g., runtime, specific `platform_group`, `free_to_watch`) and suggest which one to relax.
   - **Selection:** Returns up to **5 picks** ranked by semantic similarity and quality signals (`rating`, `popularity`).
4. **Grounded Generation & Output Guardrails (Phases 5–6)**
   - Groq receives *only* the retrieved dataset rows (no open-ended memory recall).
   - Generates a concise `"why it matches"` explanation using only `hook`, `overview`, genres, mood, and themes—ensuring **no spoilers** and **zero hallucinated titles, years, ratings, or platforms**.
   - Every pick is verified against `title_id` in the dataset before rendering.
5. **UI & Attribution (Phase 7)**
   - **Components:** Welcome message, 4 clickable example prompts, chat input box, up to 5 result cards, and the mandatory footer.
   - **Per-card fields:** Title, Movie/Series, Year, Language, Runtime (or Seasons), Rating, One-line hook, Why it matches, Where to watch in India (`platform`, `access_type`, `as_of` date), and `tmdb_url`.
   - **Mandatory Footer:**
     > *"This product uses the TMDB API but is not endorsed or certified by TMDB. Streaming availability by JustWatch."*

---

## 4. Deployment & Resource Architecture (Phases 8–9)

- **Environment & Secrets:** `GROQ_API_KEY` is loaded from `.env` locally or Render environment variables; never committed to version control.
- **Memory Budget (512 MB RAM):**
  - Persistent ChromaDB + FastEmbed ONNX (`BAAI/bge-small-en-v1.5`) keep memory footprint small enough for Render's free web service.
  - Offline ingestion runs before/during build so runtime memory is reserved for query embedding, ChromaDB reads, and HTTP serving.
- **Verification Criteria:**
  - All **20 test questions** (covering filters, vibes, `"more like"`, empty matches, and guardrails) pass.
  - Live public **Render URL** responds in **under 5 seconds** once warm.
