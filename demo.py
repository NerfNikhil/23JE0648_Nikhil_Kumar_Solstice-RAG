"""Optional offline reader. It uses word coverage and never calls a model."""
import re
from retrieval import tokens

SKIP = set("how what where why can the are you for have get use before after long "
           "many much from number please when plan solstice".split())
ALIASES = {"maximum": "limit", "max": "limit", "capped": "limit", "call": "request",
           "forgot": "password", "forgotten": "password", "yearly": "annual",
           "record": "row", "inviting": "invite", "resetting": "reset",
           "exporting": "export", "expired": "expire", "expiry": "expire"}


def concepts(text):
    return {ALIASES.get(t, t) for t in tokens(text) if t not in SKIP}


class DemoReader:
    def evaluate(self, question, rows):
        needed = concepts(question)
        if not needed or needed in ({"limit"}, {"reset"}, {"api"}) or len(re.findall(r"\?", question)) > 1:
            return None
        if "password" in needed and needed <= {"password", "reset"}:
            needed.add("click")
        for row in rows:
            if needed <= concepts(row["title"] + " " + row["text"]):
                return row
        return None

    def rewrite(self, question):
        return " ".join(sorted(concepts(question))) or question

    def generate(self, question, row):
        return row["text"]
