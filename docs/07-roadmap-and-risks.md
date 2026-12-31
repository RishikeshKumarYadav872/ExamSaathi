# 7. Roadmap and Risks

Status: all phases are built. What each one contains, how it was tested and what went wrong is in [DEVELOPMENT_PROGRESS.md](../DEVELOPMENT_PROGRESS.md).

## 7.1 What a developer needs

Docker, and about 25 GB of free disk space. A computer with 16 GB of memory and no graphics card is enough: both models are small and run on the normal processor. Keep the project outside folders that sync to a cloud, such as OneDrive, because they lock files during installs. How to start is in the [README](../README.md#run-it).

## 7.2 Changes to the first phase order

| Change | Reason |
|---|---|
| Docker Compose in **Phase 1**; Phase 16 keeps production images and deployment | We need PostgreSQL and Redis from the start |
| About 15 evaluation questions in **Phase 6**; grow to 50 in Phase 13 | Phases 7 to 9 make tuning decisions, which need measurements |
| A very simple upload and chat page after **Phase 7**; full UI stays in Phase 11 | Finds streaming and citation problems early, and gives a demo sooner. **Built,** and replaced by the full pages in Phase 11 |
| Tests in **every** phase; Phase 15 adds end-to-end tests and fills gaps | A mistake is cheap to fix on the day it is made |

## 7.3 Roadmap

Size compares phases with each other.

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
| **16** Deployment | Works at a public URL with migrations and backups. **Not reached:** it is tested on an empty server in CI, but not online | M |
| **17** Final audit | Docs match the code; [the main decisions are explained](09-questions-and-answers.md) | S |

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

## 7.5 Assumptions

| Assumption | If it changes |
|---|---|
| The PDFs are in English | Hindi needs a multilingual embedding model, and every document must be read again |
| "Check first, then show" is better than seeing the first words early | Showing words early would mean showing statements that nobody has checked |

## 7.6 What is missing, most important first

1. **Put it online.** [The guide](08-deployment.md) exists. A server and a domain are missing.
2. **Better and more measurements of answers:** real lecture notes, more questions about documents that disagree (1 of 3 was missed), and a different model as the judge.
3. **Password reset and email verification.** Both need a service that sends emails.
4. **A button to delete the whole account.**
5. **Sentences that continue on the next page** ([2.1](02-rag-pipeline.md#decisions-to-understand)): try it with the neighbouring passages, and keep it only if the measurement gets better.
6. **More kinds of files:** DOCX and TXT, scanned pages (OCR) and Hindi.
7. Tests in Firefox and Safari.
