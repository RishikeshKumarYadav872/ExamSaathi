# Development Progress

Rule: a phase starts only after the previous one is approved. A feature is "done" only when it has been tested.

| Phase | Status |
|---|---|
| 0. Architecture and planning | Approved (2026-12-28) |
| 1. Project initialization | Approved (2026-12-28) |
| 2. Database and authentication | Approved (2026-12-28) |
| 3. Document management | Approved (2026-12-28) |
| 4. PDF processing | Approved (2026-12-29) |
| 5. Embeddings and vector database | Approved (2026-12-29) |
| 6. Basic RAG | Approved (2026-12-29); measured with the real Gemini on 2026-12-31 |
| 7. Evidence verification and citations | Approved (2026-12-29); measured with the real Gemini on 2026-12-31 |
| First simple page (extra step, [roadmap 7.2](docs/07-roadmap-and-risks.md)) | Approved (2026-12-29); replaced by the pages of Phase 11 |
| 8. Hybrid retrieval | Approved (2026-12-29) |
| 9. Reranking | Approved (2026-12-29) |
| 10. Web search fallback | Approved (2026-12-29); not yet tried with the real Tavily |
| 11. Frontend and chat | Approved (2026-12-29); tested in a browser with the real API since Phase 15 |
| 12. Learning features | Approved (2026-12-29); 5 of 8 kinds tried once with the real Gemini |
| 13. Evaluation | Approved (2026-12-29); search and answers are measured |
| 14. Security and performance | Approved (2026-12-29) |
| 15. Testing | Approved (2026-12-29) |
| 16. Docker and deployment | Approved (2026-12-29); tested on GitHub, not online yet |
| 17. Final audit and documentation | Approved (2026-12-29) |
| Real Gemini (extra step) | Approved (2026-12-31) |
| Corrections after a review | Approved (2026-12-31) |
| Missing features | Approved (2026-12-31) |

## Phase 0 (2026-12-28)

**Done:** inspected the empty project folder and the PC; checked current package versions, Gemini prices and terms, and hosting limits; wrote the design documents in `docs/`.

**No application code was written in this phase.**

**Needed before Phase 1:**

- [x] Move the project out of OneDrive
- [ ] Install WSL and Docker Desktop. Never done: the full system runs on GitHub instead
- [x] Four open questions: defaults used, because no other preference was given. What is still an assumption is in [roadmap 7.5](docs/07-roadmap-and-risks.md)

**Not proven yet:** package versions working together, BM25 calculated from PostgreSQL, model memory use, and all speed and cost estimates.

## Phase 1 (started 2026-12-28)

### Built

- Own Git repository, and one on GitHub (public since 2026-12-29).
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

### Tested in Docker (on GitHub, 2026-12-28)

[CI run 52352089910](https://github.com/RishikeshKumarYadav872/ExamSaathi/actions/runs/52352089910):

- [x] Both Docker images build
- [x] Docker reports the database, Redis, API and worker as healthy
- [x] The migration runs on real PostgreSQL
- [x] 3 integration tests: `/ready`, a pgvector search, a job reaching the queue
- [x] A real job goes from the API through Redis to the worker
- [x] The page shows "All services are ready."

### Known limitations

- Dark mode colours exist, but there is no switch until Phase 11.
- With services down, `/ready` took about 4 seconds on Windows.
- The full stack has not been run on your own PC yet, because Docker is not installed there.

## Phase 2 (2026-12-28)

### Built

- Tables `users` and `refresh_tokens`, with migration `0002`. Other tables arrive with the feature that needs them.
- Register, login, refresh, logout, view and change your own profile.
- Argon2id password hashes, 15-minute access tokens, refresh tokens that work once, theft detection.
- Rate limits in Redis, and a check that blocks cookie requests from other websites.
- An admin check, ready for the evaluation pages. No endpoint uses it yet.

### Tested

[CI run 52354366846](https://github.com/RishikeshKumarYadav872/ExamSaathi/actions/runs/52354366846):

| Check | Result |
|---|---|
| Backend unit tests | 60 passed |
| Tests with real PostgreSQL and Redis | 34 passed |
| Sign up, log in and open the profile in the Docker containers | Passed |
| Migrations can be undone and applied again; models match the database | Passed |

**Can the tests fail?** We broke 23 protections one at a time (for example: no lock, ignored signature, blocked users allowed). The tests caught all 23. This was a one-time experiment on a temporary branch.

### Known limitations

- No login page yet; use `/docs`. Pages come in Phase 11.
- No password reset, email verification or common-password list.
- There is no command to make someone an admin yet.
- More details are in [security 5.1](docs/05-security.md).

## Phase 3 (2026-12-28)

### Built

- Table `documents`, with migration `0003`.
- Upload, list, view, rename, download and delete, only for your own documents.
- Checks on every upload: login, rate limit, size while it arrives, real PDF content, password, damage, number of pages, duplicates, and 50 documents per student.
- Every new PDF is opened in a separate process with time and memory limits.
- File storage behind an interface, so hosting can use S3 later. Docker keeps the files in a volume.

### Tested

[CI run 52357132619](https://github.com/RishikeshKumarYadav872/ExamSaathi/actions/runs/52357132619):

| Check | Result |
|---|---|
| Backend unit tests | 93 passed (2 of them run only on Linux) |
| Tests with real PostgreSQL and Redis | 70 passed |
| In the Docker containers: upload, replace the API container, download the same bytes, delete | Passed |

**Can the tests fail?** We removed 27 protections one at a time on a temporary branch. The first round had 26 and the tests missed one: the lock behind the 50-document limit. The code was right, but the test did not prove it. We fixed the test and repeated that case three times, and added the memory limit. All 27 are now caught.

### Known limitations

- Documents stay `pending`: reading their text is Phase 4.
- No page for uploading yet; use `/docs`.
- A crash at the wrong moment can leave an unused file in storage.
- No virus scan. More details are in [security 5.3](docs/05-security.md).

## Phase 4 (2026-12-29)

### Built

- Tables `document_chunks` and `processing_jobs`, with migration `0004`. Documents uploaded before it get a job automatically.
- The worker extracts text page by page, cleans it and splits it into chunks of at most 350 tokens. A chunk never crosses a page.
- Status goes from pending to processing, then completed or failed, with a reason the student can understand.
- Safe repeats: at most 3 attempts, no duplicate chunks, and an old attempt cannot overwrite a newer one.
- A timer queues lost jobs again every minute.
- New endpoints: retry a failed document, and see its chunks.

### Tested

[CI run 52361826792](https://github.com/RishikeshKumarYadav872/ExamSaathi/actions/runs/52361826792):

| Check | Result |
|---|---|
| Backend unit tests | 139 passed (2 of them run only on Linux) |
| Tests with real PostgreSQL and Redis | 99 passed |
| Real worker in Docker: upload to correct chunks | Passed |
| Real worker in Docker: worker stopped, queue wiped, job still finished | Passed |

**Can the tests fail?** We removed 30 protections one at a time on a temporary branch. The first valid round caught 25. The other 5 protections worked, but no test proved it, so we improved the tests and repeated those cases. All 30 are now caught.

**Speed, measured once on the development PC** with a generated 500-page PDF (1.5 million characters, 1,000 chunks): extract 1.0 s, clean 0.3 s, split 1.7 s. Real books and a small server will differ.

### Known limitations

- **Tested only with PDFs we generated.** Real notes with columns, tables or formulas may give text in a strange order. Try some of your own and look at the chunks.
- Scanned PDFs fail with a clear message, because they need text recognition (OCR).
- English only: the embedding model and its tokenizer do not suit Hindi.
- A header that also contains a page number, such as "DBMS Notes 7", stays in the text.
- Chunks have no embeddings yet, so nothing can be searched.

## Phase 5 (2026-12-29)

### Built

- Every chunk gets an embedding from `BAAI/bge-small-en-v1.5`, on our own processor. Migration `0005` adds the columns and processes older documents again.
- `POST /api/v1/search` finds a student's own passages by meaning, in all or in selected documents.
- The worker reports that it is alive during long work, and stops early if the document was deleted.
- The model is downloaded by a script that checks every file's fingerprint.

### Tested

[CI run 52367444357](https://github.com/RishikeshKumarYadav872/ExamSaathi/actions/runs/52367444357):

| Check | Result |
|---|---|
| Backend unit tests, with the real model | 149 passed (2 of them run only on Linux) |
| Tests with real PostgreSQL and Redis | 123 passed |
| Real search in Docker, with a question that shares no key words with the text | Passed |

**Known questions:** 12 questions about 12 short pages, asked in other words. All 12 pages were in the top 3, and 9 were first. This is a small check, not an evaluation.

**Can the tests fail?** We removed 21 protections one at a time. 19 were caught. One of the others was a duplicate setting, now removed. The other showed that our reason for a lock was wrong, so the code changed and got a new test. A repeat of these two and one new case was caught completely.

### Measured

| What | Result |
|---|---|
| Embedding speed on the development PC, long chunks | About 10 per second; about 4 with one processor core |
| Embedding one question on the development PC | About 18 ms |
| Backend Docker image | 2.53 GB |
| Memory in Docker after a short test | API 408 MB, worker 514 to 556 MB |

**Exact search or HNSW?** Exact, because it was more accurate and fast enough. See [the numbers](docs/03-database.md). The first HNSW measurement looked perfect but was wrong: most likely PostgreSQL reused an older plan with exact search. The impossible result gave it away.

### Known limitations

- Search always returns the closest passages, even if none answers the question. Evidence checks come in Phase 7.
- Search by meaning can miss exact names and codes. Keyword search comes in Phase 8.
- English only.
- The worker needs more than 512 MB of memory, so the smallest hosting plans are too small.
- Still tested only with generated PDFs, not real lecture notes.

## Phase 6 (2026-12-29)

### Built

- `POST /api/v1/chat` answers a question from the student's own passages. If they do not contain the answer, the student gets our fixed message.
- Chats are saved. Students can list, open, rename and delete them.
- Token use and time are saved with every answer and logged, without any text.
- A set of 16 questions and a script that measures search and answers.

### Tested

[CI run 52375110400](https://github.com/RishikeshKumarYadav872/ExamSaathi/actions/runs/52375110400):

| Check | Result |
|---|---|
| Backend unit tests | 212 passed (2 of them run only on Linux) |
| Tests with real PostgreSQL and Redis | 166 passed |
| In Docker: from PDF to saved answer, with a fake Gemini | Passed |
| In Docker: Gemini goes down, the student gets an error and never "not found" | Passed |

**Google's real library was tested, but only against our fake server.** The real Gemini has not answered a single question yet, because that needs an API key.

**Can the tests fail?** We removed 32 protections one at a time, and all 32 were caught. Two of them first looked caught only because an unstable test failed at the same moment. The cause was our fake server, which refused connections when many arrived together. After the fix, we repeated these two cases.

**A bug that an older test caught:** for a short time, a question of only spaces was accepted.

### Measured

| What | Result |
|---|---|
| Search on the 16 questions, best 8 passages | All evidence found, and a useful passage always first |
| Backend Docker image | 2.58 GB (Phase 5: 2.53 GB) |
| API memory in Docker after a short test | 468 MB (Phase 5: 408 MB) |

**The search result is less impressive than it looks.** The set has only 17 passages, and we return 8 of them. It cannot show whether Phases 8 and 9 improve anything, so those phases need harder questions.

### Known limitations

- **Quality, speed and cost of real answers are not measured yet.** Add a key and run `uv run python scripts/evaluate.py`.
- Nothing checks yet whether an answer is really supported by the passages. Gemini could add something from its own knowledge. Phase 7 adds these checks and the citations.
- Every question is answered on its own, so "and its disadvantages?" does not work yet.
- The answer arrives in one piece. Streaming comes with the chat page.
- ~~About 40 students can wait for an answer at the same moment; then the API gets slow for everybody.~~ Solved and measured in Phase 14.

## Phase 7 (2026-12-29)

### Built

- Every statement needs an exact quote. Code looks for the quote in the passage and removes the statement if it is not there.
- A separate Gemini call checks whether the quotes support the statements, which parts of the question are answered, and whether documents disagree.
- New results: `partial` names what is missing, and `conflict` shows both versions.
- Citations with document, page and exact words, taken from our database.
- Follow-up questions in a chat. The student sees how the question was understood.
- Deleting a document also erases its quotes in old citations.
- The evaluation has 21 questions, and 14 labelled statements that test only the checking call.

### Tested

[CI run 52381103414](https://github.com/RishikeshKumarYadav872/ExamSaathi/actions/runs/52381103414):

| Check | Result |
|---|---|
| Backend unit tests | 289 passed (2 of them run only on Linux) |
| Tests with real PostgreSQL and Redis | 176 passed |
| In Docker: from PDF to an answer with the right page and quote, with a fake Gemini | Passed |

**Can the tests fail?** We removed 49 protections one at a time. 46 were caught. For the other three the code was right, but no test proved it. We improved the tests and repeated these three: all caught.

**Mistakes found on the way:** a passage that disagreed was not shown if the answer already cited it for something else; the new migration could not be loaded outside a migration run; and the first version kept quotes of deleted documents, against our own design.

### Which required cases are proven

| Case ([list](docs/06-testing-evaluation.md)) | State |
|---|---|
| Fake citation, invented quote, invented page | **Proven.** This is plain code, whatever Gemini replies |
| Present, absent, partial, conflict | Our handling is proven. Whether the real Gemini judges correctly is **not measured** |
| Irrelevant passages, malicious PDF | Same: the text stays data, but the judgement of the real Gemini is **not measured** |
| Web safety | **Proven** in Phase 10: in Document Only mode the search service is called zero times |

### Measured

| What | Result |
|---|---|
| Search on the 21 questions, best 8 of 17 passages | All evidence found, and a useful passage always first. The set is too easy to compare search methods |
| Backend Docker image | 2.58 GB (unchanged) |
| API memory in Docker after a short test | 479 MB |

### Known limitations

- **Quality, speed and cost with the real Gemini are not measured.** Each question now needs three calls instead of one.
- The checking call can be wrong, and it uses the same model as the writing call.
- The planned comparison with a small local checking model is not done. It needs real Gemini results and another download.
- An answer that Gemini supports only with a shortened or changed quote is removed, so some right answers will become "not found". The evaluation counts these.
- "Not found in your documents" is always in English.
- No streaming and no student page yet.

## First simple page (2026-12-29)

### Built

- One page to create an account, log in and log out, upload several PDFs, see their status, delete them, and ask questions with follow-ups.
- Every statement has numbered sources with document, page and exact quote. A click opens the PDF at that page.
- Clear messages for: not found, partly found, documents disagree, failed upload, ended login, no connection. A question that failed stays in the box.
- The page's server passes requests on to the API, so the browser needs only one address ([security 5.1](docs/05-security.md)).
- The status page for developers moved to `/status`.

No new packages were added.

### Tested

| Check | Result |
|---|---|
| Frontend tests | 41 passed (35 new) |
| Lint, types, production build | Passed |
| [CI run 52391124742](https://github.com/RishikeshKumarYadav872/ExamSaathi/actions/runs/52391124742): login, upload, question, PDF and logout through the page's server, with the real API and a fake Gemini | Passed |
| By hand in a real browser, on a computer and a phone size | Passed, **but with a temporary stand-in for the API** (real reply formats, fixed answers), because Docker is not installed on the PC |

**Can the tests fail?** We removed 22 protections one at a time. 20 were caught. We added tests for the other two and repeated them: both caught.

**Mistake found in the browser:** Node's `fetch()` turns a 401 reply to a request with a body into a network error. So after 15 minutes, every question and upload would have failed instead of renewing the login. All tests had passed before; there is now a test for it.

### Known limitations

- Nobody had used this page together with the real API in a browser. *Solved in Phase 15.*
- Real Gemini answers are still not tried.
- A reload starts a new chat. Old chats are saved, but the page to open them comes in Phase 11, together with streaming, stopping an answer, choosing documents, highlighting the quote in the PDF, and the dark theme.
- All users of the page share the limits per IP. *Solved in Phase 16.*
- A file over 25 MB is always refused. The page says why, but a program that calls the page's server directly can get a wrong reason (503 or a closed connection).

## Phase 8 (2026-12-29)

### Built

- Keyword search with our own BM25. All statistics come only from the student's own, selected documents.
- Reciprocal Rank Fusion combines it with the search by meaning. Both `/search` and the chat use it.
- Exact names work however they are written: "CS-204", "CS204", "C++", "RFC 5905", "Section 4.2".
- Three settings: `KEYWORD_SEARCH`, `SEARCH_CANDIDATES`, `RRF_CONSTANT`.
- Nine new sample documents and 36 search questions, a script that compares the methods, and a speed benchmark.

One new package, only for tests: `rank-bm25`.

### Tested

[CI run 52398978557](https://github.com/RishikeshKumarYadav872/ExamSaathi/actions/runs/52398978557):

| Check | Result |
|---|---|
| Backend unit tests | 323 passed |
| Tests with real PostgreSQL and Redis | 181 passed |
| Our BM25 gives the same scores as `rank-bm25` on 200 random texts (with our rarity formula in both) | Passed |
| Old chunks get their words from the migration | Passed |
| The whole system in Docker, with a fake Gemini | Passed |

**Can the tests fail?** We broke the code in 37 ways, one at a time: 23 in the calculations, 14 in the database part. 36 were caught. The last one was a condition that made no difference, so we removed it.

**Mistakes found on the way:**

- Two passages often get exactly the same combined score, and then a random ID decided. Now the search by meaning decides.
- The first version of the query was slower: about 0.9 instead of 0.5 seconds for a student with 15,000 chunks.
- An older test failed, because combining moved one right page from place 3 to place 4. This is a real disadvantage, not a bug. The test now checks both methods with their own measured values.

### Measured

Details and limits: [6.4](docs/06-testing-evaluation.md) and [3.4](docs/03-database.md).

| What | Meaning only | Words only | Both |
|---|---|---|---|
| Evidence among the best 8, small library (77 passages) | 98.1% | 90.6% | 98.1% |
| Evidence among the best 8, larger library (about 1,100) | 94.3% | 81.1% | 98.1% |
| MRR, larger library | 0.876 | 0.802 | 0.868 |

### Known limitations

- **The gain is small and not proven.** It is 2 questions of 53, which may be luck. The order of the results did not get better.
- Reworded questions get a worse *order* than with meaning alone. The reranker of Phase 9 should repair this.
- With 15,000 chunks, keyword search needs about half a second, and sometimes more than one. Typical libraries are far smaller.
- Word endings and ignored words are for English only. Hindi words are split wrongly, because vowel signs are not letters for our rule.
- We wrote the documents and questions ourselves.
- Still not tried with the real Gemini.

## Phase 9 (2026-12-29)

### Built

- A second local model, `ms-marco-MiniLM-L6-v2`, reads the question together with each of the 10 best results.
- Its order and the order of the search are combined with RRF. The model does not decide alone, because it is weak at codes.
- If the model fails, the search order is used and the problem is logged, without any text of the student.
- One new setting: `RERANK_CANDIDATES` (0 switches it off).
- The download script gets both models and refuses a file with a wrong fingerprint.
- A script that compares ways of reranking, a speed benchmark, and 10 questions that our documents cannot answer.
- Docker builds the backend image once instead of three times.

No new package.

### Tested

[CI run 52453874788](https://github.com/RishikeshKumarYadav872/ExamSaathi/actions/runs/52453874788):

| Check | Result |
|---|---|
| Backend unit tests | 337 passed |
| Tests with real PostgreSQL and Redis | 184 passed |
| The whole system in Docker, with both models and a fake Gemini | Passed |

**Can the tests fail?** We broke the code in 24 ways, one at a time. At first 22 were caught. We added tests for the other two, and they are caught now.

**Mistakes found on the way:**

- The usual recipe, where the reranker decides alone, lost the right page for 5 of 40 error codes. So we combine both orders.
- The Docker test ran out of disk space on GitHub. The same image was built three times and downloaded packages were kept twice, so Phase 8 was already close to the limit.

### Measured

Details and limits: [6.4](docs/06-testing-evaluation.md).

| What | Without reranker | With reranker |
|---|---|---|
| Evidence among the best 8 (both libraries) | 98.1% | 98.1% |
| Evidence among the best 3, small library (77 passages) | 90.6% | 96.2% |
| Evidence among the best 3, larger library (1,115) | 88.7% | 98.1% |
| MRR, larger library | 0.868 | 0.912 |
| Extra time for each question | | about 0.6 s |
| Memory of the API in Docker, after a few short requests | 479 MB | 496 MB |
| Backend image | 2.58 GB | 2.76 GB |

### Known limitations

- **Better order, but not more evidence.** Gemini reads 8 passages and gets the same evidence as before. Whether its answers improve is unknown until we can ask the real Gemini.
- We chose the method and the number 10 after seeing results on the same questions, so the gain is probably a little too optimistic.
- In the small library, meaning plus reranker without keyword search gives a better order. Keyword search stays, because in the larger library it finds the evidence for 2 more questions. That is weak proof.
- The planned "Gate 1" (stop early if the best score is low) is **not built**. We measured it, and no limit separates questions with and without an answer.
- ~~Many questions at the same moment share the processor and will wait longer.~~ Measured and limited in Phase 14.
- English only.
- Still not tried with the real Gemini.

## Phase 10 (2026-12-29)

### Built

- A second mode, "Documents, then web". Document Only stays the default.
- The documents always come first. Only if they give no full answer, the page asks: "Search the web for this question?" A setting allows it without asking each time.
- Tavily behind an interface, with a time limit, a size limit and one repeat after a server error.
- Web answers are separate messages with a "Web-Sourced" label, the address of every website, an exact quote, and "Searched for: …".
- The same quote and support checks as for documents. Only the wording of the rules differs.
- The database refuses a web answer that cites a document, or the reverse.
- Two settings: `TAVILY_API_KEY` and `WEB_SEARCH_RESULTS`. Limits: 5 searches per minute and 20 per day for each student.

No new package: `httpx2` was already installed for Gemini.

### Tested

[CI run 52458827293](https://github.com/RishikeshKumarYadav872/ExamSaathi/actions/runs/52458827293):

| Check | Result |
|---|---|
| Backend unit tests | 384 passed |
| Tests with real PostgreSQL and Redis | 210 passed |
| Page tests | 53 passed |
| The whole system in Docker, with a fake Gemini and a fake Tavily | Passed |

We also tried the page in a real browser, at desktop and phone size, with a stand-in API: permission, "No", the setting, a failed search, and harmful links and HTML from a web page.

**Can the tests fail?** We broke the code in 48 ways, one at a time. At first 44 were caught. We improved the tests for the other four, and they are caught now.

**Mistakes found on the way:** the design said "only the question is sent". But the full version of a follow-up question can contain words from a private PDF. So for the web, the question is now completed from the student's own questions alone.

### Known limitations

- **Never tried with the real Tavily or the real Gemini.** Both need a key. Quality, speed and cost are not measured.
- Tavily's terms allow using questions to improve its products. The page says so before the student agrees.
- We prove that a web page says something, not that it is true or that the website is reliable.
- 1,000 free searches a month are shared by all students. When they are used up, the page shows an error.
- A follow-up question cannot refer to something that only a web answer mentioned.
- After a partial answer, the web is asked the whole question again.
- A web answer needs three more calls to Gemini.
- After a reload the page starts with an empty chat. Old chats, also with web answers, come with Phase 11.

## Phase 11 (2026-12-29)

### Built

- **Pages:** landing page, registration, login, dashboard, documents, PDF viewer, chat, chat history and settings, with a light and a dark theme, for computers and phones.
- **Live progress:** the student sees what happens, for example "Reading os.pdf…". The answer appears after its check, in one piece.
- **Stop:** ends the work on the server too. Nothing is saved, and the question goes back into the box.
- **PDF viewer** next to the chat: a click on a source opens the cited page and marks the exact quote. If the quote cannot be found there, the page says so.
- **Chat:** choose the documents to search in, upload PDFs, open, rename and delete old chats. An answer continues while the student looks at another page.
- **Documents:** drag and drop, rename, size, date, and "Ask about this".

One new package: `pdfjs-dist` (PDF.js, Apache-2.0). It adds 5 MB of files to the page's server, and a browser loads them only when a PDF is opened.

The pages for learning tools and quizzes come with Phase 12, and the evaluation dashboard with Phase 13. Until then there are no empty pages for them.

### Tested

[CI run 52464578275](https://github.com/RishikeshKumarYadav872/ExamSaathi/actions/runs/52464578275):

| Check | Result |
|---|---|
| Backend unit tests | 393 passed |
| Tests with real PostgreSQL and Redis | 224 passed |
| Page tests | 92 passed |
| The whole system in Docker, with a fake Gemini and a fake Tavily | Passed. New: live progress and Stop through the page's server |

We also tried the finished build by hand in a real browser, at desktop and phone size, in both themes, with a stand-in API and small PDFs that we made ourselves.

**Can the tests fail?** We broke the code in 59 ways, one at a time. At first 55 were caught. We improved the tests for the other four, and they are caught now.

**Mistakes found on the way**

- Stop ended the work, but the used tokens were logged only when Python's garbage collector ran. The unit test had passed by luck; the Docker test found it.
- Links inside a PDF would have worked in our viewer, so a harmful PDF could have led students to another website. They are switched off.

### Known limitations

- Nobody had used these pages together with the real API in a browser. *Solved in Phase 15.*
- Real Gemini answers are still not tried. We do not know how long each step takes with it.
- **Marking a quote is tested only with simple PDFs.** Pages with several columns, tables or formulas can fail. Then the right page opens without a mark.
- A call to Gemini that is already running cannot be stopped. Its tokens still count.
- The choice of documents and the mode are not saved with a chat. An old chat opens with "All documents" and "Documents only".
- The history has no search yet.
- The whole PDF is loaded before the first page appears, up to 25 MB.

## Phase 12 (2026-12-29)

### Built

- **Eight kinds of study material** from the student's own PDFs: summary, chapter summaries, revision notes, multiple-choice quiz, flashcards, short questions, important questions, and a comparison of two to four documents.
- **Every fact has a page number.** A click opens the PDF there with the quote marked, as in the chat.
- **Checks before anything is shown:** code looks for the exact quote, and a second call judges whether it supports the fact. Quiz questions must also be solved by a second call that does not know the key ([why](docs/02-rag-pipeline.md)).
- **Chapters** are found while a PDF is processed, from its bookmarks or from headings such as "Unit 3". The student can choose a chapter or pages.
- **Work in the background, step by step.** If Gemini is busy, it continues later where it stopped.
- **A second worker** for this work. The worker that opens PDFs still has no Gemini key.
- **Pages:** "Learn" with a form and a list; a quiz with one question at a time and instant feedback; flashcards that repeat until all are known.
- **Limits:** 5 requests a minute and 20 a day, 3 running at once, 200 stored.
- Deleting a document also deletes everything that was made from it.

Three new tables (migration 0010). No new package.

### Tested

[CI run 52473006461](https://github.com/RishikeshKumarYadav872/ExamSaathi/actions/runs/52473006461):

| Check | Result |
|---|---|
| Backend unit tests | 480 passed |
| Tests with real PostgreSQL and Redis | 269 passed |
| Page tests | 114 passed |
| The whole system in Docker, with a fake Gemini | Passed. New: a real PDF becomes a summary and a quiz in the study worker, through the page's server |

We also tried the finished build by hand in a real browser, with a stand-in API: quiz, flashcards, summaries, important questions and comparison, a failure with "Try again", deleting, keyboard use, phone and desktop, light and dark.

**Can the tests fail?** We broke the code in 114 ways, one at a time. At first only 89 were caught. For 22 we improved the tests. The other three showed code that did nothing, which we removed. All 112 that still apply are caught now. The most important gap: no test noticed when one student's material counted towards another student's limit.

**Mistakes found on the way**

- The page's server passes on only addresses from a fixed list, and the new ones were missing. So "Learn" could not work at all, although every other test was green. The browser check and the Docker test both found it. A new test now compares the list with the addresses that the page uses.
- "All of the above" was accepted as an option, although we mix the options afterwards.
- After "Show the answer" on a flashcard, the keyboard had no place on the page any more.
- A lock and a counter reset did nothing. They are removed.

### Known limitations

- **Nobody knows yet how good the material is.** The real Gemini has never written any. Our tests prove that unsupported facts are removed, not that a summary is useful.
- The second check is a language model too, so it can be wrong. The page tells the student to look at the source.
- **Free Gemini limits:** a summary of a long document can need up to 51 calls, and every student shares one key.
- Chapters begin with a page. Documents from before this phase have no chapters until they are uploaded again.
- Quiz results are not saved. After a reload, a quiz starts again.
- A comparison looks at the passages found for one topic, not at whole documents.
- If Gemini's reply for one part is never usable, the material fails there, and trying again asks for the same part.
- The second worker needs its own memory, which matters for hosting in Phase 16.

## Phase 13 (2026-12-29)

### Built

- **51 questions** with known answers and exact quotes: the 21 old ones for development and 30 new ones for the test. The new ones were committed before the first measurement ([why](docs/06-testing-evaluation.md)). Six new sample documents, so there are 20 now with 105 pages.
- **Search measurement:** Recall, Precision, MRR and time for vector search, keyword search, both, and both with the reranker.
- **Answer measurement:** right and wrong refusals, a word check, the four RAGAS grades (faithfulness, answer relevancy, context precision, context recall), time, tokens and price.
- **Honest numbers:** every share has a 95% range, methods are compared question by question, and "not measured" is never shown as 0.
- **Runs in the background**, saved question by question. If the free Gemini limit ends, the run can continue the next day. It refuses to continue if the settings, questions or code changed.
- **Dashboard** for admins at `/evaluation`, with every question and its problems. The API checks the role; a command on the server makes an account an admin.
- `scripts/evaluate.py` does the same measurements without the app.

Two new tables (migration 0011). One new package, RAGAS, which brings about 40 others.

### Measured results

**Search**, on the 25 test questions that have an answer, 105 passages:

| | Meaning | Words | Both | Both + reranker |
|---|---|---|---|---|
| Recall@8 | 0.98 | 1.00 | 0.98 | 1.00 |
| MRR | 0.95 | 0.98 | 0.98 | 0.97 |
| Average time, without the database | 17 ms | 18 ms | 19 ms | 131 ms |

**No method is provably better here.** The library is small and the questions are easy. Only in the larger library (1,143 passages, 53 other questions) the reranker clearly improves the order. [All numbers and what they mean](docs/06-testing-evaluation.md).

**Answers, RAGAS grades, tokens and cost: not measured yet.** There is no Gemini key.

### Tested

[CI run 52481826934](https://github.com/RishikeshKumarYadav872/ExamSaathi/actions/runs/52481826934):

| Check | Result |
|---|---|
| Backend unit tests | 529 passed |
| Tests with real PostgreSQL and Redis | 301 passed |
| Page tests | 129 passed |
| The whole system in Docker, with a fake Gemini | Passed. New: a student gets 403, an admin starts a real search measurement and an answers measurement with the real RAGAS, through the page's server |

We also tried the finished page by hand in a real browser, with a stand-in API: results, a stopped and continued run, starting a run, no results, no key, a normal student, phone and desktop, light and dark.

**Can the tests fail?** We broke the code in 114 ways, one at a time. At first 22 were not noticed. After better tests, all 114 are caught. The most important gap: no test noticed when a new run used the saved answers of an older run.

**Mistakes found on the way**

- The API loaded a slow text library at every start, only because one file needed the name of a type. An old test found it.
- A continued run could use up its time without measuring a new question. Now every turn measures at least one.
- The page's server did not know the new addresses, as in Phase 12. The Docker test found it before the page existed.

### Known limitations

- **Nobody knows yet how good the answers are.** The fake Gemini only proves that the counting is right.
- We wrote the documents and questions ourselves. They are short, clean and in English. Real PDFs are harder.
- 30 test questions show big differences only. With 27 of 30 right, the true value is probably between 74% and 97%.
- The judge is by default the same model as the writer, and may like its own answers. `EVALUATION_JUDGE_MODEL` can change that.
- A full answers measurement with the judge needs about 850 calls to Gemini, so probably several days with a free key.
- RAGAS makes the backend image 600 MB bigger (3.35 GB), and the study worker used 870 MB of memory after a measurement. This matters for hosting in Phase 16.
- The questions are used up slowly: every setting that we change *because of* the test results makes them less honest. Then we need new questions.

## Phase 14 (2026-12-29)

We went through the whole [security document](docs/05-security.md), looked for gaps, and measured the app with many students at once before changing anything for speed.

### Built

**Security**

- **PostgreSQL itself keeps students apart** (Row-Level Security, migration 0012). Even a query that forgets the filter shows only the student's own rows. Requests also have fewer rights: none can make an admin or change a finished answer. [How it works](docs/05-security.md)
- **Strict script rules for the page.** Only scripts with a secret number, new for every page, can run.
- **Change the password** in the settings. This ends all other logins. Easy passwords such as `Password2026!` are refused.
- **Locked containers.** No administrator rights and no changes to files. The worker that opens PDFs has no internet and no longer knows the secret that signs logins.
- **Package checks** on every push, for Python and JavaScript.
- A limit of 600 requests a minute for each student, for everything together, and safety headers on every reply.

**Reliability**

- Time limits for queries, locks and forgotten transactions. A busy database gives "try again soon" (503) instead of "something went wrong" (500).
- Every hour, unused files and expired logins are deleted. If too many files look unused, nothing is deleted.
- Every minute, the log shows how much work is waiting and since when.

**Speed with many students**

- A request gives its database connection back before it waits for anything.
- 100 requests can wait at the same moment instead of 40, but at most 60 of them for an answer.
- If a search would wait more than 2 seconds for the reranker, it continues without it.

### Measured results

100 sample students with the sample library, a fake Gemini that needs 3 seconds for each call, on GitHub's machine with 2 processor cores. The same script ran on the old and on the new version (`backend/scripts/load_test.py`). Times are the median; for the new version, of two runs.

| At the same moment | Before | After |
|---|---|---|
| 1 search | 0.44 s | 0.27 to 0.28 s (probably a faster machine, see below) |
| 4 searches | 1.6 s | 0.9 s (probably a faster machine) |
| 16 searches | 6.4 s | 2.3 s |
| 40 searches | **16.7 s** | **2.8 to 3.1 s** |
| 40 questions | 24.3 s | 13.1 to 13.8 s |
| 80 questions | **No reply after 2 minutes** | 60 answers in about 14 s, 20 students are told to try again |
| Opening a page while 80 wait | Not measured, the test stopped | 9 to 20 ms, the slowest 5% about 0.34 s |

- **We do not claim that one search became faster.** GitHub can give us a different machine each time. On an earlier run of the new version, one search took 0.46 s, like before. The big differences with 16 and more are real: they were similar in all four runs with the new limits.
- The faster searches have a price: when many search at once, some results come without the reranker, in a slightly less exact order.
- Nearly all of the search time is the reranker. We tried a version of the model with smaller numbers (int8). It was only 25 to 35% faster and changed the order of the results, so we did not use it.

### Tested

[CI run 52498281865](https://github.com/RishikeshKumarYadav872/ExamSaathi/actions/runs/52498281865):

| Check | Result |
|---|---|
| Backend unit tests | 569 passed |
| Tests with real PostgreSQL and Redis | 374 passed |
| Page tests | 135 passed |
| Package checks | No known problem that has a fix |
| The whole system in Docker, with a fake Gemini | Passed. New: script rules, changing the password, and what a break-in into a container could reach |

We also tried the page by hand in a real browser, with a stand-in API: an injected script does not run, all pages still work with the strict rules, and changing the password shows the right messages.

**Can the tests fail?** We broke the new code in 104 ways, one at a time. At first 13 were not noticed; after better tests, all are caught. The most important gap: with more than 1,000 files, a small mistake in the hourly cleaning would have deleted real PDFs of students, and no test noticed.

**Mistakes found on the way**

- **Requests could block each other forever.** Some held a database connection and waited for a thread. The others held a thread and waited for a connection. This was in the app since Phase 2, and only the load test showed it. Our first repair was not enough: FastAPI builds the reply in a second thread, so a request had to wait twice. A test with few threads and connections found that.
- A login with the old password could succeed if the password was changed in the same moment.
- After a migration, a connection could go back to the pool without a time limit for queries.
- One old test used a password that we refuse now, and one had a race: a document was deleted between saving and showing.

### Known limitations

- **Real Gemini: still not tried.** Its real speed and its own limits (the free tier allows few calls a minute) will decide how many students can ask at once, long before our limit of 60.
- Row-Level Security protects against our own mistakes. Somebody who can run any SQL they like could switch it off. The login and the workers do not use it.
- After a password change, an access token that was already given out works for up to 15 minutes.
- No password reset by email, because the app cannot send emails.
- All users of the page still share one IP address for the login limits. *Solved in Phase 16.*
- The limits for answers and for the reranker count per server process. We run one.
- The lines about waiting work are only in the log. Nobody gets an alarm.
- Pillow has one known problem without a fix, in a function that we never use. `langchain-community`, which RAGAS needs, is no longer maintained.

## Phase 15 (2026-12-29)

We compared the test list of the project brief with our tests. All 19 subjects and all 6 document-only cases already had backend tests. The gap was the whole app in a real browser, and what a student sees when something breaks.

### Built

- **33 tests in a real browser**, on every push, against the whole system in Docker: [list and rules](docs/06-testing-evaluation.md#tests-in-a-real-browser). 24 do what students do on a computer, one does it on a phone, and 8 stop a part of the system.
- **A fake Gemini that can play every result.** Words in the question decide it, such as "not found", "partial" and "conflict".
- **A report with pictures** of every failed browser test, kept on GitHub for 7 days.
- **One number for the coverage** of all backend tests. CI fails if it falls below 97%.
- **More backend tests** for rare moments, for example a document that is deleted right before each step of the work.

### Tested

[CI run 52522316929](https://github.com/RishikeshKumarYadav872/ExamSaathi/actions/runs/52522316929):

| Check | Result |
|---|---|
| Tests in a real browser | 33 passed |
| Backend unit tests | 570 passed |
| Tests with real PostgreSQL and Redis | 386 passed |
| Page tests | 139 passed |
| Code that the backend tests run | 98.7% of the lines |
| The whole system in Docker, and the package checks | Passed |

**Can the tests fail?** We broke the page in 32 ways and the API and the worker in 13 ways, one at a time.

- **API and worker:** all 13 are caught. At first 6 were not: when a document was deleted during the work, a broken check crashed the job, and our net for unknown errors hid it. The tests now also demand that no such error happens.
- **Page:** 31 of 32 are caught. The other one removes a second signal for drawing the marker in the PDF. The marker was right without it, so we kept the signal only as a safety.

### Mistakes found

- **Stop sent the question again.** The work ended, but the same click also pressed "Ask", because React had turned one button into the other. The student saw a new answer being written, and the tokens were paid twice. In the app since Phase 11; our own tests with a fake API had not noticed it.
- **After a login, study material and the evaluation page did not open again.** The student landed on the dashboard, because our list of allowed pages was from Phase 11.
- One browser test failed only sometimes. It chose a file on the dashboard while the next page was opening. The window for choosing files makes this impossible for a person, so we corrected the test.

### Known limitations

- **Real Gemini and real Tavily: still not tried.** The browser tests show that the app works, not that the answers are good.
- Only Google Chrome is tested. Firefox and Safari are not.
- The browser tests compare no pictures. A page that works but looks wrong would pass.
- 97% coverage means that a test runs the line, not that it checks the result. That is why we also break the code on purpose.
- If Gemini cannot be reached at all, we do not try again by ourselves. The student sees an error at once and can press Ask again; the question is still there.

## Phase 16 (2026-12-29)

The app can now move to a public server with a few commands. **It is not online yet:** that needs an account and a domain, which only you can create.

### Built

- **[Deployment guide](docs/08-deployment.md):** a comparison of five providers with current prices, every step from an empty server to a running app, updates, backups and logs.
- **HTTPS with Caddy.** Only the ports 80 and 443 are open. The page's server, the API and the databases can be reached only inside.
- **Failed logins are counted for each visitor**, not for everybody together. A made-up address does not help.
- **Scripts:** `create-env.sh` (settings with random secrets), `deploy.sh` (build, back up, update the database, start, or go back), `backup.sh` and `restore.sh`.
- **Safe settings:** in production, the app does not start with the example password, the example secret or an `http://` address.
- **Limits** for the memory and the logs of every service, and all of them start again after a restart of the server.

### Decisions

- **One server with Docker Compose** instead of a service for each part on Render: less than half the price, and the API and the worker can share the folder with the PDFs. So the planned S3 storage was not built.
- **The address travels in three steps** (Caddy, page server, API), and each believes only the one before it. In the API this needed no new code, only a setting of Uvicorn.
- **Going back over a database change needs a backup.** Undoing the change with Alembic would silently delete what is in the new tables.
- **A restore first fills a second database.** Only when everything has worked, the two change places.

### Tested

[CI run 52538523591](https://github.com/RishikeshKumarYadav872/ExamSaathi/actions/runs/52538523591):

| Check | Result |
|---|---|
| The life of a server: deploy, two visitors, backup, lost server, update, going back, restart | Passed |
| Browser tests over HTTPS, on that server | 25 passed |
| Browser tests as before, including outages | 33 passed |
| Backend unit tests | 572 passed |
| Tests with real PostgreSQL and Redis | 386 passed |
| Page tests | 144 passed |
| Code that the backend tests run | 98.7% of the lines |

Once, by hand: the whole server test with only 4 GB of memory, and on an Arm processor. Both passed.

**Can the tests fail?** We broke 30 things, one at a time. 28 are caught. The other two change nothing for a user: the page's server protects the address a second time after Caddy, and the start of the app updates a restored database a second time.

### Mistakes found

- `restore.sh` said "Restored" a moment before visitors could use the app. It now waits until everything can be reached.
- Our guide said that new secrets log everybody out. They do not, because the login cookie does not depend on them.

### Known limitations

- **Not online.** A real certificate from Let's Encrypt, a real domain and a real provider are not tried.
- One server: if it breaks, the app is offline until a backup is restored on a new one.
- No alarm if the app or a nightly backup fails, and backups are not encrypted.
- Real Gemini and real Tavily: still not tried, because there are no keys.
- Anybody can register, and there is no limit for all students together. A Gemini key with billing needs a spending limit at Google.

## Phase 17 (2026-12-29)

We read all code and all documents again, and compared them with each other and with the first list of requirements.

### Mistake found and corrected

**The same summary could be made twice at the same time.** If a job waits in the queue for more than ten minutes, a timer sends a second message, in case the first one was lost. The study worker does two jobs at once, so it could work on both messages. Nothing wrong was saved, because only the newest worker may save. But calls to Gemini were made twice, and each start used up an attempt, so in the worst case the work was given up. The same was possible for a measurement on the evaluation page.

Now a second message is ignored while somebody is working. Only the timer can give the work to somebody else, when nothing was heard for 20 minutes (measurement: 25).

*The price:* if a worker crashes, its material waits for this timer, and no longer starts again at once.

### Documents corrected

| Said | True |
|---|---|
| Neighbouring passages are added for sentences that continue on the next page | Never built. Now listed as a weakness |
| If nothing relevant is found, Gemini is not asked | No such limit exists, because none works (measured in Phase 9) |
| A table remembers the documents of a chat | Never built, and not needed |
| Deleting a user deletes the files too | There is no button for it, and the files go with the hourly cleaning |
| The server needs a key to read the code | The repository is public now |

New: [questions and answers about the design](docs/09-questions-and-answers.md), and a README that shows the measured results and the limits first.

### Checked, nothing to change

- Every address in the API document exists in the code, and the other way round.
- Rights of students and admins, login, permission for the web search, checks of quotes: as described in the [security document](docs/05-security.md).
- No known security problem in the npm packages, and no package that nobody uses.
- No secret in the files or in the history of the repository.

### Tested

[CI run 52583714570](https://github.com/RishikeshKumarYadav872/ExamSaathi/actions/runs/52583714570):

| Check | Result |
|---|---|
| Backend unit tests | 572 passed |
| Tests with real PostgreSQL and Redis | 388 passed (2 new) |
| Page tests | 144 passed |
| Tests in a real browser, also with parts of the system stopped | 33 passed |
| The life of a server, and 25 browser tests over HTTPS | Passed |
| Code that the backend tests run | 98.7% of the lines |

**Do the new tests find the mistake?** Yes. [Without the correction](https://github.com/RishikeshKumarYadav872/ExamSaathi/actions/runs/52583727439), exactly these two fail and all others pass.

### The first list of requirements: what is missing

| Missing | Why |
|---|---|
| Measured quality of answers, tokens and cost | Needs a Gemini key. Everything else for it exists |
| A public address | Needs a server and a domain |
| A real web search | Needs a Tavily key |

Everything else on the list is built and tested. LangChain is used only for splitting text, on purpose ([why](docs/01-architecture.md#where-the-project-differs-from-the-first-plan)).

## The real Gemini (2026-12-29 to 2026-12-31)

Until now, every test used a fake Gemini. This was the first time that the real one answered.

### Result

**29 of 30 test questions had the right result.** No question without an answer in the documents was answered (0 of 5), and none with an answer was refused (0 of 25). [All numbers, and why to read them with care](docs/06-testing-evaluation.md#results-for-answers).

### Two mistakes that only the real service could show

| Mistake | Correction |
|---|---|
| When two documents disagreed, the answer showed both versions but **no warning**. Gemini saw two supported statements and no contradiction | The rule now asks it to compare the passages with each other. Eight cases, three times each: all conflicts found, none invented |
| When the free calls of the day were used up, Google asked us to wait 80,280 seconds, and its library **slept for 22 hours**. Every answer would have hung, and 60 of them would have blocked the app for everybody | We repeat failed calls ourselves, wait at most 8 seconds between two tries, and otherwise say at once that the limit is reached. Tried with the real limit: 0.8 seconds |

We also compared a second, longer way to find conflicts, in which Gemini first writes down what every passage says. It was as good (24 of 24) but needed about half as much output again, so we kept the short rule.

### Not solved

- **1 of 3 conflicts in the test questions still has no warning.** We did not tune the rules on a test question.
- Multiple choice, written-exam questions and comparisons were not tried with the real Gemini: the 500 free calls of the day were used up.
- The real web search needs a Tavily key.

## Corrections after a review (2026-12-31)

The app ran on a normal Windows PC for the first time: an account, login, a PDF, search and the viewer worked. A review of the whole project then found the first two mistakes, and correcting them showed the third.

| Mistake | Correction |
|---|---|
| **A test could hang**, and [stopped the check of `main`](https://github.com/RishikeshKumarYadav872/ExamSaathi/actions/runs/52944029354) after 15 minutes. It replaced `time.sleep` for the whole program. A background thread of RAGAS, which sleeps once a second, then ran 1.5 million times a second and filled the memory. Before the merge, the same test had passed by luck | The test replaces the pause only in our own module |
| **After closing Docker Desktop, the database and Redis did not start again**, but the other services did | They have the same restart rule now, as they already had on the server. CI restarts Docker and checks that everything comes back |
| **The server test failed on some machines of GitHub.** A program of their own already uses port 443 there, on one address. We looked at eight machines to find it | The test uses only the address `127.0.0.1`. A real server is not affected, and CI checks separately that it still uses all addresses |

All of them were in our tests and in the setup for development. The app itself did not change.

## Missing features (2026-12-31)

We tried every feature in the running app and built what was missing and needs no other service.

| New | How it works |
|---|---|
| **Delete account**, in Settings | Asks for the password, then deletes the account, documents, files, chats and study material. The normal database role still has no right to delete an account. A test counts the rows of every table before and after, so a table that is added later is checked, too |
| **Study material waits for the daily limit** | Before, it tried again after 1, 2 and 5 minutes and then failed for good, although Google had said "in 21 hours". Now it waits that long, continues by itself, and the page shows when |
| **The chat says when to ask again** | At the daily limit it said only "later". Now it shows the day and the time, as the study material does |
| **An answer cannot take for ever** | 90 seconds after the question, no new call to Gemini starts, and the student gets a clear error. Before, a very busy Gemini could keep them waiting for many minutes |

Trying them in a small window showed an older mistake: in Settings, the whole page could scroll, and the bar at the bottom moved up. A hidden label was outside the area that scrolls. It is corrected on all pages, and the phone test checks it.

### Not solved

- Password reset and email verification need a service that sends emails.
- The real web search needs a Tavily key, and a public address needs a server.
