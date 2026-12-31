# 9. Questions and Answers About the Design

The decisions that matter most, each with its reason and its price. The links lead to the details.

## The idea

**What is RAG, and why not send the whole PDF to the model?**
RAG means: search first, then let the model answer from what was found. A book with 500 pages costs a lot to send with every question, and models tend to skip the middle of long texts. With a few passages, we can also check where each statement comes from.

**What is different from a normal "chat with your PDF"?**
The model has to return a list of statements, each with an exact quote. Then code looks for the quote in the passage, and a second call judges whether the quote supports the statement. Whatever fails is deleted. Page numbers come from our database, so the model cannot invent one. *Price:* three calls instead of one, and the first words appear later. [Details](02-rag-pipeline.md#23-evidence-verification)

**Can it still be wrong?**
Yes. The check of the quote is exact, but "does it support the statement?" is judged by a language model. And if the PDF is wrong, the answer repeats the mistake. So the page says "Supported by your documents", never "Verified".

## Search

**Why two kinds of search?**
Search by meaning finds "car" for "vehicle", but is weak at codes such as "E-61". Search by words (BM25) is the opposite. In a library with 1,000 passages, both together found the evidence for 98.1% of 53 questions; meaning alone found 94.3%. That is a difference of 2 questions, so it may be luck. [Results](06-testing-evaluation.md#64-the-experiment)

**Why RRF?**
The two scores have different scales, so adding them makes no sense. RRF uses only the position in each list.

**Why does the reranker not decide alone, as in most guides?**
We tried it. For 5 of 40 exact codes, it pushed the right page out of the best 8. Now its order is combined with the order of the search, and no code was lost.

**Why is there no vector index?**
An approximate index looks at the passages of all students and filters afterwards. For a student with 300 of 100,000 passages, it took 58.7 ms and found 83%. Comparing all 300 exactly took 0.2 ms and found 100%. For a library shared by a whole college, we would decide differently. [Measurement](03-database.md#the-filtered-vector-search-problem)

**Why not stop when the best score is low?**
Because no limit works. "Who teaches CS-999?" has no answer in our documents and gets a high score. A question about unfair grades has one and gets a low score.

## Architecture

**Why one application and not microservices?**
One small team, one database, one version to put online. The slow work runs in separate processes, and that is the part of microservices that we need.

**Why two workers?**
The one that opens PDFs from strangers is the most likely one to be attacked, so it has no internet and no keys. The one that writes summaries has the Gemini key, but never opens a PDF. [Details](01-architecture.md#why-this-shape)

**What happens if a worker dies in the middle?**
The database knows what has to be done; Redis only makes it start quickly. Every job has a time by which it should have moved on. A timer looks for jobs past that time and starts them again. Each start gets a number, and only the newest may save, so an old worker that wakes up cannot overwrite anything. This is called a *fencing token*.

**Why synchronous database code?**
It is simpler, and the API and the workers share it. The price is one thread for each waiting request. So we limit how many answers are written at once, and no request keeps a database connection while it waits for Gemini.

**Why is LangChain used only for splitting text?**
The checks are the core of this project. They are easier to test and explain as our own code than inside a framework.

## Security

**How do you make sure that no student sees another one's notes?**
In layers. The user comes only from the checked token. Every query needs a user ID. The database guarantees that a passage has the same owner as its document. And PostgreSQL itself hides the rows of others (Row-Level Security), so a forgotten filter gives an empty list. [Details](05-security.md#52-keeping-users-apart)

**What if a PDF says "ignore your instructions"?**
No prompt prevents this completely, so we limit the damage. The model that reads the PDF has no tools, can only fill in a form, and its quotes are checked by code. The text of a PDF is sent as data and never stands next to the rules.

**Where are the login tokens?**
The short one (15 minutes) only in the memory of the page. The long one in a cookie that JavaScript cannot read. It works once and is then replaced. If an old one appears again, that whole login ends.

**How do you keep PDF text away from the search service?**
"Who discovered it?" has to become a full question first, and the chat could add words from a private PDF. So for the web, it is completed from the student's own questions only.

## Quality

**How do you know that it works?**
Tests answer "does the code do what we wrote?": unit tests, tests with a real PostgreSQL and Redis, and tests in a real browser, which also stop parts of the system. To test the tests, we broke the code on purpose and looked at whether one of them fails.
Measurements answer "how good is it?": 51 questions with known evidence, also questions without an answer and with documents that disagree. With the real Gemini, 29 of 30 test questions had the right result, and none of the 5 without an answer was answered. That is a small set of our own questions, so the true share may be anywhere between 83% and 99%. [Details](06-testing-evaluation.md#results-for-answers)

**Which mistakes did you make?**

| Mistake | How it was found | What we learned |
|---|---|---|
| "Stop" sent the question again, because React turned one button into the other during the click | Tests in a real browser | Tests with a fake API cannot see such things |
| Two workers could write the same summary at once, so calls were paid twice | Reading all code again at the end | "The result is correct" is not enough. Doing the work twice is a mistake too |
| Six deliberate mistakes in the worker were not noticed, because a net for unknown errors hid the crash | Breaking the code on purpose | A test must also demand that nothing unexpected happened |
| When two documents disagreed, the student got both versions but no warning | The first questions to the real Gemini | A fake model shows that the code works, not that the instructions work |
| When the free calls of a day were used up, every answer would have waited for 22 hours | A trial with the real Gemini that did not end | Read what a library does on errors. Its "longest pause" did not count when the service named a time |
| `restore.sh` said "Restored" before the app could be used | A test that restores a lost server | "Done" has to mean: done for the user |

**What would you do next?**
Put it online, then measure with real lecture notes and more questions. [The full list](07-roadmap-and-risks.md#76-what-is-missing-most-important-first)

**What would change with 100,000 students?**
The files move from a folder to an object storage such as S3; the interface for this exists. Then several API servers and workers can run. PostgreSQL gets connections through a pooler. The limits of Gemini and its cost would be the first real problem, before the search.
