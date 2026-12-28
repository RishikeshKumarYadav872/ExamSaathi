# 4. API Specification

Status: Phase 0 proposal. FastAPI will generate live documentation at `/docs` from the code. If they ever differ, the code wins and this file gets fixed.

Base path: `/api/v1`. **+** marks an endpoint I added to your list.

## 4.1 Authentication

| Method and path | Purpose | Success |
|---|---|---|
| `POST /auth/register` | Create an account | 201 |
| `POST /auth/login` | Return access token, set refresh cookie | 200 |
| `POST /auth/refresh` | Exchange the refresh cookie for new tokens | 200 |
| `POST /auth/logout` **+** | Revoke the refresh token | 204 |
| `GET /users/me` **+** | View profile | 200 |
| `PATCH /users/me` **+** | Change name or web search preference | 200 |

## 4.2 Documents

| Method and path | Purpose | Success |
|---|---|---|
| `POST /documents/upload` | Upload **one** file; the UI sends several in parallel | 202 |
| `GET /documents` | List, with paging and status filter | 200 |
| `GET /documents/{id}` | Details, including processing status | 200 |
| `PATCH /documents/{id}` **+** | Rename | 200 |
| `DELETE /documents/{id}` | Delete file, chunks and record | 204 |
| `GET /documents/{id}/file` **+** | PDF for the viewer | 200 / 206 |
| `POST /documents/{id}/retry` **+** | Process a failed document again | 202 |

**Why one file per request?** If one of five files is bad, the other four still succeed, and each gets its own progress and error.

**Why 202 and not 201?** 202 means "accepted, work not finished", which is exactly the case.

## 4.3 Chat

| Method and path | Purpose | Success |
|---|---|---|
| `POST /chat` | Ask a question; reply is an SSE stream | 200 |
| `POST /chat/{message_id}/web-search` **+** | User gives permission for this question | 200, SSE |
| `POST /conversations` **+** | Create a conversation | 201 |
| `GET /conversations` | List | 200 |
| `GET /conversations/{id}` | Messages and citations | 200 |
| `PATCH /conversations/{id}` **+** | Rename or change selected documents | 200 |
| `DELETE /conversations/{id}` | Delete | 204 |

Request:

```json
{
  "conversation_id": "uuid or null",
  "question": "What is normalization?",
  "document_ids": ["uuid"],
  "mode": "document_only"
}
```

`mode` is `document_only` (default) or `document_web`.

### Stream events

| Event | Data | Meaning |
|---|---|---|
| `status` | `{"stage": "retrieving"}` | Progress |
| `delta` | `{"text": "..."}` | A piece of the **already verified** answer |
| `citation` | document, page, excerpt | One source |
| `web_permission_required` | `{"message_id": "..."}` | Show the permission question |
| `done` | message ID, `answer_status`, `source_type` | Finished |
| `error` | code, safe message | Failed |

**Why SSE and not WebSockets?** Data flows only from server to browser. SSE is normal HTTP and simpler. The browser's built-in `EventSource` supports only GET, so we read the stream with `fetch`, which also gives us the Stop button through `AbortController`.

## 4.4 Learning (Phase 12)

| Method and path | Purpose |
|---|---|
| `POST /learning/summary` | Whole document, chapter, or revision notes |
| `POST /learning/quiz` | MCQ or short-answer questions |
| `POST /learning/flashcards` | Flashcards |
| `POST /learning/compare` **+** | Compare documents |
| `GET /learning/{id}` **+** | Status and result |

These return 202, because a long PDF needs many LLM calls.

## 4.5 Evaluation (admin only)

| Method and path | Purpose |
|---|---|
| `POST /evaluation/run` | Start a run in the background, 202 |
| `GET /evaluation/results` | Compare runs |
| `GET /evaluation/results/{run_id}` **+** | Result for each question |

## 4.6 Health

| Path | Checks | Used for |
|---|---|---|
| `GET /health` | The process is running | Restart if it fails |
| `GET /ready` | Database, Redis and models are ready | Send traffic only if it passes |

They are separate on purpose. If `/health` checked the database, a short database problem would restart every healthy API server and make things worse.

## 4.7 Errors

Every error has the same shape:

```json
{
  "error": {
    "code": "DOCUMENT_TOO_LARGE",
    "message": "The file is larger than the allowed size.",
    "request_id": "01J..."
  }
}
```

| Status | When |
|---|---|
| 401 | Missing, invalid or expired token |
| 403 | Logged in, but not an admin |
| 404 | Not found **or owned by someone else** |
| 409 | Duplicate document or email |
| 413 / 415 | Too large / not a PDF |
| 422 | Invalid input |
| 429 | Too many requests, with `Retry-After` |
| 503 | AI service unavailable |

**Why 404 for another user's document?** 403 would confirm that the ID exists. `request_id` lets us find the full error in the logs without showing internals to the user.

"Answer not found" is **not** an error: it is a normal 200 with `answer_status: "not_found"`.
