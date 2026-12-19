"""Four LangGraph nodes. Only the search query can change during a retry."""
from typing import TypedDict
from langgraph.graph import StateGraph, START, END

REFUSAL = "I don’t have an answer for that in the Solstice docs."


class State(TypedDict, total=False):
    question: str
    query: str
    retried: bool
    checked: bool
    rows: list[dict]
    source: dict | None
    answer: str
    trace: list[dict]


def complete_quote(quote, text, allow_lines=False):
    """Reject invented words, missing sentence beginnings and partial sentences."""
    start = text.find(quote)
    if not quote or start < 0:
        return False
    before = text[:start]
    after = text[start + len(quote):]
    boundary = not before or before.endswith((". ", "! ", "? ", "\n"))
    # Require a full sentence or a complete line from the passage, not invented text.
    end = quote.endswith((".", "!", "?")) or after.startswith("\n")
    if allow_lines:
        # A PDF's last line in a chunk may have no period or trailing newline.
        boundary = boundary or before.rstrip(" \t").endswith("\n")
        end = end or not after or after.lstrip(" \t").startswith("\n")
    return boundary and end


def build_graph(search, reader, lookup=None):
    def retrieve(state):
        query, original = state["query"], state["question"]
        event = {"query": query}
        rows = []

        # A rewrite can lose a condition like "monthly". Never return its answer directly.
        if state.get("retried") and lookup:
            saved, status = lookup(query)
            event["rewrite_cache"] = status
            if saved:
                candidate = saved["source"]
                if reader.evaluate(original, [candidate]):
                    rows = [candidate]
                    event["rewrite_cache"] = "passage accepted"
                else:
                    event["rewrite_cache"] = "passage rejected"

        checked = bool(rows)
        if not rows:
            rows = search.retrieve(query, original)
        event["passages"] = [r["id"] for r in rows]
        return {"rows": rows, "checked": checked, "trace": state.get("trace", []) + [event]}

    def evaluate(state):
        if state["checked"]:
            return {"source": state["rows"][0]}
        source = reader.evaluate(state["question"], state["rows"]) if state["rows"] else None
        return {"source": source}

    def route(state):
        if state["source"]:
            return "generate"
        if state.get("retried"):
            return END
        return "rewrite"

    def rewrite(state):
        return {"query": reader.rewrite(state["question"]), "retried": True}

    def generate(state):
        source = state["source"]
        quote = reader.generate(state["question"], source).strip()
        if not complete_quote(quote, source["text"],
                              allow_lines=source.get("doc_id", "").startswith("U-")):
            return {"source": None}  # A failed citation check becomes a refusal.
        return {"answer": quote}

    graph = StateGraph(State)
    graph.add_node("retrieve", retrieve)
    graph.add_node("evaluate", evaluate)
    graph.add_node("rewrite", rewrite)
    graph.add_node("generate", generate)
    graph.add_edge(START, "retrieve")
    graph.add_edge("retrieve", "evaluate")
    graph.add_conditional_edges("evaluate", route, ["generate", "rewrite", END])
    graph.add_edge("rewrite", "retrieve")
    graph.add_edge("generate", END)
    return graph.compile()


def run(graph, question):
    state = graph.invoke({"question": question, "query": question})
    return {"answer": state.get("answer", REFUSAL), "source": state["source"],
            "trace": state["trace"]}
