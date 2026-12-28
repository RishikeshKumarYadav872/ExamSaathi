# Development Progress

Rule: a phase starts only after the previous one is approved. A feature is "done" only when it has been tested.

| Phase | Status |
|---|---|
| 0. Architecture and planning | Approved (2026-12-28) |
| 1. Project initialization | **Incomplete:** code done, full-stack test waits for Docker |
| 2. Database and authentication | Not started |
| 3. Document management | Not started |
| 4. PDF processing | Not started |
| 5. Embeddings and vector database | Not started |
| 6. Basic RAG | Not started |
| 7. Evidence verification and citations | Not started |
| 8. Hybrid retrieval | Not started |
| 9. Reranking | Not started |
| 10. Web search fallback | Not started |
| 11. Frontend and chat | Not started |
| 12. Learning features | Not started |
| 13. Evaluation | Not started |
| 14. Security and performance | Not started |
| 15. Testing | Not started |
| 16. Docker and deployment | Not started |
| 17. Final audit and documentation | Not started |

## Phase 0 (2026-12-28)

**Done:** inspected the empty project folder and the PC; checked current package versions, Gemini prices and terms, and hosting limits; wrote the design documents in `docs/`.

**No application code was written in this phase.**

**Needed before Phase 1** (details in [roadmap 7.1](docs/07-roadmap-and-risks.md)):

- [ ] Decide what to do with the Git repository in the home folder
- [x] Move the project out of OneDrive
- [ ] Install WSL and Docker Desktop
- [x] Four questions in [roadmap 7.5](docs/07-roadmap-and-risks.md): defaults used, because no other preference was given

**Not proven yet:** package versions working together, BM25 calculated from PostgreSQL, model memory use, and all speed and cost estimates.

## Phase 1 (started 2026-12-28)

### Built

- Own Git repository in `C:\dev\ExamSaathi` (nothing committed yet).
- Backend: settings, JSON logs, request IDs, one error format, `/health` and `/ready`, Celery worker with a test job, first migration (enables pgvector).
- Frontend: Next.js, Tailwind and shadcn/ui, with one page showing the real backend status.
- Docker Compose for all six services, Dockerfiles, `.env.example`, GitHub Actions CI.

### Tested (2026-12-28, on Windows)

| Check | Result |
|---|---|
| Backend unit tests | 20 passed |
| Backend lint, format, strict types | Passed |
| Frontend tests | 6 passed |
| Frontend lint, types, production build | Passed |
| npm vulnerability check | 0 found |
| API and frontend production builds running together, with database and Redis off | Correctly shown as not available |
| API stopped | Page correctly says it is not reachable |
| Compose and CI files against their official schemas | Valid |

### Not tested yet (needs Docker)

- [ ] Both Docker images build
- [ ] `docker compose up` starts all services as healthy
- [ ] The migration runs on real PostgreSQL
- [ ] 3 integration tests: `/ready`, a pgvector search, a job reaching the queue
- [ ] The worker picks up a job
- [ ] The page shows "All services are ready."
- [ ] CI runs on GitHub (needs a remote repository)

**Phase 1 is finished only when the Docker items pass.**

### Known limitations

- Dark mode colours exist, but there is no switch until Phase 11.
- With services down, `/ready` took about 4 seconds on Windows.
