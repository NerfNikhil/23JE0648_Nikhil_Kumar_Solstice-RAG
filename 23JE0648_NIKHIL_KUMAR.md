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

## How a question moves through the app

Before anyone asks a question, an admin can upload a PDF, DOCX, TXT or JSON file. For PDFs, I use pypdf to read each page. If a page has no usable text or only a short text layer over an image, I send it to Gemini for OCR. If that fails, I try Tesseract for English text. I keep the pages in order, split the text into passages and rebuild both search indexes. Anyone using the help center can read the uploaded text.

```mermaid
flowchart TD
    A[User Question] --> B[FastAPI]
    B --> V[Validate Question and Build Cache Key]
    V --> C{Redis Cache}
    C -->|Hit| Z[Return Answer]
    C -->|Miss or unavailable| D[Hybrid Search]
    D --> E[BM25]
    D --> F[Qdrant Vector Search]
    E --> G[Rank Fusion]
    F --> G
    G --> H[Gemini Reranking]
    H --> I{Gemini Evidence Evaluation}
    I -->|Sufficient| J[Select Source Sentences or Lines]
    I -->|Insufficient| K[Query Rewriting]
    K -->|Retry Once| R{Redis Cache for Rewritten Query}
    R -->|Miss or unavailable| D
    R -->|Hit| T{Does the passage answer the original question?}
    T -->|Yes| J
    T -->|No| D
    I -->|Still Insufficient| L[Honest Refusal]
    J --> Q{Exact Quote Verified?}
    Q -->|Yes| M[Cache Answer and Source if Available]
    Q -->|No| L
    M --> Z
    L --> Z
```

When someone asks a question, FastAPI validates it, normalizes the case and spacing for the cache key, then checks Redis. If the same question has a saved answer for the current version of the docs, I return it with the source. Otherwise, LangGraph handles four steps.

1. **Retrieve.** BM25 looks for matching words. Qdrant searches by meaning using a Gemini embedding of the question. I combine both lists using Reciprocal Rank Fusion. Gemini then reranks the candidates and picks the three best passages.
2. **Evaluate.** Gemini checks if the passages answer the full question. For example, an annual refund policy doesn’t tell us whether monthly plans qualify.
3. **Rewrite if needed.** If the evidence is weak, Gemini rephrases the question and I check Redis again. I reuse a cached passage only if it answers the original question. Otherwise, I search once more. I check the new passages against the original question. If the answer is still missing, I return “I don’t have an answer for that in the Solstice docs.”
4. **Generate.** For a help article, Gemini selects a range of sentences and Python copies them from one passage. For an upload, Gemini selects the first and last line numbers and Python copies those lines directly. This keeps details like a college name and the dates beside it together. I verify the quote against the passage before returning it with its source. I cache supported answers in Redis for one hour. If the quote fails verification, I decline to answer.

If the Gemini pipeline fails during a question, I try local keyword search over the six original articles. I label matching excerpts as related help and skip caching. Without a match, I show a service error.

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
