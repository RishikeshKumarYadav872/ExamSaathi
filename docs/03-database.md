# 3. Database Design

Status: `users` and `refresh_tokens` (Phase 2) `documents` (Phase 3), `document_chunks` and `processing_jobs` (Phase 4) are built. Embeddings came in Phase 5, `conversations` and `messages` in Phase 6, `message_citations` in Phase 7, the words for keyword search in Phase 8, the source type of answers and citations in Phase 10, the three `study_…` tables in Phase 12, and `evaluation_runs` and `evaluation_results` in Phase 13. `conversation_documents` is still a plan.

## 3.1 ER diagram

```mermaid
erDiagram
    users ||--o{ refresh_tokens : has
    users ||--o{ documents : owns
    users ||--o{ conversations : owns
    documents ||--o{ document_chunks : "split into"
    documents ||--o{ processing_jobs : "processed by"
    conversations ||--o{ messages : contains
    conversations ||--o{ conversation_documents : selects
    documents ||--o{ conversation_documents : "selected in"
    messages ||--o{ message_citations : cites
    documents |o--o{ message_citations : "cited by"
    users ||--o{ study_materials : owns
    study_materials ||--o{ study_material_documents : "made from"
    documents ||--o{ study_material_documents : "used in"
    study_materials ||--o{ study_items : contains
    evaluation_runs ||--o{ evaluation_results : contains

    users {
        uuid id PK
        text email UK
        text password_hash
        text full_name
        text role
        boolean allow_web_search
        boolean is_active
        timestamptz created_at
    }
    refresh_tokens {
        uuid id PK
        uuid user_id FK
        text token_hash UK
        uuid family_id
        timestamptz expires_at
        timestamptz revoked_at
    }
    documents {
        uuid id PK
        uuid user_id FK
        text display_name
        text storage_key UK
        text sha256
        int size_bytes
        text mime_type
        int page_count
        int pages_with_text
        text status
        text error_code
        jsonb chapters
        timestamptz created_at
    }
    document_chunks {
        uuid id PK
        uuid document_id FK
        uuid user_id FK
        int page_number
        int chunk_index
        text content
        int token_count
        vector384 embedding
        text embedding_model
        text_array words
    }
    processing_jobs {
        uuid id PK
        uuid document_id FK
        text status
        int attempts
        text error_code
        timestamptz next_check_at
        timestamptz started_at
        timestamptz finished_at
    }
    conversations {
        uuid id PK
        uuid user_id FK
        text title
        timestamptz updated_at
    }
    conversation_documents {
        uuid conversation_id PK, FK
        uuid document_id PK, FK
    }
    messages {
        uuid id PK
        uuid conversation_id FK
        int position
        text role
        text content
        text understood_as
        text mode
        text source_type
        uuid web_answer_to FK
        text web_query
        text answer_status
        text model
        int input_tokens
        int output_tokens
        jsonb timings_ms
        timestamptz created_at
    }
    message_citations {
        uuid id PK
        uuid message_id FK
        int position
        text source_type
        uuid document_id FK
        text document_name
        int page_number
        text excerpt
        text url
        text title
    }
    study_materials {
        uuid id PK
        uuid user_id FK
        text kind
        text topic
        int first_page
        int last_page
        int question_count
        text status
        text error_code
        jsonb plan
        int steps_done
        int steps_total
        int attempts
        int failures
        timestamptz next_check_at
        text model
        int input_tokens
        int output_tokens
        timestamptz created_at
        timestamptz finished_at
    }
    study_material_documents {
        uuid material_id PK, FK
        uuid document_id PK, FK
        uuid user_id FK
        int position
    }
    study_items {
        uuid id PK
        uuid material_id FK
        int step
        int position
        int section
        jsonb content
    }
    evaluation_runs {
        uuid id PK
        text kind "search or answers"
        text method "only for answers"
        bool with_judge
        jsonb settings
        text git_commit
        jsonb summary
        text status
        text error_code
        int steps_done
        int steps_total
        int attempts
        int failures
        timestamptz next_check_at
        timestamptz created_at
        timestamptz finished_at
    }
    evaluation_results {
        uuid id PK
        uuid run_id FK
        text question_id
        jsonb scores
    }
```

I added seven tables to your list:

- `refresh_tokens`: makes logout and theft detection possible.
- `conversation_documents`: records which PDFs a chat uses.
- `message_citations`: citations as real rows we can validate. A citation points to a document or to a web page.
- `evaluation_results`: a score for each question, not just averages.
- `study_materials`, `study_material_documents` and `study_items`: one summary or quiz, the documents it was made from, and its facts or questions.

**Why one table for all kinds of study material, with `content` as JSON?** We always read a material as a whole and never search inside it. A flashcard and a comparison look very different, so normal columns would mean a table for each kind, or many empty columns. Pydantic checks the JSON when we write and when we read it. *Trade-off:* the database itself cannot check what is inside.

**Evaluation runs belong to nobody.** They contain only our sample questions, no data of students, so there is no `user_id`. The API lets only admins in. The questions stay in a file in Git, because that shows when each one was written; the tables keep only their IDs.

**Why is a material its own job?** A document can be processed again, so it has a history of jobs. A material is made once, so a second table would always have exactly one row for it.

## 3.2 Rules the database enforces

Code can have bugs. Database constraints still hold.

| Rule | How |
|---|---|
| No duplicate file **per user** | `UNIQUE (user_id, sha256)`. If it were global, an upload error would reveal that someone else has the same file |
| At most 50 documents per user, even with uploads at the same moment | The upload locks the user's row before it counts. A `CHECK` cannot count other rows |
| A chunk's owner always matches its document's owner | Composite foreign key `(document_id, user_id)` to `documents (id, user_id)` |
| No duplicate chunks after a retry | `UNIQUE (document_id, chunk_index)` |
| Only valid statuses | `CHECK` on `status`, `role`, `mode`, `answer_status`, `source_type` |
| Emails differ only by upper or lower case | `CHECK (email = lower(email))` plus `UNIQUE (email)` |
| A failed document always has a reason | `CHECK ((status = 'failed') = (error_code IS NOT NULL))` |
| A chunk fits the embedding model | `CHECK (token_count BETWEEN 1 AND 510)` |
| Pages are real | `CHECK (page_number >= 1)` |
| Citation types never mix | `CHECK`: document citations have a page and no URL; web citations have a URL and no page |
| A web answer never cites a document, or the reverse | Composite foreign key `(message_id, source_type)` to `messages (id, source_type)` |
| One web answer for each question, even after two clicks | `UNIQUE (web_answer_to)` |
| Messages keep their order, even with two questions at the same moment | `UNIQUE (conversation_id, position)`, and the chat row is locked while saving |
| Every answer has a status, and no question has one | `CHECK ((role = 'assistant') = (answer_status IS NOT NULL))` |
| Study material belongs to the same student as its documents | Composite foreign keys with `user_id` on both sides |
| Text from a deleted document cannot stay behind | The foreign key from `study_material_documents` has no `CASCADE`: deleting a document **fails** while material made from it exists. So the code has to delete that first |
| A repeated step cannot save its facts twice | `UNIQUE (material_id, step, position)` |
| Only comparisons have a topic, only questions have a number | `CHECK` on `kind` |
| A question that is measured twice counts once | `UNIQUE (run_id, question_id)` |
| **Students see only their own rows**, even if a query forgets the filter | Row-Level Security on every table (Phase 14): [Security 5.2](05-security.md) |
| One active job per document | Partial unique index where status is `pending` or `processing` |

**Why store `user_id` on chunks as well?** It repeats data, which normalisation usually avoids. But chunk search is our most frequent and most sensitive query, so filtering directly is faster and safer. The composite key stops the copies from disagreeing. This is *controlled denormalisation*.

**Why is the status on both `documents` and `processing_jobs`?** `documents` holds the current state, so the list needs no join. `processing_jobs` keeps the history: one row for each time processing was requested. Both change in the same transaction.

**Why `position` and not only `created_at`?** A question and its answer are saved in one transaction, and `now()` gives the same time for the whole transaction. The time cannot say which came first.

**A trap to avoid later.** `conversation_documents` will remember which PDFs a chat uses. If the only selected PDF is deleted, its row disappears, and "no rows" must not suddenly mean "all documents". Today the selection is sent with every question, so this cannot happen.

**Deadlocks.** Code that changes a job always locks its document first. If one transaction locked the job first and another the document first, each could wait for the other forever.

**What happens on delete?**

- User deleted: everything they own is deleted, including files.
- Document deleted: chunks and jobs are deleted. Old citations keep the name and page but their **excerpt is erased**, and the UI shows "source deleted". The document is locked first, so an answer that is being saved at that moment cannot leave a quote behind. Previous answers stay in the chat; the delete dialog says so.
- Document deleted: **its summaries, quizzes and comparisons are deleted too**, because they repeat its text. The dialog says this as well.

## 3.3 Indexes

An index is like the index of a book: faster to find, but it uses space and slows down writing.

| Index | For |
|---|---|
| B-tree `documents (user_id, created_at)` | "My documents, newest first" without sorting |
| B-tree `processing_jobs (next_check_at)`, unfinished jobs only | Finding lost jobs every minute. A partial index stays tiny |
| B-tree `study_materials (user_id, created_at)` | "My study material, newest first" |
| B-tree `study_materials (next_check_at)`, unfinished only | Finding interrupted material every minute |
| B-tree `study_material_documents (document_id, user_id)` | Deleting a document, and the material of one document |
| B-tree `evaluation_runs (next_check_at)`, unfinished only | Finding interrupted measurements every minute |
| B-tree `document_chunks (user_id, document_id)` | Every vector search: finds one student's chunks, which are then compared exactly |
| B-tree `conversations (user_id, updated_at)` | Chat list, last used first |
| Unique B-tree `messages (conversation_id, position)` | Opening a chat, in the right order |

### The filtered vector search problem

This is a strong interview topic.

HNSW finds nearest neighbours across **all users**, and the `user_id` filter runs afterwards. If a user owns 1% of chunks and the index returns 40 candidates, about 0.4 of them belong to that user. The search returns almost nothing even when good answers exist.

**What we do: exact search, without an approximate index.** PostgreSQL finds the student's chunks with the B-tree and compares all of them.

We measured this before deciding: 100,000 chunks in total, best 30 results, 100 questions, on a GitHub server with 2 processor cores.

| Student owns | Exact: time | Exact: found | HNSW: time | HNSW: found |
|---|---|---|---|---|
| 300 chunks | 0.2 ms | 100% | 58.7 ms | 83% |
| 3,000 chunks | 0.7 ms | 100% | 7.6 ms | 66% |
| 15,000 chunks | 5.8 ms | 100% | 1.8 ms | 63% |

"Time" is the median. "Found" means how many of the true best 30 were returned (recall). HNSW used pgvector's default settings. Without its repeated scanning, it returned on average **0.1 of 30** results to the student with 300 chunks: exactly the trap described above.

- HNSW is slower for small libraries. For large ones it saves 4 ms and loses a third of the results.
- It also needs 195 MB and makes saving slower.
- With HNSW present, PostgreSQL *chose* it for the largest student, so results would silently get worse as a library grows.

**Limits of this measurement:** the vectors are 1,500 real texts copied with small random changes, so many are almost equal, which makes it harder for HNSW. Its results can be improved with other settings, at the cost of time. Other computers give other times. Repeat it with `scripts/benchmark_vector_search.py`.

**When would we change this?** If one search had to cover several hundred thousand chunks, for example a library shared by a whole college.

**Vectors are stored inside the row** (`STORAGE PLAIN`). PostgreSQL normally moves big values to another place and has to fetch each one. Inside the row, the same search over 15,000 chunks took 5.8 ms instead of 25.7 ms.

*Interview line: "I expected to need a vector index. I measured it, and for searches limited to one user, exact search was both more accurate and fast enough."*

## 3.4 BM25 from PostgreSQL

Each chunk stores its words in an array, `words`, in order and with repetitions. The app splits the text, not PostgreSQL, so that "CS-204" and "C++" survive ([why](02-rag-pipeline.md)). BM25 needs four values, always for the selected documents only:

| Value | Source |
|---|---|
| How often a word is in a chunk | Its positions in `words` |
| Chunk length | `token_count` |
| Average length and number of chunks | Aggregate over the selected chunks |
| How many chunks contain the word | Counted from the matching chunks |

A word in 2 of 3,000 chunks scores far more than one in 2,000 of them. A very long chunk is penalised so that it does not win just by being long.

**No extra index.** We planned a GIN index on the words and measured it first: 100,000 chunks in total, 100 questions, on a GitHub server.

| Student owns | Without GIN: median | With GIN: median |
|---|---|---|
| 300 chunks | 10 ms | 10 ms |
| 3,000 chunks | 94 ms | 93 ms |
| 15,000 chunks | 539 ms | 527 ms |

The index finds matching chunks among *all* students, but the B-tree has already reduced the work to one student. What takes time is reading and counting the words of that student's chunks, and no index avoids that. It would only cost 29 MB and make saving slower.

**Limits of this measurement:** the texts are documentation of Python libraries, where the questions' words are very common. The slowest 5% of the questions needed more than 1.3 seconds with 15,000 chunks. If that becomes a problem, a separate table with one row per word and chunk would be faster, but much bigger. Repeat the test with `scripts/benchmark_keyword_search.py`.

**Old documents** do not have to be processed again: migration 0008 calculates the words from the stored text.

## 3.5 Changing the embedding model later

Vectors from different models **cannot be compared**. `embedding_model` is stored on each chunk so searches can check it. The PDFs are still stored, so switching is simple: a migration deletes the old chunks and gives every document a new job. Phase 5 did exactly this for documents from Phase 4. For many users we would instead fill a second column in the background, so that search never stops.

Source: [pgvector README](https://github.com/pgvector/pgvector)
