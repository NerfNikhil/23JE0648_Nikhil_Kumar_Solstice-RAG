# Solstice Learning | Docs Q&A Assistant

## What problem am I solving?

New admins keep asking support the same questions about passwords, billing and exports. The answers are already in six articles, but finding the right line takes time.

My idea is simple. An admin asks a question, gets a short answer and can open the source. If the docs don’t cover it, the assistant says, “I don’t have an answer for that.”

## What runs in each mode

The diagram shows full mode. For a quick demo, I use the same four steps with BM25 and word matching. The footer tells you which mode is running. Both modes quote the source directly.

## Assumptions we took

- The docs may change often. With RAG, we can update the search index without fine-tuning the model every time.
- People may ask the same question in different ways. For example, someone may say “API calls” while the docs say “requests”. So we search by both words and meaning.
- Many users may repeat the same question. We can save the answer in Redis and reuse it while the docs stay the same.
- We have six articles now, but we may have thousands later. We chose Qdrant to help us search as the collection grows.
- The first search may bring back the wrong passages. We rank them again and check if they answer the question.
- Some answers may be missing from the docs. In that case, the assistant should say “I don’t have an answer for that” instead of guessing.
- All users can read the same set of documents.
- We trust the information in the documents and assume it is correct.

## Why I chose RAG

If the CSV limit changes tomorrow, I want to update the article once. Fine-tuning Mistral after every edit would take extra time and testing. I’d still need a way to show the admin where the answer came from.

With **retrieval-augmented generation (RAG)**, I search the current docs and give Mistral the relevant passages. Each passage keeps its article ID and title for citations. I’d consider fine-tuning later if the model kept ignoring the answer format even with clear examples.

**When a policy changes**, I’d rebuild the keyword index and embeddings for the six articles, check the new answer, then switch to the new version. The Redis key includes that version, so the assistant skips old answers. Mistral stays the same.

## How a question moves through the app

**First question.** FastAPI checks the input, removes extra spaces and ignores case when it makes the cache key. The key includes the document version. If Redis has a saved answer for that key, the app returns the answer and source immediately.

**After a rewrite.** A rewritten question may lose a word like “monthly”. So I check Redis again, but only reuse the passage if it answers the original question. If it fails that check, I search again.

```mermaid
flowchart TD
    A[User question] --> B[FastAPI validates input]
    B --> C[Build key from question and docs version]
    C --> D{Redis has this answer?}
    D -->|Yes| Z[Return answer and citation]
    D -->|No or offline| E[Hybrid search]
    E --> F[BM25]
    E --> G[Qdrant vector search]
    F --> H[Rank fusion]
    G --> H
    H --> I[BGE reranks passages]
    I --> J{Mistral finds enough evidence?}
    J -->|Yes| K[Select and check exact quote]
    J -->|No| L{Already retried?}
    L -->|Yes| R[Say the docs do not cover it]
    L -->|No| M[Rewrite once]
    M --> N{Redis has the rewritten query?}
    N -->|No or offline| E
    N -->|Yes| O{Does the saved passage answer the original?}
    O -->|No| E
    O -->|Yes| K
    K -->|Invalid| R
    K -->|Valid| P[Cache under original key for one hour if available]
    P --> Z
```

For example, if the user asks about a monthly refund and the rewrite finds a cached annual refund rule, that rule cannot answer the question. I run the retry search and decline if there’s still no evidence. I never cache refusals.

## Tech stack and why I chose it

| Tool | Why I chose it |
|---|---|
| React + Tailwind CSS | Admins can open the source beside the answer without losing their question. Tailwind helps me adapt the layout for phones. |
| Python + FastAPI | The search and model libraries work in Python. FastAPI lets me validate questions before calling the models. |
| LangChain | Its recursive text splitter tries paragraph and line breaks first, which helps keep related instructions together. It also connects to Ollama. |
| BM25 | Exact terms like “SAML” and “HTTP 429” are useful clues that I want search to keep. |
| BAAI/bge-small-en-v1.5 | This small English model turns questions and passages into vectors so I can match different wording. |
| Qdrant | It stores each vector with its article ID, so I can find similar passages and link back to the source. |
| Reciprocal Rank Fusion (RRF) | Keyword and vector scores use different scales. I combine their rank positions instead. |
| BAAI/bge-reranker-base | It reads the question and each candidate together. This helps separate similar topics like password requirements and reset link expiry. |
| Mistral 7B Instruct + Ollama | I can run one model through Ollama for evidence checks, rewriting and answering without managing three separate models. |
| LangGraph | It keeps the original question and retry count across steps, so I can limit the search to one retry. |
| Redis | Repeated questions can skip search and model calls. The document version keeps old answers out of new results. |
| Docker + Render | Docker packages the backend with its dependencies. Render lets me deploy the API and frontend separately. |

**Why this much for six articles?** Simple keyword search may be enough. I’d compare it with hybrid search on real admin questions and keep the extra steps only if they help answer more questions correctly without increasing wrong answers.

## Hosting plan

I package the React build with FastAPI so Render can serve both from one web service. The included Render setup runs the keyword demo. For full mode I use Docker Compose. The API runs the two BGE models, while Ollama, Redis and Qdrant run as separate services. Full mode needs more memory and may cost extra to host.

## What I would test first

I’d start with two questions where changing one word changes what the assistant can safely say.

| What I’d ask or change | What I’d check |
|---|---|
| “Can I get a refund on an annual plan?” | The answer says I can request a refund if I cancel within the first 30 days. I’d open D-04 and check both conditions. |
| Change “annual” to “monthly”. | The assistant should say the docs don’t cover monthly refunds. I’d check that the rewrite keeps “monthly” and stops after one retry. |
| Ask “How many API calls can I make on Growth?” Then switch to Enterprise. | D-06 lists both limits. I’d check for 60 requests per minute per key on Growth and 300 on Enterprise. |
| Ask the same question twice, then change the limit in a test copy of D-06 and rebuild the index with a new version. | The second request should use Redis. After the update, the assistant should skip the old answer and show the new limit. |

If an answer is wrong, I’d check the top three passages first. If the right line is missing, I’d look at search and reranking. If it’s there, I’d check how Mistral used it.

## Future improvements

1. **Route easy and complex questions differently.** For “What’s the CSV row limit?” I’d fetch and show the exact line. For “How do I export 15,000 rows and how long can I download the file?” I’d split it into two questions, find evidence for each and show both sources.
2. **Add code search if we include repositories.** I’d use an AST (Abstract Syntax Tree) chunker to split code by function or class. I’d use a code embedding model and store the vectors in Qdrant with the file path and line numbers so users can open the right code.
3. **Use agents for repeated support work.** One agent could group unanswered questions by topic. Another could draft a help article from approved support replies. The support team would review it before publishing.
4. **Automate updates.** As the library grows, I’d detect edited articles and rebuild only the affected chunks.
5. **Learn from feedback.** I’d add a “Was this helpful?” button and turn reported mistakes into test questions so we can catch them in the next release.
