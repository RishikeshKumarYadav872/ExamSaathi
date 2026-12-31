# ExamSaathi

[![CI](https://github.com/RishikeshKumarYadav872/ExamSaathi/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/RishikeshKumarYadav872/ExamSaathi/actions/workflows/ci.yml)

A study assistant that answers questions from your own PDFs. Every statement has a page and an exact quote, and if the answer is not in your documents, it says so.

Most demos of this kind send the best passages to a language model and trust the reply. Here, **code and a second call check every statement before the student sees it**.

## What it does

- **Ask your documents.** A click on a source opens the PDF at that page, with the quote marked. Follow-up questions work.
- **Honest results.** An answer is *supported*, *partly supported*, *in conflict* (your documents disagree) or *not found*.
- **Web search only with permission**, in a separate answer that is always labelled.
- **Study material with a page number for every fact:** summaries, revision notes, quizzes, flashcards, comparisons.
- **A dashboard for measured quality.** What was not measured says "Not measured".

## How an answer is made

```mermaid
flowchart LR
    Q["Question"] --> S["Search by meaning<br/>and by exact words"]
    S --> R["Combine and rerank:<br/>best 8 passages"]
    R --> W["Gemini writes<br/>statements with quotes"]
    W --> C["Code: is the quote<br/>really on that page?"]
    C --> K["Second call: does the<br/>quote support it?"]
    K --> D["Code decides:<br/>answered, partial,<br/>conflict or not found"]
```

## Measured, not guessed

Does combining the searches help? 53 questions, about 1,100 passages ([all results, also the bad ones](docs/06-testing-evaluation.md#64-the-experiment)):

| Search | Evidence among the 8 passages that Gemini reads | Order (MRR, 1 is best) |
|---|---|---|
| By meaning only | 94.3% | 0.876 |
| By words only (BM25) | 81.1% | 0.802 |
| Both, combined with RRF | **98.1%** | 0.868 |
| Both, then a reranker (what the app uses) | **98.1%** | **0.912** |

The set of questions is small and we wrote it ourselves. The better order is unlikely to be luck, but the step from 94.3% to 98.1% is only 2 questions and may be. On the 25 separate test questions with a small library, no method was clearly better.

**How good are the answers?** The real Gemini answered 30 test questions that were not used to improve anything ([details](docs/06-testing-evaluation.md#results-for-answers)):

| | Result |
|---|---|
| Right kind of answer, with the expected facts | **29 of 30** (with so few questions: somewhere between 83% and 99%) |
| Answered, although the documents do not say it | **0 of 5** |
| Refused, although the documents say it | 0 of 25 |
| Time | Half in about 5 seconds, 2 of 30 in about 40, because Google was busy |

The one mistake: two documents disagreed, and the answer showed both versions without the warning.

Other decisions that a measurement changed: [no vector index](docs/03-database.md#the-filtered-vector-search-problem), because searching one student's passages exactly was fast enough and found everything, and [a reranker that does not decide alone](docs/02-rag-pipeline.md#each-step-in-simple-words), because it lost pages with exact codes.

## What is not proven yet

- **How good the answers are with real lecture notes.** We measured with 30 short questions about our own clean documents, one try each.
- **The real web search has not been tried.** Its tests use a fake.
- **The app is not online.** The way to a public server is tested in CI, on a server that starts empty.
- English PDFs with real text only: no scanned pages. No password reset by email. Tested only in Chrome.

The [full list](docs/07-roadmap-and-risks.md#76-what-is-missing-most-important-first) says what comes next.

## Built with

Next.js, TypeScript and PDF.js · FastAPI and SQLAlchemy · PostgreSQL with pgvector · Redis and Celery · Sentence Transformers · Gemini · Docker and Caddy

## Run it

You need [Docker Desktop](https://www.docker.com/products/docker-desktop).

1. Copy the example settings. In `.env`, change the database password (it appears twice) and `JWT_SECRET`:

   ```powershell
   Copy-Item .env.example .env
   ```

2. Start everything:

   ```powershell
   docker compose up --build
   ```

3. To get written answers, put a [Gemini API key](https://aistudio.google.com/apikey) after `GEMINI_API_KEY=` in `.env`, then start again. **On the free tier, Google may use what you send**, so use only sample PDFs.

4. Optional: to allow web searches, put a free [Tavily API key](https://app.tavily.com) after `TAVILY_API_KEY=` in `.env`. Tavily gets the question, never text from a PDF, and **may use questions to improve its products**.

5. Open <http://localhost:3000>, create an account, upload a PDF, wait for **Ready** and ask a question. Click a source to open the PDF at that page, with the quote marked. **Learn** makes summaries, quizzes and flashcards.

To see the **evaluation page** with the measured quality, make your account an admin. Only somebody with access to the server can do this:

```powershell
docker compose exec api python -m app.make_admin you@example.com
```

More addresses: <http://localhost:3000/status> shows whether all services run, and <http://localhost:8000/docs> has the API documentation.

**Next time**, start it in the background. This downloads nothing again:

```powershell
docker compose up --detach
```

It then also comes back by itself whenever you open Docker Desktop. `docker compose stop` ends that, and your documents and chats stay. If you started it without `--detach`, press Ctrl+C to stop. Add `-v` to `docker compose down` only if you want to **delete the database and all uploaded files** too.

## Work on the code

You need [uv](https://docs.astral.sh/uv/) (it installs Python 3.13) and Node.js 24.

| Task | In `backend/` | In `frontend/` |
|---|---|---|
| Install | `uv sync` | `npm ci` |
| Get the two local models (133 and 91 MB, once) | `uv run python scripts/download_model.py` | |
| Tests | `uv run pytest` | `npm test` |
| Measure search (free) | `uv run python scripts/evaluate.py search` | |
| Measure answers (needs a Gemini key) | `uv run python scripts/evaluate.py answers` | |
| Lint | `uv run ruff check .` | `npm run lint` |
| Types | `uv run mypy` | `npm run typecheck` |
| Build | | `npm run build` |

Tests that need real services (start `docker compose up` first):

```powershell
cd backend
uv run --env-file ../.env pytest -m integration
```

These tests use their own database, `examsaathi_test`, and a temporary folder for files. They never touch your normal data. Without `--env-file`, tests use addresses that never work.

**Tests in a real browser** need Google Chrome and the whole system with a fake Gemini. The project name gives them their own empty database, so your data stays as it is. Stop the normal app first, because both use the same ports:

```powershell
docker compose down
$env:COMPOSE_FILE = "docker-compose.yml;.github/docker-compose.ci.yml"
$env:COMPOSE_PROJECT_NAME = "examsaathi-test"
docker compose up --build --detach
cd frontend
npm run e2e
npm run e2e:outages
```

`e2e` does what students do. `e2e:outages` stops one part of the system at a time and checks what they see. To see a failure step by step, run `npx playwright show-report`. Afterwards, `docker compose down -v` in the same window deletes the test database. **Close that window before you start the normal app again.**

To see how the app behaves with up to 80 students at once, start it with the fake Gemini and run `load_test.py`. It makes its own accounts and deletes them again:

```powershell
$env:COMPOSE_FILE = "docker-compose.yml;.github/docker-compose.ci.yml"
docker compose up --build --detach
Get-Content backend/scripts/load_test.py | docker compose exec -T api python -
```

## Put it online

One small Linux server with Docker is enough. [The deployment guide](docs/08-deployment.md) compares providers and explains every step. In short:

```bash
deploy/create-env.sh study.example.com   # settings with random secrets, once
deploy/deploy.sh                         # build, back up, update the database, start
deploy/backup.sh                         # save the database and all PDFs
deploy/restore.sh backups/<time>         # put a backup back
```

## Documents

**Start here:** [Questions and answers about the design](docs/09-questions-and-answers.md), the most important decisions on one page.

1. [Architecture and technology choices](docs/01-architecture.md)
2. [RAG pipeline, evidence checks and web search](docs/02-rag-pipeline.md)
3. [Database](docs/03-database.md)
4. [API](docs/04-api.md)
5. [Security](docs/05-security.md)
6. [Testing and evaluation](docs/06-testing-evaluation.md)
7. [Roadmap, risks and what is missing](docs/07-roadmap-and-risks.md)
8. [Deployment: hosting, updates, backups and logs](docs/08-deployment.md)
9. [Questions and answers about the design](docs/09-questions-and-answers.md)

[DEVELOPMENT_PROGRESS.md](DEVELOPMENT_PROGRESS.md) shows each phase: what was built, how it was tested, and the mistakes that were found.
