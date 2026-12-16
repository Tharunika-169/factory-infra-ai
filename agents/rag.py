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


SIGNATURE_BONUS = 3.0   # how much a perfect sensor-signature match is worth (a few rare words)


@dataclass(frozen=True)
class Runbook:
    title: str
    text: str
    source: str
    signature: frozenset = frozenset()   # sensors that alarm when this problem happens ('Signature:' line)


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
            sig = re.search(r"^Signature: (.+)$", text, re.M)
            ids = frozenset(re.findall(r"[A-Za-z0-9][A-Za-z0-9_.-]*", sig.group(1))) if sig else frozenset()
            books.append(Runbook(title, text, path.name, ids))
        return cls(books)

    def retrieve(self, query: str, k: int = 2, sensors: tuple[str, ...] = ()) -> list[Runbook]:
        """sensors: the sensors that are alarming now. A runbook with a 'Signature:' line (the sensors
        that alarm for ITS problem) earns a bonus for how well the two sets match, so 'only PS2 moved'
        finds the valve runbook, not the cooler one that also mentions PS2."""
        q = set(_words(query))
        alarming = set(sensors)

        def bonus(book: Runbook) -> float:
            if not book.signature or not alarming:
                return 0.0
            return SIGNATURE_BONUS * len(book.signature & alarming) / len(book.signature | alarming)

        scored = [(sum(self._weight[w] for w in q & vocab) + bonus(self.runbooks[i]), i)
                  for i, vocab in enumerate(self._vocab)]
        scored = [s for s in scored if s[0] > 0]
        scored.sort(key=lambda s: (-s[0], s[1]))
        return [self.runbooks[i] for _, i in scored[:k]]
