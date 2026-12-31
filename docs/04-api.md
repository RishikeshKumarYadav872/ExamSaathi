# 4. API Specification

Status: every endpoint here is built. FastAPI generates live documentation at `/docs` from the code. If they ever differ, the code wins and this file gets fixed.

The web page does not call the API directly. It calls its own address, `http://localhost:3000/api/v1/...`, and its server passes the request on. [Security 5.1](05-security.md) explains why.

Base path: `/api/v1`. **+** marks an endpoint that the first plan did not have.

## 4.1 Authentication

| Method and path | Purpose | Success |
|---|---|---|
| `POST /auth/register` | Create an account | 201 |
| `POST /auth/login` | Return access token, set refresh cookie | 200 |
| `POST /auth/refresh` | Exchange the refresh cookie for new tokens | 200 |
| `POST /auth/logout` **+** | Revoke the refresh token | 204 |
| `POST /auth/password` **+** | Change the password; ends all other logins | 200 |
| `POST /auth/delete-account` **+** | Delete the account and everything in it. Needs the password | 204 |
| `GET /users/me` **+** | View profile | 200 |
| `PATCH /users/me` **+** | Change name or web search preference | 200 |

**Try it:** open `/docs`, call register and login, then paste the `access_token` into **Authorize**.

- Registration does not log you in. Call login next.
- Unknown fields are rejected with 422, so sending `"role": "admin"` never does anything silently.
- `register` and `password` refuse easy passwords with `PASSWORD_TOO_EASY` (422). A wrong current password, also for `delete-account`, is `WRONG_PASSWORD` (403), not 401, because the login itself is still fine.
- `refresh` and `logout` use the cookie, so they also check which website the request came from.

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
| `GET /documents/{id}/chunks` **+** | See the extracted text, piece by piece, with page numbers | 200 |

**Why one file per request?** If one of five files is bad, the other four still succeed, and each gets its own progress and error.

**Why 202 and not 201?** 202 means "accepted, work not finished", which is exactly the case.

After an upload, ask for the document again until `status` is `completed` or `failed`. If it failed, `error_message` tells the student why:

| `error_code` | Meaning |
|---|---|
| `NO_TEXT_FOUND` | Probably a scanned PDF |
| `TOO_MUCH_TEXT` | More than 5 million characters |
| `PDF_UNREADABLE`, `PDF_PASSWORD_PROTECTED` | The file cannot be opened |
| `PROCESSING_FAILED` | Our problem; use `retry` |

Upload itself can fail with:

| Upload error | Status | Meaning |
|---|---|---|
| `REQUEST_TOO_LARGE`, `FILE_TOO_LARGE` | 413 | Over the size limit (25 MB) |
| `NOT_A_PDF` | 415 | The content is not a PDF, whatever its name says |
| `FILE_MISSING`, `FILE_EMPTY`, `PDF_UNREADABLE`, `PDF_PASSWORD_PROTECTED`, `TOO_MANY_PAGES` | 422 | We cannot use this file |
| `DUPLICATE_DOCUMENT` | 409 | You already have it; `details.document_id` says which one |
| `DOCUMENT_LIMIT_REACHED` | 409 | You already have 50 documents |

### Search **+**

`POST /search` finds the passages that fit a question best, by meaning and by exact words, and lets a second model improve the order. It writes no answer; that is `POST /chat`.

```json
{ "question": "How do I avoid duplicate data?", "document_ids": ["uuid"], "limit": 10 }
```

- Leave out `document_ids` to search all your documents.
- Each result has the document, page, text and `similarity`. The best result comes first, but `similarity` is only about meaning, so the results are not sorted by it.
- A selected document that is not processed gives 409 `DOCUMENT_NOT_READY`. Otherwise "nothing found" could really mean "we did not look there".
- **Why POST for reading?** With GET the question would be in the address, and addresses end up in logs and browser history.

## 4.3 Chat

| Method and path | Purpose | Success |
|---|---|---|
| `POST /chat` | Ask a question | 200 |
| `GET /conversations` | List, last used first | 200 |
| `GET /conversations/{id}` | One chat with all its messages | 200 |
| `PATCH /conversations/{id}` **+** | Rename | 200 |
| `DELETE /conversations/{id}` | Delete | 204 |
| `POST /chat/{answer_id}/web-search` **+** | The student allows a web search for this question | 200 |

Request:

```json
{
  "question": "What is normalization?",
  "conversation_id": "uuid",
  "document_ids": ["uuid"],
  "mode": "document_only"
}
```

- Only `question` is required. Without `conversation_id`, a new chat starts, and the question becomes its title.
- Without `document_ids`, all your documents are used.
- `mode` is `document_only` (the default) or `document_web`. **`POST /chat` never searches the web**, in no mode.

The reply has the `conversation`, the saved `question` and the saved `answer`:

```json
{
  "content": "Too many indexes make writing slower. [1]",
  "answer_status": "answered",
  "citations": [
    {
      "position": 1,
      "document_id": "uuid",
      "document_name": "dbms-notes.pdf",
      "page_number": 3,
      "excerpt": "Too many indexes therefore make writing slower"
    }
  ]
}
```

| `answer_status` | Meaning |
|---|---|
| `answered` | Every part of the question has a supported statement |
| `partial` | Only some parts. The answer names the missing ones |
| `conflict` | The documents disagree. Both versions are shown |
| `not_found` | Nothing supported. No citations |

- Each statement is one line, and **only the numbers at the end of a line** are citations. `[1]` in the middle can be code, such as `a[1]`.
- After a document is deleted, `document_id` and `excerpt` are `null`.
- In a chat, "and its disadvantages?" works. `question.understood_as` shows the full question that we searched for, so the student can notice a misunderstanding. The last three questions and answers are used for this, and **only** for this.

| Error | Status | Meaning |
|---|---|---|
| `NO_DOCUMENTS` | 409 | Nothing to search yet. "Answer not found" would suggest that we looked |
| `DOCUMENT_NOT_READY` | 409 | A selected document is not processed |
| `CONVERSATION_FULL` | 409 | The chat has 200 messages. Start a new one |
| `ANSWER_UNAVAILABLE` | 503 | Gemini did not give a usable answer, or its limit is reached (the message says which). Then `details.retry_at` says when to try again, if Google told us. Nothing was saved |
| `ANSWERS_NOT_CONFIGURED` | 503 | The server has no Gemini key |
| `TOO_BUSY` | 503 | 60 answers are being written right now. Nothing was saved |
| `TOO_MANY_REQUESTS` | 429 | More than 10 questions in a minute, or 200 in a day |

### Web search

In the mode `document_web`, the reply of `POST /chat` has a field `web_search`:

| Value | Meaning |
|---|---|
| `no` | The documents have an answer, or the mode is `document_only` |
| `ask` | Ask the student. After a yes, send `{"permission": true}` to `POST /chat/{answer_id}/web-search` |
| `allowed` | The student's setting `allow_web_search` is on. Send `{}` |

The result is a new message with `source_type: "web"`. `web_answer_to` names the answer it belongs to, and `web_query` is exactly what the search service received. Asking twice returns the same message and costs nothing.

| Error | Status | Meaning |
|---|---|---|
| `WEB_SEARCH_OFF` | 403 | The question was asked in Document Only mode |
| `WEB_PERMISSION_REQUIRED` | 403 | No permission, and the setting is off |
| `WEB_SEARCH_NOT_NEEDED` | 409 | The documents already have an answer |
| `WEB_SEARCH_NOT_CONFIGURED` | 503 | The server has no key for the search service |
| `WEB_SEARCH_UNAVAILABLE` | 503 | The search did not work. This is not "nothing found" |

### Live progress

An answer takes several seconds. A client that sends the header `Accept: text/event-stream` gets the progress as Server-Sent Events from `POST /chat` and `POST /chat/{answer_id}/web-search`. Without it, the reply is normal JSON, which is easier for scripts and tests.

| Event | Data | Meaning |
|---|---|---|
| `status` | `{"stage": "writing", "reading": ["os.pdf"]}` | What happens now: `understanding`, `searching`, `writing`, `checking` or `saving`. `reading` has the names of the documents or websites, only for `writing` |
| `done` | The same JSON as the normal reply | Always the last event |
| `error` | The same shape as every error | Failed after the start. Nothing was saved |

- **There is no event with unchecked text.** The check needs the whole answer ([why](02-rag-pipeline.md)).
- Everything that can be checked first is checked **before** the stream starts. So a wrong request still gets a normal error with its status code.
- If there is nothing to wait for, such as a web answer that exists already, the reply is normal JSON. A client must look at the `Content-Type`.
- **Stop:** the client closes the connection. The server does no further step and saves nothing.
- `Cache-Control: no-transform` keeps servers in between from compressing the stream, because they would hold it back for that.

**Why SSE and not WebSockets?** Data flows only from server to browser. SSE is normal HTTP and simpler. The browser's built-in `EventSource` supports only GET, so we read the stream with `fetch`, which also gives us the Stop button through `AbortController`.

## 4.4 Learning

| Method and path | Purpose |
|---|---|
| `POST /learning/summary` | `style`: `overview`, `chapters` or `notes` |
| `POST /learning/quiz` | `type`: `multiple_choice`, `short_answer` or `important_questions`; `count` up to 15 |
| `POST /learning/flashcards` | `count` up to 30 |
| `POST /learning/compare` **+** | 2 to 4 `document_ids` and a `topic` |
| `GET /learning` **+** | Your material, newest first; `document_id` filters |
| `GET /learning/{id}` **+** | Status, progress and content |
| `POST /learning/{id}/retry` **+** | Continue failed material where it stopped |
| `DELETE /learning/{id}` **+** | Delete it, or stop making it |
| `GET /documents/{id}/chapters` **+** | The chapters found in a document, to choose pages |

```json
{ "document_id": "uuid", "type": "multiple_choice", "count": 10, "first_page": 12, "last_page": 30 }
```

- The `POST` requests return **202**, because a long PDF needs many calls to Gemini. Ask `GET /learning/{id}` until `status` is `completed` or `failed`. `steps_done` and `steps_total` show the progress.
- Leave out both pages to use the whole document.
- **`count` is a maximum.** Questions that fail the checks are left out, and we do not fill the gap with weak ones.
- Every fact has `sources` with document, page and exact quote.
- Content appears only when everything is finished, because the last step of a summary can still remove facts.
- **Why polling and not Server-Sent Events as in the chat?** It takes minutes, and the student can leave the page. A question every few seconds survives that, and a lost connection too.

| Error | Status | Meaning |
|---|---|---|
| `DOCUMENT_NOT_READY` | 409 | A document is not processed |
| `TOO_MANY_RUNNING` | 409 | Three are being made already |
| `MATERIAL_LIMIT_REACHED` | 409 | You have 200 materials |
| `MATERIAL_NOT_FAILED` | 409 | Only failed material can be tried again |
| `NO_TEXT_ON_PAGES` | 422 | We cannot read any text on these pages |
| `TOO_LONG` | 422 | Too much text for one summary. The message says how much is possible |
| `ANSWERS_NOT_CONFIGURED` | 503 | The server has no Gemini key |
| `TOO_MANY_REQUESTS` | 429 | More than 5 in a minute, or 20 in a day |

If the work itself fails, `error_code` says why, and `error_message` says it in words for the student:

| `error_code` | Meaning |
|---|---|
| `MODEL_UNAVAILABLE` | Gemini was busy, or at its limit, four times in a row |
| `NOTHING_SUPPORTED` | Nothing passed the checks |
| `STUDY_FAILED` | Our problem |

If the free calls are used up, the `status` stays `pending`, and `continues_at` says when the work goes on by itself.

## 4.5 Evaluation (admin only)

| Method and path | Purpose |
|---|---|
| `POST /evaluation/run` | Start a run in the background, 202 |
| `GET /evaluation/results` | The newest runs with their summaries |
| `GET /evaluation/results/{run_id}` **+** | Also the result for each question |
| `POST /evaluation/results/{run_id}/continue` **+** | Continue a run that stopped, for example at the free limit |

```json
{ "kind": "answers", "method": "hybrid+", "judge": true }
```

- `kind: "search"` compares all four methods and is free. `kind: "answers"` lets Gemini answer all questions with one method (`vector`, `keywords`, `hybrid` or `hybrid+`). `judge` adds the RAGAS grades.
- **`null` means "not measured"**, never zero.
- A normal user gets 403 for all four. There is no endpoint to become an admin: that needs a command on the server.

| Error | Status | Meaning |
|---|---|---|
| `EVALUATION_RUNNING` | 409 | Only one at a time, because two would slow each other down and falsify the times |
| `NOT_INTERRUPTED` | 409 | It is finished already |
| `EVALUATION_NOT_FOUND` | 404 | No such run |
| `ANSWERS_NOT_CONFIGURED` | 503 | The server has no Gemini key |

If a run stops, `error_code` is `MODEL_UNAVAILABLE` (busy, or the daily limit), `SETTINGS_CHANGED` (the rest would not fit the first part) or `EVALUATION_FAILED` (our problem).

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
    "code": "FILE_TOO_LARGE",
    "message": "The largest allowed file is 25 MB.",
    "request_id": "01J..."
  }
}
```

Some errors also have `details`, with values the frontend can use.

| Status | When |
|---|---|
| 401 | Missing, invalid or expired token |
| 403 | Logged in, but not an admin; a cookie request from another website; or a web search without permission |
| 404 | Not found **or owned by someone else** |
| 409 | Duplicate document or email, document limit reached, or document not ready |
| 413 / 415 | Too large / not a PDF |
| 422 | Invalid input |
| 429 | Too many requests, with `Retry-After`. Besides the limits of single endpoints, 600 a minute for everything |
| 503 | A service we depend on is unavailable, or too many students want an answer at this moment (`TOO_BUSY`) |

**Why 404 for another user's document?** 403 would confirm that the ID exists. `request_id` lets us find the full error in the logs without showing internals to the user.

"Answer not found" is **not** an error: it is a normal 200 with `answer_status: "not_found"`.
