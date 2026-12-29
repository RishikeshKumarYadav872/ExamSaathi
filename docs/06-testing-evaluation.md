# 6. Testing and Evaluation

Status: the tests of Phases 1 to 12 and the comparison of search methods (6.4) exist. Everything that needs the real Gemini or the real web search has **no results yet**. RAGAS, the full question set and the dashboard come in Phase 13.

**Testing** asks: does the code do what we wrote? It passes or fails.
**Evaluation** asks: how good are the answers? It gives a score.

## 6.1 Tests

| Level | What | Uses |
|---|---|---|
| Unit | Chunking, RRF, BM25, quote checks, decision rules | No network, very fast |
| Integration | API, database, ownership, upload-to-answer | Real PostgreSQL and Redis in Docker |
| Live | A few calls to real Gemini | Run by hand; costs quota |
| End-to-end | Register, upload, ask, click citation | Real browser, automatic in Phase 15; tried by hand in Phases 11 and 12 with a stand-in for the API |

**A fake LLM and a fake web search** return prepared replies in normal tests. This keeps them free and repeatable, and lets us force bad behaviour, such as a fake citation, to prove our checks catch it.

**We use real PostgreSQL, not SQLite**, because SQLite has no pgvector or `tsvector`. Tests would pass against something we never ship.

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

50 questions, written and checked by hand, on PDFs we wrote ourselves or that have an open licence.

| Type | Count |
|---|---|
| Answer in one chunk | 15 |
| Needs several chunks | 8 |
| Needs several documents | 7 |
| Conflicting documents | 6 |
| Answer absent | 10 |
| Partial answer | 4 |
| **Total** | **50** |

Each question stores the expected answer, status and **supporting page plus quote**. We do not store chunk IDs, because they change whenever we change chunking.

**20 development questions, 30 test questions.** We tune settings on the first group and report only the second. Tuning and reporting on the same questions is like seeing the exam paper before the exam.

### What exists today (Phase 9)

Three sets about 14 short documents (77 pages) that we wrote ourselves, in `backend/evaluation/`:

- **21 questions** (`questions.json`): two conflicts, one case where documents agree, three missing answers, two partial ones, three follow-up questions, invented facts that no model can know, and a page with an instruction for AI systems.
- **14 labelled statements** (`statements.json`): these test only the checking call. All quotes are real, but 8 of them do not support their statement.
- **36 search questions** (`search_questions.json`): these only measure search. 12 ask for an exact name, code or number, 12 avoid the words of the text on purpose, and 12 are ordinary. The file also has 10 questions that our documents cannot answer.

```powershell
cd backend
uv run python scripts/evaluate.py --retrieval-only
uv run python scripts/evaluate.py
```

The first command is free and sends nothing away. The second one asks Gemini and needs a key. Both save a report in `backend/evaluation/results/`.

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

RAGAS uses an LLM as the judge, so its scores can be wrong and can vary between runs. We hand-check a sample and record the judge model.

**System:** latency (average and p95), retrieval latency, tokens, cost, and abstention accuracy.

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

**Limits:** we wrote the documents and the questions ourselves. We did not tune any setting on these questions, but we chose the rule for ties after a first measurement; it changed the overall MRR by 0.001. We have not split them into development and test questions yet; that comes in Phase 13.

```powershell
cd backend
uv run python scripts/compare_search.py
uv run python scripts/compare_search.py --extra ../frontend/node_modules/next/dist/docs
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
- **Gemini gets the same evidence as before.** It reads 8 passages, and for no question did that evidence change. We do not know yet whether a better order gives better *answers*. That needs the real Gemini.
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

**Saving quota:** retrieval metrics run on all four setups with no LLM. The LLM-based metrics run first on A and the best setup, then on the rest if the budget allows. One full answering pass is about 50 × 3 = 150 LLM calls, before RAGAS.

**Being honest about a small dataset:** with 30 test questions and a score near 80%, the 95% margin is roughly **±14 points**. A 3-point gain would prove nothing. We will report the margin and compare setups question by question.

If hybrid search or reranking does **not** help, we report that. *"I measured it and it did not help on my data, so I removed it"* is an excellent interview answer.

## 6.5 Reproducible results

Each run saves its settings, dataset version, model names, Git commit and the result of every question. The dashboard reads only these saved runs. With no run, it shows "No results yet".
