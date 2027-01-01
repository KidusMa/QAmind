"""The two ways to produce an analysis: a language model, or fixed rules when no model is configured."""

from typing import Any, Protocol

from app import llm
from app.agents.requirements import prompts, rules
from app.agents.requirements.schema import Extraction, Review, Summary
from app.knowledge import Passage

Usage = dict[str, int]
RULES_ENGINE = "rules"


class Engine(Protocol):
    reads_parts: bool  # or any length at once

    def extract(self, title: str, text: str, part: str = "") -> tuple[Extraction, Usage]: ...

    def summarize(self, title: str, summaries: list[str]) -> tuple[str, Usage]: ...

    def review(
        self, title: str, text: str, extraction: Extraction, related: list[tuple[str, Passage]], **rest: Any
    ) -> tuple[Review, Usage]: ...


class ModelEngine:
    reads_parts = True

    def extract(self, title, text, part=""):
        return llm.ask(Extraction, prompts.EXTRACT, prompts.document(title, text, part))

    def summarize(self, title, summaries):
        text = "\n\n".join(f"Part {n}: {s}" for n, s in enumerate(summaries, 1))
        answer, usage = llm.ask(Summary, prompts.SUMMARIZE, prompts.document(title, text))
        return answer.summary, usage

    def review(self, title, text, extraction, related, **rest):
        """`rest` is what a part needs to know about the others: see `prompts.review_input`."""
        return llm.ask(Review, prompts.REVIEW, prompts.review_input(title, text, extraction, related, **rest))


class RulesEngine:
    reads_parts = False

    def extract(self, title, text, part=""):
        return rules.extract(title, text), {}

    def summarize(self, title, summaries):
        return " ".join(summaries), {}

    def review(self, title, text, extraction, related, **rest):
        return rules.review(text, extraction), {}


def current_name() -> str:
    return llm.model_name() or RULES_ENGINE


def by_name(name: str) -> Engine:
    return RulesEngine() if name == RULES_ENGINE else ModelEngine()
