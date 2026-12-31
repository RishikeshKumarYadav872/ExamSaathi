# 1. System Architecture

Status: everything on this page is built, unless it says otherwise. See [DEVELOPMENT_PROGRESS.md](../DEVELOPMENT_PROGRESS.md).

## 1.1 The idea in one minute

A student uploads PDFs and asks questions. We do not send whole PDFs to an AI model. We:

1. Cut each PDF into small pieces ("chunks") and remember which page each came from.
2. When a question arrives, find the few chunks most likely to contain the answer.
3. Give only those chunks to the AI model and ask it to answer from them.
4. **Check the answer against the chunks in code** before the student sees it.
5. Show the answer with page citations, or say honestly that it was not found.

This pattern is called **Retrieval-Augmented Generation (RAG)**. Step 4 is what makes this project different from a basic RAG demo.

## 1.2 System diagram

```mermaid
flowchart TB
    subgraph Browser
        UI["Next.js UI<br/>chat, library, PDF viewer"]
    end

    subgraph Backend["Backend: one codebase, three processes"]
        API["FastAPI API<br/>auth, documents, chat"]
        WORKER["Celery worker<br/>extract, chunk, embed"]
        STUDY["Study worker<br/>summaries, quizzes"]
    end

    subgraph Data
        PG[("PostgreSQL + pgvector<br/>all data, vectors, job status")]
        REDIS[("Redis<br/>job queue, rate limits")]
        FILES[("File storage<br/>original PDFs")]
    end

    subgraph External
        GEMINI["Gemini API"]
        WEB["Web search provider<br/>only with permission"]
    end

    UI -->|"HTTPS, SSE stream"| API
    API --> PG
    API --> REDIS
    API --> FILES
    REDIS -->|"jobs"| WORKER
    REDIS -->|"jobs"| STUDY
    STUDY --> PG
    STUDY --> GEMINI
    WORKER --> PG
    WORKER --> FILES
    API --> GEMINI
    API -.->|"consent required"| WEB
```

### Why this shape?

It is a **modular monolith**: one backend codebase with clear internal modules, run as three processes.

- **Why not microservices?** They solve problems of large teams and independent scaling. Here they would add network failures and deployment work with no benefit.
- **Why a separate worker?** Embedding a 300-page PDF on a CPU is slow. If the API did it, the upload would hang and other users would wait. The API saves the file, queues a job and replies immediately.
- **Why a second worker for study material (Phase 12)?** Two reasons. A summary waits for Gemini for minutes, and must not hold up uploads. And the worker that opens PDFs from strangers is the most likely one to be attacked, so it has no Gemini key. The study worker has the key, but never opens a PDF.

## 1.3 Backend layers

```mermaid
flowchart LR
    R["Routers<br/>HTTP only"] --> S["Services<br/>business rules"]
    S --> P["Repositories<br/>database queries"]
    S --> G["RAG modules<br/>retrieve, rerank, verify"]
    S --> I["Provider interfaces<br/>LLM, search, storage"]
    P --> D[("PostgreSQL")]
```

| Layer | Job | Must not |
|---|---|---|
| Router | Read the request, call a service, return a response | Contain business rules or SQL |
| Service | Business rules, transactions, permissions | Know about HTTP |
| Repository | Database queries, **always filtered by `user_id`** | Make business decisions |
| Provider interface | Hide an outside service | Leak vendor types into services |

**In short:** "Each outside service sits behind an interface, so tests use a fake LLM and I can replace Gemini or the search provider without touching business logic."

## 1.4 Technology choices

Versions were checked on PyPI, npm and Docker Hub on 2026-12-28. The exact versions are in the lock files.

| Choice | Why | Cost / alternative |
|---|---|---|
| **Python 3.13** | FastAPI, PyTorch and Celery support it. Version 3.14 is out, but one release behind is safer for ML libraries. | `uv` installs it |
| **FastAPI + Pydantic** | Validates input, generates API docs, supports streaming | Django has more built in, but is heavier for an API |
| **PostgreSQL 17 + pgvector** | Users, chunks, vectors and keyword search in **one** database, so one transaction covers all of them | Pinecone or Qdrant scale further, but add a second system to keep in sync |
| **SQLAlchemy 2 + Alembic** | Typed queries, versioned schema changes | Learning curve |
| **Celery + Redis** | Standard Python job queue with retries | Celery's normal worker mode does not support Windows, so the worker runs in Docker |
| **`BAAI/bge-small-en-v1.5`** embeddings | 384 dimensions, 33M parameters, MIT licence, runs on a CPU | **English only**; reads at most 512 tokens |
| **`cross-encoder/ms-marco-MiniLM-L6-v2`** reranker | 23M parameters, Apache-2.0, CPU-friendly | Trained on web search and weak at codes, so it does not decide the order alone ([measured](06-testing-evaluation.md)) |
| **`pypdfium2`** extraction | Permissive licence, uses the PDF engine from Chrome | PyMuPDF is excellent, but AGPL: its terms would affect a closed-source version |
| **Gemini** via `google-genai` | Good at filling in forms (JSON with a schema); has a free tier | See 1.5 |
| **Tavily** for web search (Phase 10) | Returns exact pieces of page text, which our quote check needs. 1,000 free searches a month, no credit card | It may use questions to improve its products. See 1.5 |
| **JWT + Argon2id** | Standard token auth, modern password hashing | See the [security document](05-security.md) |
| **Next.js + TypeScript + Tailwind + shadcn/ui + PDF.js** | Typed UI, accessible components | Next.js is more than a pure SPA needs, but is valued by employers |

### Where the project differs from the first plan

**LangChain: only its text splitter package.** Our verification and citation logic is custom, and hiding it inside a framework makes it harder to debug and explain. *In short: "I wrote the pipeline myself so I could test each step."*

**BM25: calculated ourselves from PostgreSQL data.** This one needs care, because PostgreSQL's built-in `ts_rank` is **not** BM25: it ignores how rare a word is across the collection.

| Option | Verdict |
|---|---|
| `rank-bm25` library | Rebuilds an index in memory from all of a user's chunks. Good as a **test reference** |
| `pg_textsearch` extension | Real BM25, permissive licence, but needs a server-level setting and is not on Render's extension list |
| ParadeDB `pg_search` | Powerful, but AGPL and also not on Render's list |
| **Chosen:** PostgreSQL counts the words; we apply the BM25 formula | Real BM25, works on any PostgreSQL, statistics stay inside one user's documents |

Built in Phase 8. A test compares our scores with `rank-bm25`, which is installed only for tests. We dropped the planned `KeywordRetriever` interface: there is one method and no second one planned, and it is a single function that is easy to replace.

**File storage: an interface, today with one version.** Files are in a folder (built in Phase 3), which the API and the worker share. That is enough on one server, so Phase 16 did not add the planned S3 version. It would be needed for several servers, or on Render, where a disk can be used by **only one service**.

### Decisions made while building

| Decision | Why |
|---|---|
| **Synchronous SQLAlchemy**, not async | Simpler, and the API and worker share the same code. FastAPI runs normal `def` endpoints in a thread pool, so one slow request does not block others. *Trade-off:* each running request uses a thread, so a database connection must never be held while waiting for Gemini |
| **TypeScript 6.0**, not 7 | The Next.js lint tools need a version below 6.1 |
| **`tokenizers` below 0.24**, not 1.0 (Phase 4) | The `transformers` library, needed in Phase 5, does not accept 1.0 yet |
| **The CPU version of PyTorch** (Phase 5) | The normal Linux version also downloads graphics card libraries that we cannot use, and they take several GB |
| **The model files are not in Git**, but their fingerprints are (Phases 5 and 9) | 133 and 91 MB are too big for Git. The download script accepts only files with the right SHA-256, so a changed model is refused |
| **Google's Interactions API**, not `generateContent` (Phase 6) | Google recommends it for new projects and calls the other one legacy |
| **No `temperature` setting** (Phase 6) | New Gemini models ignore it. So the same question can get different words each time |
| **`httpx2` for Tavily**, not Tavily's own library (Phase 10) | We need one simple request, and Google's library already brings `httpx2`. So no new package is installed |
| **Progress and Stop use one mechanism** (Phase 11) | The functions that write an answer are Python generators: they report a step before each slow part. If nobody asks for the next step, the rest never happens. So Stop needs no extra table, queue or endpoint |
| **PDF.js in our own page**, not the browser's PDF viewer (Phase 11) | Only then can we mark the quote. We use its viewer part, which draws only the pages that are visible, and about 100 lines of its 6,500 lines of CSS |
| **Our own search for the quote in the PDF**, not the one in PDF.js (Phase 11) | Theirs searches the whole document and could jump to a different page than the cited one. Ours looks only at the cited page, and says so if it finds nothing |
| **Study material is its own job, saved step by step** (Phase 12) | A long summary needs about 50 calls. If Gemini is busy after part 17, the next attempt continues with part 18, and no call is paid twice |
| **A long document is read in parts of 20 passages** (Phase 12) | Language models skip the middle of long texts. In small parts, every page gets attention, and quotes stay easy to check |
| **A measurement is a job in the app, not only a script** (Phase 13) | The dashboard shows only what the app itself measured and saved, with its settings and Git commit. The script uses the same code |
| **Sample documents are searched in memory** (Phase 13) | So test texts never appear between the documents of a student. The ranking code is the app's own, only PostgreSQL is left out. So the search times on the dashboard do not include the database |
| **RAGAS gets our Gemini connection and our embedding model** (Phase 13) | It needs no second key and follows our time limits. By default it reports to its makers how it is used; we switch that off. *Price:* about 40 more packages, which make the backend image 600 MB bigger |
| **PostgreSQL knows who asks** (Phase 14) | Row-Level Security is a second lock behind our own filters. [Security 5.2](05-security.md) explains how it works together with a connection pool |
| **A request gives its database connection back before it waits**, also for a free thread (Phase 14) | Otherwise requests can block each other: some hold a connection and wait for a thread, the others hold a thread and wait for a connection |
| **Busy means "no" at once, not a long line** (Phase 14) | At most 60 answers at the same moment, and at most 2 s of waiting for the reranker. So the app stays usable for everybody else |
| **`celery[redis]`**, not only `celery` | Without the extra, a package the worker needs is missing in production. Test tools hid this; CI now checks it |
| **Our own ASGI middleware** for request IDs and errors | Starlette's simpler kind has known limits around streaming, which chat needs |
| **System fonts** | The build does not depend on downloading fonts |
| **Libraries are added when a phase uses them** | Smaller images, and nothing unexplained in the project |

## 1.5 Gemini: model, cost and a privacy warning

The model name is a setting, never hard-coded. Prices are from Google's pricing page on 2026-12-28, per 1M tokens:

| Model | Input | Output | Use |
|---|---|---|---|
| `gemini-3.5-flash-lite` | $0.30 | $2.50 | Suggested default for development |
| `gemini-helium` | $1.50 | $7.50 | Compare when real answers have been measured |

Both also list a free tier.

**Cost:** one question makes 3 calls. [Measured](06-testing-evaluation.md#results-for-answers) with short sample documents: about 2,500 tokens in and 270 out, so **$0.0014** on Flash-Lite. Real notes have longer passages; our first estimate for them was 6,500 and 900 tokens, about $0.004. The app logs the real usage.

> **Privacy:** Google's terms say content sent through the *unpaid* tier may be used to improve its products and may be read by human reviewers, and they ask you not to submit personal or confidential information.
> Use the free tier only with sample PDFs. Before real students upload notes, switch to the paid tier and show a clear notice.

**Free limits:** our free key allowed **500 calls a day** for Flash-Lite in December 2026. That is about 160 answers a day **for all students together**, so the free tier is enough for a demo, not for a class. Google shows your actual limits only in AI Studio. Blogs disagree widely, so check [your own page](https://aistudio.google.com/rate-limit) first.

## 1.6 Folder structure

```text
ExamSaathi/
├── README.md
├── DEVELOPMENT_PROGRESS.md
├── docker-compose.yml
├── docker-compose.prod.yml     # what is different on a public server
├── .env.example                # names only, never real keys
├── deploy/                     # put online, back up, restore
├── docs/
├── backend/
│   ├── pyproject.toml
│   ├── Dockerfile
│   ├── alembic/                # database migrations
│   ├── app/
│   │   ├── main.py
│   │   ├── core/               # settings, security, logging, errors
│   │   ├── api/v1/             # routers
│   │   ├── schemas/            # Pydantic request and response shapes
│   │   ├── models/             # SQLAlchemy tables
│   │   ├── repositories/       # queries, always scoped to a user
│   │   ├── services/           # business rules: chat, understanding, answering, quotes, verification
│   │   ├── ingestion/          # extract, clean, chunk, embed
│   │   ├── evaluation/         # questions, measures, RAGAS
│   │   ├── providers/          # llm, web_search, storage
│   │   └── worker/             # Celery app and tasks
│   ├── evaluation/             # questions, sample documents, results
│   ├── scripts/                # measurements and downloads, run by hand
│   └── tests/                  # unit, integration, fixtures
└── frontend/
    ├── e2e/                    # tests in a real browser
    └── src/                    # app (pages), components, features, lib
```

## 1.7 Running costs to expect

PyTorch and both models do not fit safely into the 512 MB of a free Render service. In Docker, the API used 496 MB and the worker 557 MB after a few short requests (measured in Phase 9), and long passages need more. At current Render prices:

| Part | Plan | Per month |
|---|---|---|
| API | 2 GB | $25 |
| Worker | 2 GB | $25 |
| PostgreSQL | 256 MB to 1 GB | $6 to $19 |
| Redis | Free, 25 MB | $0 |
| **Total** | before frontend and file storage | **$56 to $69** |

Render's free PostgreSQL also **expires after 30 days**, so it is unsuitable for a link on your resume.
**Decision in Phase 16:** one small virtual machine that runs Docker Compose. It costs less than half, and the API and the workers can share a folder. The comparison of providers is in [Deployment 8.2](08-deployment.md#82-where-to-host-it).

## Sources

[Tavily prices](https://docs.tavily.com/documentation/api-credits) · [Tavily terms](https://www.tavily.com/terms) · [Exa prices](https://exa.ai/pricing) · [Brave Search API](https://brave.com/search/api/) · [Gemini models](https://ai.google.dev/gemini-api/docs/models) · [Gemini pricing](https://ai.google.dev/gemini-api/docs/pricing) · [Gemini terms](https://ai.google.dev/gemini-api/terms) · [Gemini limits](https://ai.google.dev/gemini-api/docs/rate-limits) · [Render pricing](https://render.com/pricing) · [Render free tier](https://render.com/docs/free) · [Render disks](https://render.com/docs/disks) · [Render extensions](https://render.com/docs/postgresql-extensions) · [pg_textsearch](https://www.postgresql.org/about/news/pg_textsearch-v10-3264) · [pg_search](https://pgxn.org/dist/pg_search/0.18.4/pg_search/README.html) · [bge-small](https://huggingface.co/BAAI/bge-small-en-v1.5) · [MiniLM reranker](https://huggingface.co/cross-encoder/ms-marco-MiniLM-L6-v2)
