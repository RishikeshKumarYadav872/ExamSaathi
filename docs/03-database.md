# 3. Database Design

Status: `users` and `refresh_tokens` (Phase 2) `documents` (Phase 3), `document_chunks` and `processing_jobs` (Phase 4) are built. The embedding column comes in Phase 5 and the keyword search columns in Phase 8. Every other table here is still a plan and is added in the phase that first uses it, so its design can follow real needs.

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
        tsvector search_vector
        int lexeme_count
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
        text role
        text content
        text mode
        text source_type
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
        text source_title
        int page_number
        text excerpt
        text url
    }
    evaluation_runs {
        uuid id PK
        text config_name
        jsonb config
        text dataset_version
        text git_commit
        jsonb summary
        timestamptz created_at
    }
    evaluation_results {
        uuid id PK
        uuid run_id FK
        text question_id
        jsonb metrics
        jsonb output
    }
```

I added four tables to your list:

- `refresh_tokens`: makes logout and theft detection possible.
- `conversation_documents`: records which PDFs a chat uses.
- `message_citations`: citations as real rows we can validate.
- `evaluation_results`: a score for each question, not just averages.

Learning outputs (quizzes, flashcards) get their tables in Phase 12.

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
| One active job per document | Partial unique index where status is `pending` or `processing` |

**Why store `user_id` on chunks as well?** It repeats data, which normalisation usually avoids. But chunk search is our most frequent and most sensitive query, so filtering directly is faster and safer. The composite key stops the copies from disagreeing. This is *controlled denormalisation*.

**Why is the status on both `documents` and `processing_jobs`?** `documents` holds the current state, so the list needs no join. `processing_jobs` keeps the history: one row for each time processing was requested. Both change in the same transaction.

**Deadlocks.** Code that changes a job always locks its document first. If one transaction locked the job first and another the document first, each could wait for the other forever.

**What happens on delete?**

- User deleted: everything they own is deleted, including files.
- Document deleted: chunks and jobs are deleted. Old citations keep the name and page but their **excerpt is erased**, and the UI shows "source deleted". Previous answers stay in the chat; the delete dialog says so.

## 3.3 Indexes

An index is like the index of a book: faster to find, but it uses space and slows down writing.

| Index | For |
|---|---|
| B-tree `documents (user_id, created_at)` | "My documents, newest first" without sorting |
| B-tree `processing_jobs (next_check_at)`, unfinished jobs only | Finding lost jobs every minute. A partial index stays tiny |
| B-tree `document_chunks (user_id, document_id)` | Limiting search to selected documents |
| HNSW `document_chunks (embedding vector_cosine_ops)` | Fast approximate vector search |
| GIN `document_chunks (search_vector)` | Finding chunks that contain given words |
| B-tree `documents (user_id, created_at DESC)` | Document library |
| B-tree `conversations (user_id, updated_at DESC)` | Chat list |
| B-tree `messages (conversation_id, created_at)` | Opening a chat |

### The filtered vector search problem

This is a strong interview topic.

HNSW finds nearest neighbours across **all users**, and the `user_id` filter runs afterwards. If a user owns 1% of chunks and the index returns 40 candidates, about 0.4 of them belong to that user. The search returns almost nothing even when good answers exist.

What we do:

1. **Small scope: exact search.** A student with ten 300-chunk PDFs has only 3,000 chunks. PostgreSQL can use the B-tree and compare all of them, with **perfect recall**. The pgvector documentation recommends starting with an index on the filter column.
2. **Large scope: iterative scan.** pgvector keeps scanning until it has enough matches. Its documentation says to enable this on versions before 1.0, so we set it if the host runs 0.8.x.
3. **Test it.** An integration test gives one user few chunks among many and checks that all expected results return.

**HNSW or IVFFlat?** IVFFlat builds faster, but needs data before you create it. HNSW works from an empty table and usually gives a better balance of speed and accuracy, so it suits an app that starts empty.

**Do we need HNSW on day one?** Honestly, no: exact search is enough at this size. We add it in Phase 5, measure both, and keep it only if it helps.

## 3.4 BM25 from PostgreSQL

BM25 needs four values, and PostgreSQL can supply all of them for the selected documents only:

| Value | Source |
|---|---|
| How often a word is in a chunk | Word positions in `search_vector` |
| Chunk length | `lexeme_count` |
| Average length and number of chunks | Aggregate over the selected chunks |
| How many chunks contain the word | Count using the GIN index |

A word in 2 of 3,000 chunks scores far more than one in 2,000 of them. A very long chunk is penalised so that it does not win just by being long.

## 3.5 Changing the embedding model later

Vectors from different models **cannot be compared**. `embedding_model` is stored on each chunk so searches can check it. To switch: add a new column, re-embed in the background, then change the setting.

Source: [pgvector README](https://github.com/pgvector/pgvector)
