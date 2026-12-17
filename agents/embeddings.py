"""Embeddings = turning text into numbers so that texts with a similar MEANING are close together.

An embedder is any object with  embed(list_of_texts) -> list_of_vectors.  Three are provided:
  HashingEmbedder  no download, works offline (matches word parts, so 'vibrating' ~ 'vibration'; not true meaning)
  FastEmbedder     a small open-source model run locally (ONNX, ~100 MB, no torch); understands meaning
  auto             gemini if the key is set, else fastembed if installed, else none
  (fastembed and gemini vectors are cached on disk in data/embed_cache/)
  GeminiEmbedder   Google's free-tier embedding API (key from GEMINI_API_KEY; runbook text and the problem
                   description are sent out, never sensor passwords/user data)
"""
import hashlib
import json
import math
import os
import re
import time
import urllib.error
import urllib.request
from pathlib import Path


def _norm(vec: list[float]) -> list[float]:
    n = math.sqrt(sum(x * x for x in vec)) or 1.0
    return [x / n for x in vec]


def cosine(a: list[float], b: list[float]) -> float:
    return sum(x * y for x, y in zip(a, b))        # vectors are unit length


class HashingEmbedder:
    """Counts 3-5 letter pieces of every word into a fixed-size vector. Offline and instant."""
    name = "hashing"

    def __init__(self, dims: int = 512):
        self.dims = dims

    def embed(self, texts: list[str]) -> list[list[float]]:
        out = []
        for text in texts:
            vec = [0.0] * self.dims
            for word in re.findall(r"[a-z0-9]+", text.lower()):
                padded = f"<{word}>"
                for n in (3, 4, 5):
                    for i in range(len(padded) - n + 1):
                        h = int(hashlib.md5(padded[i:i + n].encode()).hexdigest()[:8], 16)
                        vec[h % self.dims] += 1.0
            out.append(_norm(vec))
        return out


class FastEmbedder:
    """Small open-source model, run on this computer. Needs:  pip install fastembed  (downloads ~100 MB once)."""
    name = "fastembed"

    def __init__(self, model: str = "BAAI/bge-small-en-v1.5"):
        from fastembed import TextEmbedding          # imported late: optional dependency
        self.model = model
        self._model = TextEmbedding(model)

    def embed(self, texts: list[str]) -> list[list[float]]:
        return [_norm([float(x) for x in v]) for v in self._model.embed(texts)]


class GeminiEmbedder:
    """Google AI Studio embeddings (free tier). The key is read from the environment / .env, never from code."""
    name = "gemini"

    def __init__(self, model: str = "gemini-embedding-001", timeout: float = 30.0):
        from agents.env import load_env
        load_env()
        self._key = os.environ.get("GEMINI_API_KEY", "")
        if not self._key:
            raise RuntimeError("GEMINI_API_KEY is empty: put it in .env")
        self.model, self.timeout = model, timeout

    def embed(self, texts: list[str]) -> list[list[float]]:
        out = []
        for i in range(0, len(texts), 50):           # the API takes at most 100 texts per call
            out += self._embed_batch(texts[i:i + 50])
        return out

    def _embed_batch(self, texts: list[str]) -> list[list[float]]:
        body = {"requests": [{"model": f"models/{self.model}", "content": {"parts": [{"text": t[:6000]}]}} for t in texts]}
        req = urllib.request.Request(
            f"https://generativelanguage.googleapis.com/v1beta/models/{self.model}:batchEmbedContents",
            data=json.dumps(body).encode(), method="POST",
            headers={"Content-Type": "application/json", "x-goog-api-key": self._key})
        for wait in (5, 15, 30, None):               # the free tier says "429 too many requests": wait and retry
            try:
                with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                    data = json.load(resp)
                break
            except urllib.error.HTTPError as err:
                if err.code not in (429, 503) or wait is None:
                    raise
                time.sleep(wait)
        return [_norm(e["values"]) for e in data["embeddings"]]


CACHE_DIR = Path(__file__).resolve().parent.parent / "data" / "embed_cache"


class CachedEmbedder:
    """Remembers every vector on disk, so a runbook is embedded once (not on every start) and only
    new or changed text costs a model run or an API call. Vectors from different models are never mixed."""

    def __init__(self, inner, folder: Path = CACHE_DIR):
        self.inner, self.name = inner, inner.name
        model = getattr(inner, "model", "")
        self._path = Path(folder) / f"{inner.name}-{re.sub(r'[^A-Za-z0-9._-]+', '_', str(model))}.json"
        try:
            self._cache = json.loads(self._path.read_text())
        except (OSError, ValueError):
            self._cache = {}

    def embed(self, texts: list[str]) -> list[list[float]]:
        keys = [hashlib.sha256(t.encode()).hexdigest() for t in texts]
        missing = [(k, t) for k, t in dict.fromkeys(zip(keys, texts)) if k not in self._cache]
        if missing:
            for (k, _), vec in zip(missing, self.inner.embed([t for _, t in missing])):
                self._cache[k] = vec
            try:
                self._path.parent.mkdir(parents=True, exist_ok=True)
                self._path.write_text(json.dumps(self._cache))
            except OSError:
                pass                                  # a read-only disk must not stop an investigation
        return [self._cache[k] for k in keys]


def _auto():
    """Gemini if its key is set, else the local fastembed model if installed, else None (BM25 only)."""
    from agents.env import load_env
    load_env()
    if os.environ.get("GEMINI_API_KEY"):
        return GeminiEmbedder()
    try:
        return FastEmbedder()
    except Exception:
        return None


def make_embedder(name: str, cache: bool = True):
    """'none' -> None (BM25 only), 'hashing', 'fastembed', 'gemini', or 'auto' (gemini if key, else fastembed, else none)."""
    if name in ("", "none"):
        return None
    table = {"hashing": HashingEmbedder, "fastembed": FastEmbedder, "gemini": GeminiEmbedder, "auto": _auto}
    if name not in table:
        raise ValueError(f"unknown embedder {name!r}; choose from none, {', '.join(table)}")
    emb = table[name]()
    return CachedEmbedder(emb) if emb is not None and cache and name != "hashing" else emb
