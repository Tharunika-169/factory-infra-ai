"""RAG = 'look it up first'. Finds the runbooks most relevant to a problem.

Beginner-friendly version: plain word matching, no AI model needed.
(Can be swapped for embeddings later; the retrieve() interface stays the same.)
"""
import re
from dataclasses import dataclass
from pathlib import Path

_STOP = {"the", "a", "an", "and", "or", "of", "to", "in", "is", "are", "at", "on", "for",
         "with", "it", "that", "this", "be", "by", "as", "from", "if", "then", "no", "not"}


def _words(text: str) -> list[str]:
    return [w for w in re.findall(r"[a-z0-9]+", text.lower()) if w not in _STOP]


@dataclass(frozen=True)
class Runbook:
    title: str
    text: str
    source: str


class RunbookStore:
    def __init__(self, runbooks: list[Runbook]):
        self.runbooks = runbooks
        self._vocab = [set(_words(r.text)) for r in runbooks]

    @classmethod
    def from_folder(cls, folder: str | Path) -> "RunbookStore":
        books = []
        for path in sorted(Path(folder).glob("*.md")):
            text = path.read_text()
            title = text.splitlines()[0].lstrip("# ").strip() if text else path.stem
            books.append(Runbook(title, text, path.name))
        return cls(books)

    def retrieve(self, query: str, k: int = 2) -> list[Runbook]:
        q = set(_words(query))
        scored = [(len(q & vocab), i) for i, vocab in enumerate(self._vocab)]
        scored = [s for s in scored if s[0] > 0]
        scored.sort(key=lambda s: (-s[0], s[1]))
        return [self.runbooks[i] for _, i in scored[:k]]
