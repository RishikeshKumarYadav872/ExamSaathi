# 7. Roadmap and Risks

## 7.1 Fix before Phase 1

Found while inspecting your PC on 2026-12-28.

### 1. Your Git repository covers your whole home folder (serious)

The repository root is `C:\Users\rishi`, not this project, and its remote is `AI-mock-interview`. Running `git add .` from the home folder and pushing could **publish private files**, such as `.claude.json`, `.bash_history` and `Documents`. Nothing is committed or staged so far.

**Done in Phase 1:** ExamSaathi has its own repository, with no remote yet. **Still open:** the home-folder repository.

**Fix:** give ExamSaathi its own repository in Phase 1. Separately, the accidental `C:\Users\rishi\.git` should be removed, **but only after you confirm you do not need it**. I have not changed it.

### 2. The project is inside OneDrive

OneDrive would try to sync tens of thousands of small dependency files and can lock files during installs.

**Done in Phase 1:** the project is now in `C:\dev\ExamSaathi`.

### 3. Docker and WSL are not installed

**Still open on your PC.** GitHub runs the full-stack tests, but you need Docker to run the app yourself: PostgreSQL, Redis and the worker. You must install these yourself, because it needs administrator rights and probably a restart.

### Your machine

16 GB RAM, 12 logical processors, about 316 GB free, no NVIDIA GPU. That is enough: both models are small and will run on the CPU.

## 7.2 Suggested changes to the phase order

| Change | Reason |
|---|---|
| Docker Compose in **Phase 1**; Phase 16 keeps production images and deployment | We need PostgreSQL and Redis from the start |
| About 15 evaluation questions in **Phase 6**; grow to 50 in Phase 13 | Phases 7 to 9 make tuning decisions, which need measurements |
| A very simple upload and chat page after **Phase 7**; full UI stays in Phase 11 | Finds streaming and citation problems early, and gives you a demo sooner. **Built,** and replaced by the full pages in Phase 11 |
| Tests in **every** phase; Phase 15 adds end-to-end tests and fills gaps | Your own rule 13 |

## 7.3 Roadmap

Size compares phases with each other. I have not given dates, because they depend on how many hours you have each week and how deeply you study each phase before approving it.

| Phase | Finished when | Size |
|---|---|---|
| **1** Setup | One command starts everything; health checks pass; CI runs | M |
| **2** Database and auth | Login, refresh and logout work; token tests pass | M |
| **3** Documents | Upload, list, rename, delete work; user B cannot reach user A's files | M |
| **4** PDF processing | Correct page on every chunk; running a job twice makes no duplicates | L |
| **5** Embeddings | Known questions find the expected chunk; exact and HNSW compared | S |
| **6** Basic RAG | Answers use documents only; token use is logged | M |
| **7** Verification | All cases in [testing 6.1](06-testing-evaluation.md) pass | **L** |
| **8** Hybrid retrieval | BM25 matches the reference library; A, B, C compared | M |
| **9** Reranking | D compared; memory and latency measured | S |
| **10** Web search | No search without permission, proven by tests | M |
| **11** Frontend | Full journey works; citation opens the right page | **L** |
| **12** Learning tools | Every item is grounded and cited | L |
| **13** Evaluation | 50 questions; real results on the dashboard | M |
| **14** Security and speed | Security checklist reviewed; slowest steps improved | M |
| **15** End-to-end tests | Main journeys pass in a browser | M |
| **16** Deployment | Works at a public URL with migrations and backups | M |
| **17** Final audit | Docs match the code; interview notes ready | S |

**If placements come early,** Phases 1 to 9, a simple UI and the evaluation already make a strong project. Learning tools and web search can wait. A small project with real measurements is better than a large unfinished one.

## 7.4 Risks and solutions

| Risk | Solution |
|---|---|
| Free Gemini limits block evaluation | Cache replies, use a fake LLM in tests, run retrieval metrics without an LLM |
| Verification makes answers slow | Show progress; log time per step; use a small model for checks |
| System refuses too often | Report false refusals; tune on development questions |
| PDF text in the wrong order (two columns) | Include such PDFs in tests; extractor is replaceable |
| Scanned PDFs | Detect and explain; add OCR later if needed |
| Hindi or Hinglish notes | The chosen embedding model is English only; see question 1 |
| Quote cannot be highlighted | Still open the correct page; highlighting is a bonus |
| Models use too much memory when hosted | Measured in Phase 9: about 500 MB for the API and 560 MB for the worker, so 512 MB is too little. Load once per process; ONNX versions may need less (not tried) |
| Google retires a model | Model name is a setting; the evaluation set checks the replacement |
| Hosting costs | One small server instead of a service for each part, see [Deployment 8.2](08-deployment.md#82-where-to-host-it) |
| The only server breaks | A backup every night, copied to another place. A test restores one on an empty server |
| Libraries do not work together | Lock versions; CI installs from the lock file |

## 7.5 Questions for you

I will use the default if you have no preference.

1. **Are your PDFs in English only?** *Default: yes.* Hindi needs a multilingual model, and changing later means re-embedding everything.
2. **Are you happy with "check first, then stream"?** *Default: yes.* Safer, but the first words appear later.
3. **Do you accept the phase changes in 7.2?** *Default: yes.*
4. **Do you have a placement deadline?** *Default: none.* If so, we put the most valuable phases first.
