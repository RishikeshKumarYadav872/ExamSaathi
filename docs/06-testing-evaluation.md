# 6. Testing and Evaluation

Status: Phase 0 proposal. **There are no results yet.** Results will appear only after real runs.

**Testing** asks: does the code do what we wrote? It passes or fails.
**Evaluation** asks: how good are the answers? It gives a score.

## 6.1 Tests

| Level | What | Uses |
|---|---|---|
| Unit | Chunking, RRF, BM25, quote checks, decision rules | No network, very fast |
| Integration | API, database, ownership, upload-to-answer | Real PostgreSQL and Redis in Docker |
| Live | A few calls to real Gemini | Run by hand; costs quota |
| End-to-end | Register, upload, ask, click citation | Real browser, automatic in Phase 15; tried by hand for the first page |

**A fake LLM** returns prepared replies in normal tests. This keeps them free and repeatable, and lets us force bad behaviour, such as a fake citation, to prove our checks catch it.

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

### What exists today (Phase 7)

Two sets about six short documents that we wrote ourselves, in `backend/evaluation/`:

- **21 questions** (`questions.json`): two conflicts, one case where documents agree, three missing answers, two partial ones, three follow-up questions, invented facts that no model can know, and a page with an instruction for AI systems.
- **14 labelled statements** (`statements.json`): these test only the checking call. All quotes are real, but 8 of them do not support their statement.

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

**Saving quota:** retrieval metrics run on all four setups with no LLM. The LLM-based metrics run first on A and the best setup, then on the rest if the budget allows. One full answering pass is about 50 × 3 = 150 LLM calls, before RAGAS.

**Being honest about a small dataset:** with 30 test questions and a score near 80%, the 95% margin is roughly **±14 points**. A 3-point gain would prove nothing. We will report the margin and compare setups question by question.

If hybrid search or reranking does **not** help, we report that. *"I measured it and it did not help on my data, so I removed it"* is an excellent interview answer.

## 6.5 Reproducible results

Each run saves its settings, dataset version, model names, Git commit and the result of every question. The dashboard reads only these saved runs. With no run, it shows "No results yet".
