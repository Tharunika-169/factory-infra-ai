"""RAG = 'look it up first'. Finds the runbooks most relevant to a problem.

Beginner-friendly version: plain word matching, no AI model needed. Rare words count more
than common ones (a simple IDF weight), so a runbook that mentions 'burner' beats one that only shares 'high'.
(Can be swapped for embeddings later; the retrieve() interface stays the same.)
"""
import math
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
        # rare words say more than common ones: 'burner' tells runbooks apart, 'high' does not
        df: dict[str, int] = {}
        for vocab in self._vocab:
            for w in vocab:
                df[w] = df.get(w, 0) + 1
        self._weight = {w: 1 + math.log(len(runbooks) / n) for w, n in df.items()}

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
        scored = [(sum(self._weight[w] for w in q & vocab), i) for i, vocab in enumerate(self._vocab)]
        scored = [s for s in scored if s[0] > 0]
        scored.sort(key=lambda s: (-s[0], s[1]))
        return [self.runbooks[i] for _, i in scored[:k]]
