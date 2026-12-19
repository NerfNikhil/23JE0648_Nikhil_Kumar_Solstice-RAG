# Solstice Learning | Docs Q&A Assistant

## What problem am I solving?

New admins keep asking support the same questions about passwords, billing and exports. The answers are already in six articles, but finding the right line takes time.

My idea is simple. An admin asks a question, gets a short answer and can open the source. If the docs don’t cover it, the assistant says, “I don’t have an answer for that.”

## Assumptions We Took

- We assume that documents will get updated frequently, so fine-tuning our model every time is not practical. That's why we chose RAG.
- We assume that different users can ask the same question in different ways, so simple keyword matching may not work every time.
- We assume that many users will ask repeated questions, so we can cache their answers using Redis to reduce response time.
- We started with six articles and now allow admins to upload documents. We assume the collection could grow to thousands of documents, so we need a scalable vector database.
- We assume that sometimes our retrieval system may fetch irrelevant documents, so we need reranking and retrieval evaluation.
- We assume that users may ask questions whose answers are not present in our documents, so our system should avoid guessing.
- We assume that all users have access to the same documents.
- We assume that the information provided in the documents is correct and trusted.

## Why I chose RAG

If the CSV limit changes tomorrow, I want to update the article once. Fine-tuning Gemini after every edit would take extra time and testing. I’d still need a way to show the admin where the answer came from.

With **retrieval-augmented generation (RAG)**, I search the current docs and give Gemini the relevant passages. Each passage keeps its article ID and title for citations. I’d consider fine-tuning later if the model kept ignoring the answer format even with clear examples.

**When a policy changes**, I’d rebuild the keyword index and embeddings for the articles and uploaded documents, check the new answer, then switch to the new version. The Redis key includes that version, so the assistant skips old answers. Gemini stays the same.

## How a document becomes searchable

```mermaid
flowchart TD
    A["Validate upload"] --> B{"Readable text?"}
    B -->|Yes| C["Split text into passages"]
    B -->|Scanned page| D["Gemini OCR or Tesseract"]
    D --> C
    C --> E["BM25 keyword index"]
    C --> F["Gemini embeddings in Qdrant"]
    E --> G["Save text in Redis and activate both indexes"]
    F --> G
```

I read text directly when possible and use OCR only on pages that need it. BM25 finds matching words, while Qdrant finds passages with similar meaning. Once both indexes are ready, I switch to the new document version so old cached answers are skipped.

## How a question moves through the app

**Retrieval** means finding the passages that might answer the question. LangGraph keeps the original question while the search wording can change once.

```mermaid
flowchart TD
    A["User asks a question"] --> B["FastAPI validates it and builds a versioned cache key"]
    B --> C{"Original question in Redis?"}
    C -->|Hit| Z["Return saved answer and source"]
    C -->|Miss or unavailable| D["Hybrid search"]
    D --> E["BM25 keyword search"]
    D --> F["Gemini query embedding and Qdrant search"]
    E --> G["Combine rankings with RRF"]
    F --> G
    G --> H["Gemini reranks and keeps up to three passages"]
    H --> I{"Does one passage answer the original question?"}
    I -->|Yes| J["Gemini selects sentences or lines"]
    I -->|No| K{"Already retried?"}
    K -->|No| L["Gemini rewrites the search once"]
    L --> M{"Rewritten query in Redis?"}
    M -->|Miss or unavailable| D
    M -->|Hit| N{"Does the saved passage answer the original question?"}
    N -->|No| D
    N -->|Yes| J
    J --> O{"Python copies and verifies the exact quote"}
    O -->|Valid| P["Cache answer and source for one hour if available"]
    P --> Q["Return answer with citation"]
    O -->|Invalid| R["Decline to answer"]
    K -->|Yes| R
    X["Gemini pipeline error during a question"] -.-> Y{"Local BM25 match in the six help articles?"}
    Y -->|Yes| W["Show related help without caching"]
    Y -->|No| V["Show service error"]
```

**Example question.** “When does the library open on weekdays?”

1. **Check Redis.** FastAPI accepts questions of 2 to 300 characters after trimming. For caching, it lowercases the question and collapses extra spaces. The key also includes the document version. “When does the library open on weekdays?” and “What time does the library open on weekdays?” have different keys. They can still lead to the same passage through vector search.
2. **Retrieve and rerank.** BM25 looks for words like “library” and “weekdays.” Qdrant compares the question embedding with stored passage embeddings. Each search returns up to five candidates. Reciprocal Rank Fusion (RRF) combines their positions, giving each passage a contribution of `1 / (60 + rank)` per list. Gemini reranks the combined candidates against the original question and keeps up to three.
3. **Check the evidence.** Reranking asks which passage is closest. Evaluation asks whether a single passage actually answers the whole question. A notice about weekday hours supports the weekday question. It says nothing about Sunday.
4. **Retry once if needed.** If the evidence is weak, Gemini rephrases the search. I check Redis again because the new wording may match a previous question. I only reuse its passage if it answers the original question. Otherwise, I search again. If the second check fails, I decline to answer.
5. **Copy and verify.** Gemini selects sentence numbers for a help article or line numbers for an upload. Python copies the selected text and checks that the quote belongs to the passage. A failed check leads to a refusal. A successful check gives the user “The library opens at 9 AM on weekdays.” The citation opens the source with that line highlighted.

**If the service fails.** The separate error branch applies when the Gemini question pipeline raises an exception. I try local keyword search over the six original articles and label any match as related help. This fallback cannot search uploaded files. With no match, I report a service error so the user knows to retry.

## Tech stack and why I chose it

| Tool | Why I chose it |
|---|---|
| React + Tailwind CSS | Admins can open the source beside the answer without losing their question. Tailwind helps me adapt the layout for phones. |
| Python + FastAPI | The search and model libraries work in Python. FastAPI lets me validate questions before calling the models. |
| LangChain | Its recursive text splitter keeps related instructions together. For uploaded documents, I use larger chunks and try line breaks before splitting sentences. |
| pypdf + Gemini OCR + Tesseract | I read PDF text directly when possible. For scanned pages, I render an image with Poppler and try Gemini first, with Tesseract as a backup. |
| BM25 | Exact terms like “SAML” and “HTTP 429” are useful clues that I want search to keep. |
| Gemini embeddings | The embedding model turns questions and passages into vectors so I can match different wording. |
| Qdrant | It stores each vector with its article ID, so I can find similar passages and link back to the source. |
| Reciprocal Rank Fusion (RRF) | Keyword and vector scores use different scales. I combine their rank positions instead. |
| Gemini reranking | Gemini reads the question and each candidate together. This helps separate similar topics like password requirements and reset link expiry. |
| Gemini API | I use the same model for evidence checks, rewriting and selecting the exact text to show. |
| LangGraph | It keeps the original question and retry count across steps, so I can limit the search to one retry. |
| Redis | Repeated questions can skip search and model calls. The document version keeps old answers out of new results. |
| Docker + Render | Docker packages the backend with its dependencies. FastAPI serves the React frontend and the API together on Render. |

**Why this much for six articles?** Simple keyword search may be enough. I’d compare it with hybrid search on real admin questions and keep the extra steps only if they help answer more questions correctly without increasing wrong answers.

## Where I host it

I host the React frontend and FastAPI together on one **Render Web Service**. Redis stores uploaded text and cached answers. Qdrant runs in memory, so when the service restarts, I reload the uploads from Redis and rebuild the indexes. Only the backend has the Gemini API key.

[Live application](https://two3je0648-nikhil-kumar-solstice-rag-1.onrender.com) · [GitHub repository](https://github.com/NerfNikhil/23JE0648_Nikhil_Kumar_Solstice-RAG)

## What I would test first

I’d start with two questions where changing one word changes what the assistant can safely say.

| What I’d ask or change | What I’d check |
|---|---|
| “Can I get a refund on an annual plan?” | The answer says I can request a refund if I cancel within the first 30 days. I’d open D-04 and check both conditions. |
| Change “annual” to “monthly”. | The assistant should say the docs don’t cover monthly refunds. I’d check that the rewrite keeps “monthly” and stops after one retry. |
| Ask “How many API calls can I make on Growth?” Then switch to Enterprise. | D-06 lists both limits. I’d check for 60 requests per minute per key on Growth and 300 on Enterprise. |
| Ask the same question twice | The second request should use Redis. After I change the documents, the same question should miss the old cache. |
| Upload a résumé and ask which college the student attends. | I’d check that the citation highlights the full education line, even if it ends with dates and has no full stop. |
| Upload a scanned notice and ask when the library opens on weekdays. | I’d compare the answer with the original scan and check that OCR read “9 AM” correctly. |

If an answer is wrong, I’d check the top three passages first. If the right line is missing, I’d look at search and reranking. If it’s there, I’d check how Gemini used it.

## Future improvements

1. **Route easy and complex questions differently.** For “What’s the CSV row limit?” I’d fetch and show the exact line. For “How do I export 15,000 rows and how long can I download the file?” I’d split it into two questions, find evidence for each and show both sources.
2. **Add code search if we include repositories.** I’d use an AST (Abstract Syntax Tree) chunker to split code by function or class. I’d use a code embedding model and store the vectors in Qdrant with the file path and line numbers so users can open the right code.
3. **Use agents for repeated support work.** One agent could group unanswered questions by topic. Another could draft a help article from approved support replies. The support team would review it before publishing.
4. **Automate updates.** As the library grows, I’d detect edited articles and rebuild only the affected chunks.
5. **Learn from feedback.** I’d add a “Was this helpful?” button and turn reported mistakes into test questions so we can catch them in the next release.
