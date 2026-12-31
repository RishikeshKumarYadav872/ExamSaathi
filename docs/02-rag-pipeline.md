# 2. RAG Pipeline

Status: everything on this page is built, unless it says otherwise. The numbers, such as 350 tokens or the best 8 passages, are settings.

## 2.1 PDF ingestion

```mermaid
flowchart TD
    A["Upload PDF"] --> B{"Valid?<br/>size, type, opens as PDF"}
    B -->|No| B1["Reject with clear error"]
    B -->|Yes| C{"Same file already<br/>uploaded by this user?"}
    C -->|Yes| C1["409: return existing document"]
    C -->|No| D["Save file, create document<br/>and job as pending"]
    D --> E["Queue job, reply 202"]
    E --> F["Worker: status processing"]
    F --> G["Extract text page by page"]
    G --> H{"Enough text found?"}
    H -->|No| H1["failed: looks like a scanned PDF"]
    H -->|Yes| I["Clean text"]
    I --> J["Split each page into chunks"]
    J --> K["Create embeddings in batches"]
    K --> L["One transaction: delete old chunks,<br/>insert new chunks, mark completed"]
    F -.->|"temporary error"| M["Retry with growing delay"]
    M -.-> F
    M -.->|"retries used up"| N["failed"]
```

### Decisions to understand

**Chunks never cross a page.** Each chunk then has exactly one page number, so its citation is always exact.
*Trade-off:* a sentence that continues on the next page is cut in two. So if a passage that was found ends or begins in the middle of a sentence, **Gemini also gets the passage with the other half** (`page_breaks.py`), and is asked for one quote from each. The answer then has two citations, each with its own exact page. We notice a cut when the page has no full stop at the end and the next page begins with a small letter. A second half that begins with a name or a number is therefore missed ([measured](06-testing-evaluation.md#sentences-that-continue-on-the-next-page)).

**Chunk size: about 350 tokens, with 60 overlapping.** The embedding model ignores everything after 512 tokens, so a bigger chunk would be *silently* cut. We count with the model's own tokenizer, not characters. Its file is kept in the project at a fixed version, so a build never depends on a download.

- Too small: the chunk loses its meaning.
- Too big: one vector must represent many topics, and search gets worse.

**What is an embedding?** A list of 384 numbers describing the meaning of a text. Texts with similar meaning have nearby numbers, so "car" can match "vehicle".

**BGE needs a prefix on questions only:** `Represent this sentence for searching relevant passages: `. Chunks do not get it. Forgetting this can lower quality without any error, so it gets a test.

**A high similarity is not proof.** This model gives even unrelated texts a similarity of about 0.4 to 0.5, and search always returns *something*. So similarity is good for ordering results, but not for deciding "the answer is here". That needs the evidence checks in [2.3](#23-evidence-verification).

**Embedding is slow, so the worker reports that it is alive.** One processor core handles about 4 chunks per second, so a book with 1,000 chunks can take minutes. After every 64 chunks the worker moves `next_check_at` forward. Then the timer does not think it is dead, and if the student has deleted the document, the worker stops early.

**Safe retries (idempotency).** Celery may run the same job twice, for example after a crash. Deleting and inserting in *one transaction*, plus a unique `(document_id, chunk_index)`, means a repeated job gives the same result and not duplicates.

**Three things can still go wrong with "run it twice":**

| Problem | Solution |
|---|---|
| A slow worker finishes *after* another one took over | Each start gets an attempt number. Only the newest attempt may save (this is called a *fencing token*) |
| A PDF kills the worker every time, so the job returns forever | The attempt is counted *before* the work. After 3 attempts we give up |
| The student deletes the document during the work | The result is thrown away |

**Lost jobs.** The database is the truth about what must be done; Redis only makes it start quickly. Every job has a time, `next_check_at`, by which it should have moved on. A timer looks every minute for jobs past that time and queues them again. This one rule covers Redis being down, a lost message, a dead worker, and the waiting time between retries (1 minute, then 5).

**Which errors are retried?** Only problems that can go away, such as a lost connection. A scanned or damaged PDF fails at once with a clear reason, because trying again changes nothing.

### Cleaning the text

A PDF stores letters at positions, not sentences.

| Problem | What we do |
|---|---|
| "exam-" at a line end, "ple" on the next | Join to "example". "well-known" keeps its hyphen if the document writes it that way elsewhere |
| One symbol for "fi", as in "deﬁnition" | Replace with two letters, or search would miss the word |
| `x²` | Keep it. The usual clean-up (NFKC) would make it `x2`, a different formula |
| Same header on more than half of the pages | Keep it once, because on slides it is often the topic |
| Page numbers | Remove, but only if the line is nothing except a page number |

**When unsure, keep the line.** My first version also removed "Question 3" style lines, because their number grows with the page. A test caught it. Some clutter is better than losing a student's notes.

**Not supported at first:** scanned PDFs (these need OCR), tables, formulas and images. We detect empty text and tell the user, instead of pretending it worked. If only some pages are pictures, the document completes, and `pages_with_text` shows how many pages we could read.

## 2.2 Question answering

```mermaid
flowchart TD
    Q["User question"] --> A["Check ownership of<br/>conversation and documents"]
    A --> B["Query processing<br/>standalone question + required parts"]
    B --> V["Vector search<br/>top 30"]
    B --> K["BM25 search<br/>top 30"]
    V --> F["RRF fusion"]
    K --> F
    F --> R["Reranking<br/>cross-encoder helps to order the top 10"]
    R --> C["Best 8 passages"]
    C --> L["LLM returns claims,<br/>each with chunk ID and quote"]
    L --> G2["Gate 2: code checks<br/>IDs and quotes"]
    G2 --> G3["Gate 3: separate call<br/>does evidence support claim?"]
    G3 --> D{"Decision"}
    D --> OK["Answered / Partial / Conflict<br/>with citations"]
    D --> NF["Not found"]
    OK --> S["Save, then send to user"]
    NF --> S
```

### The same, seen from Gemini: three calls

```mermaid
flowchart LR
    Q["Question"] --> U["Call 1: understand<br/>full question + parts"]
    U --> V["Vector + keyword search,<br/>then reranking:<br/>best 8 passages"]
    V --> W["Call 2: write<br/>statements with quotes"]
    W --> C{"Code: is the quote<br/>really there?"}
    C -->|No| X["Statement removed"]
    C -->|Yes| K["Call 3: check<br/>support, parts, conflicts"]
    K --> D["Code decides:<br/>answered, partial,<br/>conflict or not found"]
    D --> S["Save answer and citations"]
```

- **The model fills in forms; our code decides.** Gemini never writes the final result, a page number or the "not found" message.
- **The parts are listed before the search.** So the model cannot quietly drop a part because the documents say nothing about it.
- **Quotes are compared by code.** Only spaces, line breaks, capital letters and the shape of quotes and dashes may differ. "5 percent" is not a quote of "2.5 percent".
- **The student sees our text, not the model's copy.** We use the model's quote only to find the place.
- **A conflict needs a real quote too.** If the writer hid the other version, our code adds it with its source.
- **Gemini has to compare the passages with each other.** The first test with the real Gemini showed why: when the answer already said "three hours in 2025" and "two hours in 2026", it saw two correct statements and no conflict, so the student got no warning. The rule now says that two supported statements can still disagree.
- **"Not found" and "not checked" are different.** A timeout, a cut-off reply or a broken form, even in the last check, is an error. An unchecked answer is never shown.
- **Rules and data are separate.** The rules never contain text from a PDF. Everything else is sent as JSON, so a passage cannot end its own field and pretend to be a rule.
- **Google is asked not to keep the request** (`store: false`). The rules of the [free tier](01-architecture.md) still apply.
- **No database connection waits for Gemini.** 15 waiting students would block everybody.

**What it costs:** three calls for each question. With the real Gemini that is about 2,500 tokens in and 270 out, $0.0014 in the paid tier, and usually 3 to 12 seconds ([results](06-testing-evaluation.md#results-for-answers)).

**Known weak spots**

- The third call can be wrong, and it uses the same model as the second one, so both can make the same mistake.
- A quote needs at least 8 letters or digits. A very short table cell alone cannot prove a statement.
- "Not found in your documents" and "Your documents do not agree" are always in English.

### Each step in simple words

| Step | What it does | Why |
|---|---|---|
| **Query processing** | Turns "what about its disadvantages?" into "What are the disadvantages of TCP?" and lists what a full answer needs | Search has no memory of the chat |
| **Vector search** | Finds similar *meaning* | Handles different wording |
| **BM25** | Finds matching *words*; rare words count more | Handles exact terms such as "RFC 793" |
| **RRF** | Merges the two lists | See below |
| **Reranking** | Reads the question and chunk *together* and scores them again | Better with other wording, but slow, so it runs only on the top 10 |

**Why RRF and not adding the scores?** Vector scores and BM25 scores use different scales, like adding marks out of 10 to marks out of 500. RRF uses only the *position* in each list:

`score = sum of 1 / (60 + position)`

Position 1 in one list and position 3 in the other gives `1/61 + 1/63 = 0.0323`. Chunks that both methods like rise to the top.

**Ties are common:** first and third gives exactly as much as third and first. Then the order of the vector search decides, because alone it was the better method.

**What counts as a word?** Questions and documents go through the same code, [words.py](../backend/app/ingestion/words.py):

- "CS-204", "CS204" and "cs 204" become the same two words, `cs` and `204`. "C++", "C#" and "4.2" stay whole.
- Plural endings are removed, so "queries" finds "query".
- Words such as "what" and "the" are ignored. They are rare in lecture notes, so BM25 would think they are important.

We do not use PostgreSQL's own word splitter. It reads "CS-204" as `cs` and the negative number `-204`, and "TCP/IP" as a file path.

**The weakness of RRF:** it does not know *how good* a position is. If the only shared word is "data", the first keyword result is almost worthless, but it counts as much as a perfect match. So combining helps with codes and hurts with reworded questions ([measured in 6.4](06-testing-evaluation.md)). Reranking repairs most of that, because it reads the text again.

**Bi-encoder and cross-encoder.** The embedding model reads the question and chunk *separately*, so chunk vectors can be prepared in advance: fast. The cross-encoder reads both together: accurate, but nothing can be prepared. That is why we retrieve with one and rerank with the other. It costs about 0.6 seconds for each question.

**The reranker does not decide alone.** It learned from web searches and is weak at codes. For the question "E61" it often preferred pages about *other* error codes, because it does not see that "E61" and "E-61" are the same. It pushed the right page out of the best 8 for 5 of 40 codes. So we combine two orders with RRF again: the order of the search and the order of the reranker. A passage must look good to both. With that, no code was lost ([measured in 6.4](06-testing-evaluation.md)).

*In short: "The standard recipe lets the reranker decide. I tested it with exact codes, saw it lose the right page, and combined both orders instead."*

### Chat history is never evidence

History is used **only** to rewrite the question. Web-sourced answers are always left out, in both modes. Otherwise a web fact from message 3 could quietly appear in an answer "from your documents" at message 5. *Trade-off:* a follow-up question cannot refer to something that only a web answer mentioned.

## 2.3 Evidence verification

Asking an LLM "are you confident?" is not reliable, and neither is one similarity cut-off. We combine separate signals:

| Signal | Who checks | How |
|---|---|---|
| **Relevance** | **Not built** | The plan was Gate 1: stop if the reranker's best score is very low. We measured it, and no limit works (see below) |
| **Real source** | Plain code | The chunk ID must be one we retrieved |
| **Real quote** | Plain code | The quote must exist in that chunk, after normalising spaces and hyphens |
| **Support** | Separate LLM call | Sees each claim with its quotes and their passages, and answers: supported, partly, contradicted or not supported |
| **Coverage** | Code | Compares supported claims with the required parts, listed **before** the model saw any evidence |
| **Agreement** | The same separate call, then code | Names a passage that gives a different answer. Code checks its quote |

**Why there is no Gate 1.** A minimum score only works if answerable and unanswerable questions get different scores. They do not: "Who teaches CS-999?" has no answer in our documents and gets a high score, while "How can I complain about a grade that seems unfair?" has one and gets a very low score. Any limit would hide real answers or stop almost nothing ([numbers in 6.4](06-testing-evaluation.md)). So a question without an answer still costs Gemini calls, and Gates 2 and 3 decide.

Claims that fail are **removed**. Page numbers and document names always come from our database, never from the LLM, so it cannot invent them.

| Situation | Result |
|---|---|
| Every required part has a supported claim | `answered` |
| Some parts are supported | `partial`: says what the documents do and do not establish |
| Relevant sources disagree | `conflict`: shows both, cites both |
| No supported claims | `not_found`: fixed message |

**Honest limit:** the support check is still an LLM and can be wrong. It reduces mistakes; it does not prove truth. The UI therefore says "Supported by your documents", not "Verified". `backend/evaluation/statements.json` has 14 hand-labelled statements to measure this check alone. Comparing it with a small local NLI model (a model trained only to judge "does A follow from B?") is **not done yet**: it needs another model download. The real Gemini judged all 14 correctly, so this set is too easy to show a difference.

### Important trade-off: check first, then stream

Real token-by-token streaming would show text *before* we checked it. Strict grounding is the main promise, so we:

1. Stream progress straight away: "Searching your documents", "Reading os.pdf", "Checking that the sources really say this".
2. Generate and verify on the server.
3. Send the verified answer in one piece. Letting it appear word by word would look nicer, but it would be a fake effect: the text is complete already.

The first words appear later, but the student never sees a claim that is then taken back.
*In short: "I accepted a slower first word because showing an unsupported claim breaks the product's main promise."*

## 2.4 Document Only mode: when to say "not found"

```mermaid
flowchart TD
    A["Question in Document Only mode"] --> B{"Any processed<br/>documents selected?"}
    B -->|No| B1["Ask user to upload or select one"]
    B -->|Yes| C["Hybrid retrieval and reranking"]
    C --> E["LLM drafts claims from chunks only"]
    E --> F["Remove claims with fake IDs,<br/>fake quotes or no support"]
    F --> G{"Any claims left?"}
    G -->|No| NF["Fixed not-found message"]
    G -->|Yes| H{"Do sources conflict?"}
    H -->|Yes| CF["Conflict: show and cite both"]
    H -->|No| I{"All required parts covered?"}
    I -->|Yes| OK["Answer with citations"]
    I -->|No| PA["Partial: what is and is not established"]
```

The message is a constant in code, so its wording never changes:

> Answer not found in your uploaded documents. Try uploading a relevant document or enabling Web Search mode.

If Gemini is down we show a **service error**, never "not found". "I could not check" and "it is not there" are different facts.

## 2.5 Document + Web Search mode

```mermaid
flowchart TD
    A["Question in Document + Web mode"] --> B["Run the full document pipeline"]
    B --> C{"Evidence sufficient?"}
    C -->|Yes| D["Answer from PDFs only<br/>label: From your documents"]
    C -->|"No or partial"| E["Show document result first:<br/>not-found message or partial answer"]
    E --> F{"Permission?"}
    F -->|"Setting is on"| H["Search the web"]
    F -->|"Not yet given"| G["Ask: search the web?"]
    G -->|No| X["Stop"]
    G -->|Yes| H
    H --> I{"Usable results?"}
    I -->|No| J["No reliable web answer found"]
    I -->|Yes| K["Generate from web text only"]
    K --> L["Same verification gates"]
    L --> M["Separate message<br/>label: Web-Sourced, with links"]
```

When the documents contain nothing useful, the student first sees "Answer not found in your uploaded documents." and only then the web question.

How we guarantee the two never mix:

- **Permission is checked on the server.** The search refuses to run unless the question was asked in the `document_web` mode, the documents gave no full answer, *and* the student gave permission. Hiding a button is not security.
- **Two requests, not one.** `POST /chat` cannot search the web at all, in any mode. The search is a second request, so the student always sees the result from the documents first, and a broken web search never costs them that result.
- **Separate messages.** Web answers are a different message with a different `source_type`, and the prompt for one never contains text from the other.
- **Database rule.** A document citation must have a page; a web citation must have a URL. A citation must also have the same type as its message.
- **Web pages are untrusted**, the same as PDFs. The same code checks every quote, and the same second call checks the support.

### How we keep PDF text away from the search service

"Only the question is sent" is harder than it sounds. For a follow-up question, Gemini first writes a complete version, and it uses the chat for that. "Who discovered it?" can become "Who discovered *processes that wait in a circle*?", and those words came from a private PDF.

So for the web, the question is completed **again, from the student's own questions alone**. The search service and the web prompts never see an answer or a document name. The page shows what was sent as "Searched for: …".

### What we chose, and the alternatives

The provider sits behind `WebSearchProvider.search(query)`, so it can be replaced. We compared (2026-12-29):

| Service | Free | Why (not) |
|---|---|---|
| **Tavily** (chosen) | 1,000 searches a month, no card | Exact pieces of page text in one request. **Its terms allow using questions to improve its products** |
| Exa | $10 credit a month, no card | Similar privacy terms, and stricter rules about copying results. We save quotes |
| Brave Search | $5 credit a month, card needed | Best privacy, but saving results needs a special contract |
| Google Search inside Gemini | Not on the free tier for Gemini 3 | Its terms limit saving results, so our own quote checks and history would not fit |

### Limits

- **We cannot judge whether a website is reliable.** The checks prove that a page says something, not that it is true. So the page shows the address of every website and tells the student to open it.
- We read about five pages, and only the pieces that Tavily picked from them.
- After a partial answer, the web is asked the whole question again, not only the missing part.

## 2.6 Study material: summaries, quizzes and flashcards

A chat answer needs the 8 best passages. A summary must cover **everything**, so it does not search. It reads.

```mermaid
flowchart TD
    A["Student chooses a kind,<br/>document and pages"] --> B["Plan: divide the text into<br/>parts of 20 passages"]
    B --> C["Gemini writes from one part,<br/>with an exact quote for each fact"]
    C --> D{"Code: is the quote<br/>really in the passage?"}
    D -->|No| X["Fact deleted"]
    D -->|Yes| E{"Second call: does the<br/>quote support the fact?"}
    E -->|No| X
    E -->|Yes| F["Save this step"]
    F --> G{"More parts?"}
    G -->|Yes| C
    G -->|No| H["Show it with page numbers"]
```

| Kind | How it reads |
|---|---|
| Summary | All parts. If there are several, a last call chooses the 12 most important facts. It returns **only numbers**, so it cannot change a fact |
| Chapter summaries, revision notes | All parts, sorted by chapter |
| Quiz, short questions, important questions, flashcards | Only as many parts as needed, spread over the document. Chance decides which, so the next quiz is different |
| Comparison | Searches the topic in **each document separately**. One search in all of them could return only the longest one |

### Where chapters come from

1. **Bookmarks** of the PDF. If the highest level is only the book title, we use the next one.
2. Otherwise **headings** such as "Unit 3: Deadlocks" at the top of a page. A page with more than two of them is a list of contents.
3. Otherwise there are none, and the material is divided by pages.

We find them while processing the upload. Documents that were uploaded before this existed (Phase 12) have none until they are uploaded again. A chapter begins with a page: if two begin on the same page, they become one.

### How a quiz question is checked

A wrong answer key is worse than no question, because the student learns something false. So:

1. The question needs an exact quote, one correct and three wrong options, all different.
2. **A second call solves the quiz without the key.** We keep a question only if it finds exactly the option that was marked as correct. If it finds two correct options, or none, the question is gone.
3. **Code mixes the options**, because language models like to put the correct one first. "All of the above" makes no sense after mixing, so such questions are deleted.

*In short: "I test the quiz like a teacher would: somebody else has to solve it, and if they do not get my answer, the question is bad."*

### How a comparison stays fair

- A quote from one document can never prove what another one says. Code checks this.
- "Nothing found" means only: not in the passages that we compared. The page says so.
- A separate call says whether two documents agree, differ or contradict each other.

### If it is interrupted

Each step is saved in its own transaction. After a failure we wait 1, 2, then 5 minutes. After four failures without any progress we stop and tell the student, who can continue later from the same step. If a worker dies without a word, a timer gives its work to another one when nothing was saved for 20 minutes. Until then, a second message for the same material is ignored, so nobody pays twice.

### Limits

- **The checks need Gemini too.** The quote is proved by code, but "does it support the fact?" is a judgement and can be wrong. The page tells the student to look at the source.
- **We know little about how good the material is.** With the real Gemini we made 5 of the 8 kinds once, from one sample document: 25 points, notes, questions and cards, all with a real quote, and we found no mistake when we read them. Written-exam questions, multiple choice and comparisons are not tried yet, because the free calls of the day were used up.
- One summary can cover 500 passages. For longer documents, the student chooses pages.
- If nothing passes the checks, we say so instead of showing weak material.

## 2.7 Failure handling

| Failure | Behaviour |
|---|---|
| Gemini is slow or busy | Time limit, at most 3 tries with growing pauses, then a clear error |
| An answer takes too long altogether | After 90 seconds, no new call starts, and the student gets a clear error. A call that is already running may still finish, so the longest wait is about three minutes |
| The free calls of a day are used up | An error at once. Google's library would sleep until the next day, so we repeat calls ourselves and never wait more than 8 seconds between two tries |
| Gemini has no key | Everything except answers and study material works |
| Gemini is busy during a summary | The finished steps are kept. It continues after a short wait |
| The free calls end during a summary | It continues by itself as soon as Google allows new calls, and the page shows when |
| LLM returns invalid JSON | Validate with Pydantic, retry once, then error |
| Web search fails or has no credits left | A clear error, never "nothing found on the web". The answer from the documents stays |
| Too many searches wait for the reranker (longer than 2 s) | Use the order of the search and log it (`rerank_skipped`). A slightly worse order now is better than a good one much later |
| Reranker fails | Use the order of the search, log it, and still run Gates 2 and 3 |
| User presses Stop or closes the page | The server does no further step and **saves nothing**, so no chat contains half an answer. One call to Gemini that is already running cannot be taken back; the tokens used so far are logged. The question goes back into the box |
| Document deleted mid-chat | Its chunks are gone, so it cannot be cited in new answers |
