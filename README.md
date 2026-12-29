# ExamSaathi

A study assistant that answers questions from your own PDFs, with page-level citations, and says so honestly when the answer is not there.

> **Status: Phase 16.** You can upload PDFs, ask questions, follow the progress live and stop an answer. Every statement shows its page and quote, and a click opens the PDF there with the quote marked. Old chats are kept. If your documents do not have the answer, you can allow a web search. From your PDFs you can also make summaries, revision notes, quizzes, flashcards and comparisons, with a page number for every fact. Admins can measure the quality of search and answers and see the results on a page. Not tried with the real Gemini or the real web search yet. The full Docker setup is tested in CI, also in a real browser. It is ready for a public server, but not online yet. See [DEVELOPMENT_PROGRESS.md](DEVELOPMENT_PROGRESS.md).

## Main ideas

- **Your documents are the source of truth.** Document Only mode is the default.
- **Answers are checked before they are shown.** Citations and quotes are checked by code, not trusted from the AI.
- **Web search is optional**, needs permission, and is always labelled separately.
- **Quality is measured**, never guessed.

## Stack

Next.js, TypeScript and PDF.js · FastAPI · PostgreSQL with pgvector · Redis and Celery · Sentence Transformers · Gemini · Docker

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

To stop, press Ctrl+C. Add `-v` to `docker compose down` only if you want to **delete the database and all uploaded files** too.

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

## Design documents

1. [Architecture and technology choices](docs/01-architecture.md)
2. [RAG pipeline, evidence checks and web search](docs/02-rag-pipeline.md)
3. [Database](docs/03-database.md)
4. [API](docs/04-api.md)
5. [Security](docs/05-security.md)
6. [Testing and evaluation](docs/06-testing-evaluation.md)
7. [Roadmap, risks and open questions](docs/07-roadmap-and-risks.md)
8. [Deployment: hosting, updates, backups and logs](docs/08-deployment.md)
