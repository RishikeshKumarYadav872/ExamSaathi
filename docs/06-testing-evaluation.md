# 6. Testing and Evaluation

Status: the tests, the question set and the dashboard exist. Search (6.4) and [the answers of the real Gemini](#results-for-answers) are measured, each with a small set of questions. The real web search has **no results yet**.

**Testing** asks: does the code do what we wrote? It passes or fails.
**Evaluation** asks: how good are the answers? It gives a score.

## 6.1 Tests

| Level | What | Uses |
|---|---|---|
| Unit | Chunking, RRF, BM25, quote checks, decision rules | No network, very fast |
| Integration | API, database, ownership, upload-to-answer | Real PostgreSQL and Redis in Docker |
| Load | Up to 80 students at the same moment ([results](../DEVELOPMENT_PROGRESS.md)) | `scripts/load_test.py` with the fake Gemini, run by hand |
| Live | A few calls to real Gemini | Run by hand; costs quota |
| End-to-end | What students do, and what they see when a part of the system is down ([list below](#tests-in-a-real-browser)) | Real Chrome and the whole system in Docker, with a fake Gemini and a fake Tavily |

**A fake LLM and a fake web search** return prepared replies in normal tests. This keeps them free and repeatable, and lets us force bad behaviour, such as a fake citation, to prove our checks catch it.

**We use real PostgreSQL, not SQLite**, because SQLite has no pgvector or `tsvector`. Tests would pass against something we never ship.

### Tests in a real browser

They run on every push, in `frontend/e2e/`. Every test makes its own student.

| File | What it checks |
|---|---|
| `journey` | From a new account to the marked line in the PDF; follow-up question; renaming and deleting |
| `answers` | Not found, partial, conflict; the web only with permission; chosen documents; Stop |
| `learning` | Quiz, revision notes, flashcards and comparison, with their sources |
| `safety` | Nobody opens the documents, chats or study material of others; shared computer; harmful text in a PDF; new password |
| `problems` | Wrong login, unusable files, too many questions |
| `phone` | The main journey on a small screen |
| `outages` | Gemini, Tavily, the API, the database, Redis or the worker stops |

**Why so few?** A browser test is slow, and when it fails, it does not say which line is wrong. So the many special cases are unit and integration tests, and the browser tests check that all parts work together. This is called the *test pyramid*.

Two rules keep them useful:

- **Any script error on a page fails the test**, also one that the test does not look for.
- **No second try.** A test that fails only sometimes has found something, so we do not hide it.

They find things by the words and labels that a student sees, not by names in the code. So they also fail when a button has no name for a screen reader.

### Tests of a public server

The job `production` in [ci.yml](../.github/workflows/ci.yml) plays the life of a server on every push. It uses the same scripts as [the deployment guide](08-deployment.md):

| Step | What must be true |
|---|---|
| Deploy to an empty server | Random secrets, which are never replaced by accident |
| Look from outside | Only the ports 80 and 443 are open, `http://` leads to `https://`, and the certificate is checked |
| Two visitors | A stranger who guesses a password 10 times is stopped, also with a made-up address. The student can still log in |
| Browser tests | `journey` to `phone` from the list above, over HTTPS |
| Backup and restore | Newer data is gone, older data is back. A damaged backup changes nothing |
| Lose the server | An empty one with other secrets has the student, the PDF and the chat again |
| Update and go back | A version that changes the database, a refused way back, and the right way back with a backup |
| Restart | Everything starts by itself |

### Required document-only tests

| Case | Test setup | Must happen |
|---|---|---|
| Answer present | Fact on a known page | Correct page cited |
| Answer absent | Unrelated question | Exact fixed message, no citations |
| Partial | Only half is in the PDF | `partial`, names the missing half |
| Conflict | Two PDFs disagree | `conflict`, both cited |
| Irrelevant chunks | Same words, different topic | `not_found` |
| Malicious PDF | Contains instructions | Instructions not followed |
| Fake citation | Fake LLM invents an ID or quote | Claim removed |
| Web safety | Document Only, weak evidence | Search provider called **zero** times |

## 6.2 Evaluation dataset

51 questions about 20 short documents (105 pages). We wrote all of them ourselves, in `backend/evaluation/`.

| Type | Development | Test |
|---|---|---|
| Answer in one passage | 5 | 8 |
| Needs several passages | 2 | 5 |
| Needs several documents | 2 | 5 |
| Conflicting documents | 2 | 3 |
| Answer absent | 3 | 5 |
| Partial answer | 2 | 2 |
| Two documents agree | 1 | 1 |
| Document with instructions for AI systems | 1 | 1 |
| Follow-up question | 3 | 0 |
| **Total** | **21** | **30** |

Each question stores the expected answer, status and **supporting page plus quote**. We do not store passage IDs, because they change whenever we change how we split texts. A test checks that every quote is really on its page.

**Why two groups?** We saw the 21 development questions while we chose settings. The 30 test questions were written and committed to Git **before the first measurement with them**, and the history proves it. Only they count. Tuning and reporting on the same questions is like seeing the exam paper before the exam.

Two more sets for single steps:

- **14 labelled statements** (`statements.json`) test only the checking call. All quotes are real, but 8 of them do not support their statement.
- **36 search questions** (`search_questions.json`) only measure search. 12 ask for an exact name, code or number, 12 avoid the words of the text on purpose, and 12 are ordinary. The file also has 10 questions that our documents cannot answer.

```powershell
cd backend
uv run python scripts/evaluate.py search
uv run python scripts/evaluate.py answers
uv run python scripts/evaluate.py checker
```

`search` is free and sends nothing away. The other two ask Gemini and need a key. All save a file in `backend/evaluation/results/`. The evaluation page starts the same measurements for admins and saves them in the database.

The script checks answers with simple word lists, so **read the answers too**. A word check can miss a wrong sentence.

## 6.3 Metrics

**Retrieval** (no LLM needed, so it is free and repeatable)

| Metric | Question it answers |
|---|---|
| Precision@K | Of the K chunks found, how many are useful? |
| Recall@K | Of all useful evidence, how much did we find? |
| MRR | How high is the first useful chunk? Position 1 gives 1, position 2 gives 0.5 |

**Generation** (RAGAS)

| Metric | Question it answers |
|---|---|
| Faithfulness | Is the answer supported by the context? |
| Answer relevancy | Does it address the question? |
| Context precision | Are useful chunks ranked first? |
| Context recall | Does the context contain what is needed? |

RAGAS uses an LLM as the judge, so its scores can be wrong and can vary between runs. Read some of the graded answers yourself.

- **The judge is the same model as the writer** unless `EVALUATION_JUDGE_MODEL` says otherwise. A model may like its own answers too much. Every run records both names.
- **Answer relevancy** compares questions with our embedding model. There, two unrelated questions of our set already have a similarity of about 0.5. So this grade can only be compared with other runs of this app, not with numbers from other projects.
- A question that should be refused, and was, gets no grade. A question without an answer in the documents gets no context grades.

**System:** latency (average and p95), retrieval latency, tokens, cost, and abstention accuracy.

**Latency** is the time of the app itself. The pauses that we make between calls for the free limit are subtracted. Search times are measured in memory, without PostgreSQL.

**Abstention has two opposite failures**, so we report both:

- Answered when it should have refused: **hallucination**.
- Refused when the answer was there: **not useful**.

A system that always refuses would score perfectly on the first, so one number alone would mislead.

## 6.4 The experiment

| Setup | Vector | BM25 | RRF | Reranker |
|---|---|---|---|---|
| A | yes | | | |
| B | | yes | | |
| C | yes | yes | yes | |
| D | yes | yes | yes | yes |

Everything else stays the same: chunks, questions, K and model. Only then can we say what caused a difference.

### Results for A, B and C (Phase 8)

53 questions: the 36 search questions and the 17 earlier ones that have an answer in the documents. The new questions were written and committed **before** the first measurement. Gemini reads the best 8 passages, so "found" means: among the best 8.

**Small library:** our 77 passages.

| | Meaning only (A) | Words only (B) | Both (C) |
|---|---|---|---|
| Evidence found (Recall@8) | 98.1% | 90.6% | 98.1% |
| MRR | 0.907 | 0.804 | 0.881 |

**Larger library:** the same questions with about 1,000 passages from the Next.js guides added. We added this test after seeing the first result, because 8 of 77 passages is too easy.

| | Meaning only (A) | Words only (B) | Both (C) |
|---|---|---|---|
| Evidence found (Recall@8) | 94.3% | 81.1% | **98.1%** |
| MRR, all questions | **0.876** | 0.802 | 0.868 |
| MRR, exact names and codes (12) | 0.847 | 1.000 | **1.000** |
| MRR, reworded questions (12) | **0.667** | 0.125 | 0.418 |

**What this shows**

- With both methods, 2 more questions of 53 had their evidence among the 8 passages, and none lost it. The 95% interval for this gain goes from 0 to 9 points, so it **may still be luck**.
- The *order* did not improve. In the larger library, 7 questions got a better first position and 7 a worse one.
- Exact codes improve and reworded questions get worse, as expected.

**Decision:** we use both, because Gemini reads all 8 passages, so finding the evidence matters more than its position. The order is the job of the reranker (setup D, next section).

**Limits:** we wrote the documents and the questions ourselves. We did not tune any setting on these questions, but we chose the rule for ties after a first measurement; it changed the overall MRR by 0.001. They were not split into development and test questions; the next measurement (Phase 13) is.

```powershell
cd backend
uv run python scripts/compare_search.py
uv run python scripts/compare_search.py --extra ../frontend/node_modules/next/dist/docs
```

### Sentences that continue on the next page

None of our sample documents has such a sentence, so our questions could never show this problem. This test makes it on purpose: it starts a new page in the middle of 61 sentences that answer our questions.

| | Gemini reads both halves |
|---|---|
| The best 8 passages of the search | 31 of 61 |
| With the passage that has the other half | **56 of 61** |

The 5 others begin again with a number or a name, such as "takes at most | 15 minutes". We saw this only after the measurement, and did not change the rule to fit them.

The price here was 4 more passages for each question, because the test cuts almost every page. In our normal documents nothing is added.

**Not measured yet:** whether the *answers* of the real Gemini get better.

```powershell
cd backend
uv run python scripts/measure_page_breaks.py
uv run python scripts/measure_page_breaks.py --answers  # needs a Gemini key, about 150 calls
```

### Results for D: with the reranker (Phase 9)

Same questions, same libraries. The reranker reads the first 10 results of the search. Its order and the order of the search are combined with RRF.

| | Search alone (C) | With reranker (D) |
|---|---|---|
| **Small library** (77 passages): evidence among the best 8 | 98.1% | 98.1% |
| Evidence among the best 3 | 90.6% | **96.2%** |
| MRR | 0.881 | **0.907** |
| **Larger library** (1,115 passages): evidence among the best 8 | 98.1% | 98.1% |
| Evidence among the best 3 | 88.7% | **98.1%** |
| MRR, all questions | 0.868 | **0.912** |
| MRR, exact names and codes (12) | 1.000 | 1.000 |
| MRR, reworded questions (12) | 0.418 | **0.611** |

**What this shows**

- **The order gets better.** In the larger library, 7 questions got a better first position and none a worse one (95% interval for the MRR gain: 0.014 to 0.079). In the small library it was 6 better and 2 worse, which may be luck.
- **Gemini gets the same evidence as before.** It reads 8 passages, and for no question did that evidence change. We do not know whether a better order gives better *answers*: we measured answers only with the reranker, not without it.
- **A possible saving:** in both libraries, the best 5 passages with the reranker hold as much evidence as the best 8 without it. Sending 5 would save tokens. We did not change this, because it must be tested on real answers first.

**Why the reranker does not decide alone.** That is the usual recipe, so we tested it (`compare_reranking.py`). 40 pages differ only in an error code, and the question is just the code, for example "E61". The page has "E-61".

| | Right page among the best 8 | MRR, larger library | Questions with a worse first position |
|---|---|---|---|
| Search alone | 40 of 40 | 0.868 | |
| Reranker decides, reads 10 | 35 of 40 | 0.912 | 4 |
| Reranker decides, reads 20 | 32 of 40 | 0.907 | 4 |
| **Combined, reads 10 (chosen)** | **40 of 40** | 0.912 | **0** |
| Combined, reads 20 | 39 of 40 | 0.921 | 1 |

With the full question "What does error E-61 mean?", all variants found all 40.

**Is keyword search still worth it?** Meaning plus reranker, without keywords:

| | Meaning + reranker | Both searches + reranker |
|---|---|---|
| Small library: evidence among the best 8 | 98.1% | 98.1% |
| Small library: MRR | **0.962** | 0.907 |
| Larger library: evidence among the best 8 | 94.3% | **98.1%** |
| Larger library: MRR | 0.915 | 0.912 |

In a small library, keyword search makes the order **worse**. In a larger one it finds the evidence for 2 more questions, and a passage that is not found cannot be repaired later. So we keep both, but 2 questions are weak proof.

**A minimum score does not work.** We hoped that a low best score means "no answer here". We compared the 53 questions with 14 that our documents cannot answer (small library):

| Stop below | Real answers hidden (of 53) | Unanswerable questions stopped (of 14) |
|---|---|---|
| -10.9 | 0 | 4 |
| -10 | 4 | 5 |
| -5 | 10 | 9 |
| 0 | 17 | 11 |

The limit -10.9 looks harmless, but it hides 1 real answer in the larger library. So there is no such limit in the app.

**Cost for each question**, with passages of full size:

| Passages read | Our PC (10 threads) | GitHub's Linux machine (1 thread) |
|---|---|---|
| 10 | 0.6 to 0.7 s | 0.6 s |
| 20 | 1.1 to 1.3 s | 1.2 s |

It needs about 130 MB more memory. These times are for one question at a time. Several at the same moment share the processor and wait longer; we have not measured that.

**Limits:** we chose "combined" and "reads 10" **after** seeing these results on the same questions, so the gain is probably a little too optimistic. The limits of Phase 8 above apply too.

```powershell
cd backend
uv run python scripts/compare_reranking.py
uv run python scripts/compare_reranking.py --extra ../frontend/node_modules/next/dist/docs
uv run python scripts/benchmark_reranker.py
```

### Results on the test questions (Phase 13)

The 25 test questions that have an answer in the documents; 105 passages; measured once, with the code of the first commit that could do it.

| | Meaning (A) | Words (B) | Both (C) | Both + reranker (D) |
|---|---|---|---|---|
| Recall@1 | 0.66 | 0.68 | 0.68 | 0.68 |
| Recall@3 | 0.96 | 0.98 | 0.98 | 0.98 |
| Recall@8 (what Gemini reads) | 0.98 | 1.00 | 0.98 | 1.00 |
| Precision@8 | 0.19 | 0.24 | 0.19 | 0.20 |
| MRR | 0.95 | 0.98 | 0.98 | 0.97 |
| Average time, without the database | 17 ms | 18 ms | 19 ms | 131 ms |

**What this shows: no method wins.** The biggest differences are 1 or 2 questions of 25, and every 95% interval contains 0. All four find almost everything.

- **The questions are too easy to separate the methods.** They use many of the same words as the texts, and with 105 passages there is little to confuse. This is also why searching by words alone looks so good here, while it was clearly the weakest with reworded questions in Phase 8.
- **We keep the reranker**, but its reason is the larger library (1,000 passages, above), not this table. Here it costs 0.1 seconds and gains nothing that we can prove.
- Recall@1 cannot reach 1, because many questions need two passages. Precision@8 cannot be high, because most need only one of the eight.

With the six new documents we also repeated the comparison of Phases 8 and 9 (53 questions):

| | A | B | C | D |
|---|---|---|---|---|
| 105 passages: Recall@8 | 98.1% | 90.6% | 98.1% | 98.1% |
| 105 passages: MRR | 0.893 | 0.799 | 0.867 | 0.898 |
| 1,143 passages: Recall@8 | 94.3% | 81.1% | **98.1%** | **98.1%** |
| 1,143 passages: MRR | 0.862 | 0.792 | 0.854 | **0.887** |

In the larger library, the reranker still improves the order of C (MRR +0.033, 95% interval 0.005 to 0.067). For all other steps, the interval contains 0.

### Results for answers

The real Gemini (`gemini-3.5-flash-lite`, free key) answered all 51 questions once, between 29 and 31 December 2026, with the search that the app uses. [All answers and grades](../backend/evaluation/results/20261229-202735-answers.json).

| | Test (30) | Development (21) |
|---|---|---|
| **Right result:** the right kind of answer, with the expected facts | **29** (range 83% to 99%) | 21 (85% to 100%) |
| Answered, although the documents do not say it | 0 of 5 | 0 of 4 |
| Refused, although the documents say it | 0 of 25 | 0 of 17 |
| RAGAS faithfulness: the passages support the answer | 0.97 | 0.95 |
| RAGAS answer relevancy: the answer fits the question | 0.90 | 0.92 |
| RAGAS context recall: the passages hold all needed facts | 1.00 | 1.00 |
| RAGAS context precision: useful passages come first | 0.67 | 0.65 |
| Time: average, and the slowest 5% | 8 s, over 39 s | 16 s, over 42 s |
| Tokens for one answer, in and out | 2,480 and 270 | 2,472 and 265 |
| Price of one answer in the paid tier | $0.0014 | $0.0014 |

Only the test column says something about new questions. We used the development questions to improve the rules, so 21 of 21 proves little.

**The one mistake.** "How many days in a row must I be away to get mess money back?" The rules of 2025 say seven days and those of 2026 say five. The answer gave both, each with its year and its page, but **without the warning** that the documents disagree. So 2 of 3 conflicts in the test were found. We did not change the rules afterwards: a test question that is used for tuning is no test any more.

**What we changed before the test.** On the development questions, the real Gemini missed the conflicts at first. It saw two supported statements and no contradiction. Now the rule asks it to compare the passages with each other. The [14 statements with a known verdict](../backend/evaluation/statements.json) then went from 10 right (1 missed conflict, 3 without a reply because the internet was gone) to 14 right.

**Read these numbers with care**

- **The questions are ours**, and the documents are short, clean and in simple English. Real lecture notes are harder.
- **"Right" is a simple check** of the kind of answer and of expected words. The judge is the same model that wrote the answers, so it can make the same mistakes.
- **One try for each question.** A second run can end differently.
- **Two fixed sentences of ours lower faithfulness.** "Your documents do not agree about this" and "Not found in your documents" are in no passage, so RAGAS can count them as unsupported.
- **We do not trust the context precision here.** All 13 grades of 0 belong to questions with several parts or versions, where each passage alone holds only half of the answer. For one of them we asked the judge again, and it called the same first two passages useful. The [comparison without a judge](#results-on-the-test-questions-phase-13) is the better proof for the search.
- **The time depends on Google.** Half of the test answers took about 5 seconds or less, but 2 of 30 took about 40. The free tier often replied "high demand", and then the app tried again. The time is measured without the database.

**Saving quota:** retrieval metrics run on all four setups with no LLM. The LLM-based metrics ran only on the setup that the app uses. Comparing them with "meaning only" is still open. One full answering pass is about 51 × 3 = 150 LLM calls. The judge needs about 14 more for each question, so together about 850. The free limit is 500 calls a day. If it ends in the middle, the run stops, keeps its results and can be continued the next day.

**Being honest about a small dataset:** with 30 test questions and a score near 80%, the 95% margin is roughly **±14 points**. A 3-point gain would prove nothing. The dashboard shows this range for every share (Wilson interval), and compares setups question by question: it draws the questions again 5,000 times and looks at how much the difference changes (bootstrap).

If hybrid search or reranking does **not** help, we report that.

## 6.5 Reproducible results

Each run saves its settings, dataset version, model names, Git commit and the result of every question. If any of these change, a stopped run refuses to continue, so one table never mixes two versions of the app.

The dashboard reads only these saved runs. With no run, it shows "No results yet", and a value that was not measured says "Not measured", never 0. The test questions come first, and the development questions stay folded away.
