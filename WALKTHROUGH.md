# How to explain this in the interview

## Start with the customer

“Support keeps answering the same questions. The customer also said a wrong answer is worse than no answer. So I built a search flow that checks the evidence before showing a quote.”

## Show these three things

1. Ask **How many rows can I export to CSV?** Click D-03 and show the highlighted 10,000-row limit.
2. Ask **Can I get a refund on an annual plan?** Change annual to monthly. The annual rule has a 30-day condition. There is no monthly refund rule. Open the search details to show the retry.
3. With Redis enabled, ask the same successful question twice. The second run should say “Redis hit”. It should have no new search steps.

## Five functions to remember

| Open this | What to say |
|---|---|
| app.py → answer | I check Redis before starting the graph. The key changes when the docs change. |
| retrieval.py → chunks | The starter lost the last part of long articles and sometimes whole short ones. I split at natural breaks and keep the ID. |
| retrieval.py → retrieve | BM25 looks for words. Gemini embeddings and Qdrant look for meaning. I merge their lists and ask a reranker to compare each candidate to the original question. |
| workflow.py → route | Good evidence goes to generate. Weak evidence gets one rewrite. A second failure ends the search. |
| workflow.py → generate | I check that the quote is in the selected passage. The server attaches the source. A model cannot invent a source ID. |

## Follow-up questions

**Why combine two searches?** “HTTP 429” works well as exact text. “Calls” and “requests” can mean the same thing. The two searches cover different ways people ask questions.

**What does RRF do?** Each ranking adds 1 divided by 60 plus the rank in parentheses, or 1/(60 + rank). A passage near the top of both lists gets credit twice. We never compare a BM25 score directly with a vector score.

**Why rerank if we already have a ranking?** The first step quickly finds likely passages. Gemini reads the whole question and each candidate together. That helps separate reset steps from reset link expiry.

**Why two question fields?** Redis can return a saved answer immediately for the original question. After a rewrite, I reuse only the passage and check it against the original question. If it fails, I run the retry search. The original question stays unchanged. Only the search wording changes. If the rewrite drops “monthly”, we still check the evidence against the original wording.

**Why not fine-tune?** I can replace a policy in the docs and rebuild the indexes. I can also point to exactly which passage was used.

**Why so many tools for six articles?** A simpler search might win. The demo is a baseline. I would compare correct answers, wrong answers and response time on unseen support questions before paying for the full stack.

**Can a model still make a mistake?** Yes. A real quote can be irrelevant. I’d inspect the top three passages first. If they contain the correct answer, investigate evaluation and selection. Otherwise check chunking, search or ranking.

**Which mode is running?** Check /api/health. Render uses Gemini mode. A labeled fallback uses local keyword matching when the Gemini pipeline fails. Demo uses BM25 and word rules. Only claim live Mistral, BGE, Qdrant and Redis when you have started and checked those services.
