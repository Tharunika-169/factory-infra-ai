"""RAG = 'look it up first'. Finds the runbooks most relevant to a problem.

HYBRID search:
  1. BM25 (word matching, done properly: rare words count more, repeats help but saturate, long texts don't win by length)
  2. Embeddings (optional): finds runbooks with the same MEANING but different words ('shaking' ~ 'vibration')
  The two rankings are merged with Reciprocal Rank Fusion (a runbook near the top of EITHER list rises).
  3. A 'Signature:' bonus (which sensors alarm for that problem) is added on top.
Without an embedder it is BM25 only, so it still works offline with no downloads. retrieve() is unchanged.
"""
import math
import re
from collections import Counter
from dataclasses import dataclass
from pathlib import Path

from agents.embeddings import cosine

_STOP = {"the", "a", "an", "and", "or", "of", "to", "in", "is", "are", "at", "on", "for",
         "with", "it", "that", "this", "be", "by", "as", "from", "if", "then", "no", "not"}


# Different words, same thing. Applied to runbooks AND questions, so either wording finds the other.
SYNONYMS = {"ac": "hvac", "aircon": "hvac", "airconditioning": "hvac", "conditioner": "hvac",
            "leakage": "leak", "leaking": "leak", "leaks": "leak", "dripping": "leak",
            "overheat": "hot", "overheating": "hot", "overheated": "hot", "overtemperature": "hot",
            "blocked": "clog", "blockage": "clog", "clogged": "clog", "fouled": "foul", "fouling": "foul",
            "shutdown": "stop", "stopped": "stop", "tripped": "trip", "outage": "outag", "blackout": "outag",
            "vibrations": "vibration", "bearings": "bearing"}


def _stem(word: str) -> str:
    """Cut common endings so 'fouling', 'fouled' and 'fouls' all become 'foul'. Crude on purpose."""
    word = SYNONYMS.get(word, word)
    for ending in ("ing", "ed", "es", "s"):
        if word.endswith(ending) and len(word) - len(ending) >= 3:
            return word[: -len(ending)]
    return word


def _words(text: str) -> list[str]:
    return [_stem(w) for w in re.findall(r"[a-z0-9]+", text.lower()) if w not in _STOP]


SIGNATURE_BONUS = 3.0   # how much a perfect sensor-signature match is worth (BM25-only mode)
HYBRID_SIGNATURE_BONUS = 0.1   # the same, on the (much smaller) rank-fusion scale
BM25_K1, BM25_B = 1.2, 0.75
RRF_K = 60
KEYWORD_WEIGHT, MEANING_WEIGHT = 1.5, 1.0   # exact words win ties: embeddings blur opposites ("too cold" ~ "overheating")


@dataclass(frozen=True)
class Runbook:
    title: str
    text: str
    source: str
    signature: frozenset = frozenset()   # sensors that alarm when this problem happens ('Signature:' line)


class RunbookStore:
    def __init__(self, runbooks: list[Runbook], embedder=None):
        self.runbooks = runbooks
        self._tf = [Counter(_words(r.text)) for r in runbooks]
        self._len = [sum(tf.values()) for tf in self._tf]
        self._avg = (sum(self._len) / len(self._len)) if self._len else 1.0
        df: Counter = Counter()
        for tf in self._tf:
            df.update(tf.keys())
        n = len(runbooks)
        self._idf = {w: math.log(1 + (n - c + 0.5) / (c + 0.5)) for w, c in df.items()}   # BM25 idf (never negative)
        self.embedder, self._vectors = embedder, []
        if embedder and runbooks:
            try:
                self._vectors = embedder.embed([r.text for r in runbooks])
            except Exception:                        # model/network trouble: carry on with word search only
                self.embedder = None

    def _bm25(self, q: set[str], i: int) -> float:
        tf, length = self._tf[i], self._len[i]
        score = 0.0
        for w in q:
            f = tf.get(w, 0)
            if f:
                score += self._idf[w] * f * (BM25_K1 + 1) / (f + BM25_K1 * (1 - BM25_B + BM25_B * length / self._avg))
        return score

    @classmethod
    def from_folder(cls, folder: str | Path, embedder=None) -> "RunbookStore":
        books = []
        for path in sorted(Path(folder).glob("*.md")):
            text = path.read_text()
            title = text.splitlines()[0].lstrip("# ").strip() if text else path.stem
            sig = re.search(r"^Signature: (.+)$", text, re.M)
            ids = frozenset(re.findall(r"[A-Za-z0-9][A-Za-z0-9_.-]*", sig.group(1))) if sig else frozenset()
            books.append(Runbook(title, text, path.name, ids))
        return cls(books, embedder)

    def retrieve(self, query: str, k: int = 2, sensors: tuple[str, ...] = ()) -> list[Runbook]:
        """sensors: the sensors that are alarming now. A runbook with a 'Signature:' line (the sensors
        that alarm for ITS problem) earns a bonus for how well the two sets match, so 'only PS2 moved'
        finds the valve runbook, not the cooler one that also mentions PS2."""
        q = set(_words(query))
        alarming = set(sensors)

        def overlap(book: Runbook) -> float:
            if not book.signature or not alarming:
                return 0.0
            return len(book.signature & alarming) / len(book.signature | alarming)

        keyword = [self._bm25(q, i) for i in range(len(self.runbooks))]
        semantic = self._semantic(query)
        if semantic is None:                         # BM25 only
            scores = [kw + SIGNATURE_BONUS * overlap(b) if kw > 0 or overlap(b) > 0 else 0.0
                      for kw, b in zip(keyword, self.runbooks)]
        else:                                        # hybrid: Reciprocal Rank Fusion of the two rankings
            scores = [0.0] * len(self.runbooks)
            for weight, ranking in ((KEYWORD_WEIGHT, _ranks(keyword, positive_only=True)), (MEANING_WEIGHT, _ranks(semantic))):
                for i, rank in ranking.items():
                    scores[i] += weight / (RRF_K + rank)
            scores = [s + HYBRID_SIGNATURE_BONUS * overlap(b) for s, b in zip(scores, self.runbooks)]
        order = sorted((i for i, sc in enumerate(scores) if sc > 0), key=lambda i: (-scores[i], i))
        return [self.runbooks[i] for i in order[:k]]

    def _semantic(self, query: str):
        """Cosine similarity of the query to every runbook, or None if there is no embedder / it fails."""
        if not self.embedder or not self._vectors or not query.strip():
            return None
        try:
            qv = self.embedder.embed([query])[0]
        except Exception:                            # network/model trouble must never stop an investigation
            return None
        return [cosine(qv, v) for v in self._vectors]


def _ranks(scores: list[float], positive_only: bool = False) -> dict[int, int]:
    order = sorted((i for i, s in enumerate(scores) if s > 0 or not positive_only), key=lambda i: (-scores[i], i))
    return {i: r + 1 for r, i in enumerate(order)}
