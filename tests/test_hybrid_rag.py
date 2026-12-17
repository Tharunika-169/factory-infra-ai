"""Hybrid retrieval: BM25 + embeddings merged by rank fusion."""
from pathlib import Path

from agents.embeddings import HashingEmbedder, cosine, make_embedder
from agents.rag import Runbook, RunbookStore
from agents.router import RUNBOOK_ROOT, build_router
from agents.data_source import ListDataSource

BOOKS = [Runbook("Pump vibration", "Bearing wear makes the pump vibration rise. Check bearings and alignment.", "a"),
         Runbook("Cooling water loss", "Cooling tower flow dropped. Check strainer and valves.", "b"),
         Runbook("Gas leak", "Methane detector alarm near the burner. Ventilate and isolate gas supply.", "c")]


class Meaning:
    """A pretend embedder that knows 'shaking' means 'vibration' (what a real model learns)."""
    name = "meaning"
    def embed(self, texts):
        out = []
        for t in texts:
            t = t.lower()
            out.append([float(any(w in t for w in ("vibration", "shaking", "bearing"))),
                        float(any(w in t for w in ("cooling", "flow", "strainer"))),
                        float(any(w in t for w in ("gas", "methane", "burner")))])
        return out


def test_bm25_prefers_the_runbook_with_the_rare_matching_word():
    assert RunbookStore(BOOKS).retrieve("methane detector", k=1)[0].title == "Gas leak"


def test_bm25_alone_misses_a_synonym_it_has_never_seen():
    assert RunbookStore(BOOKS).retrieve("the machine is shaking badly", k=1) == []


def test_embeddings_find_the_same_meaning_with_different_words():
    got = RunbookStore(BOOKS, Meaning()).retrieve("the machine is shaking badly", k=1)
    assert got and got[0].title == "Pump vibration"


def test_hybrid_keeps_exact_word_wins():
    assert RunbookStore(BOOKS, Meaning()).retrieve("methane detector", k=1)[0].title == "Gas leak"


def test_bm25_repeated_words_help_but_saturate_and_length_is_normalised():
    short = Runbook("s", "strainer clogged", "s")
    long = Runbook("l", "strainer " + "filler text " * 80, "l")
    assert RunbookStore([short, long]).retrieve("strainer", k=1)[0].title == "s"


def test_a_failing_embedder_falls_back_to_bm25():
    class Broken(Meaning):
        calls = 0
        def embed(self, texts):
            Broken.calls += 1
            if Broken.calls > 1:             # fine while indexing, dies at query time
                raise RuntimeError("network down")
            return super().embed(texts)
    assert RunbookStore(BOOKS, Broken()).retrieve("methane detector", k=1)[0].title == "Gas leak"


def test_signature_bonus_still_decides_between_similar_runbooks():
    a = Runbook("Cooler", "pressure PS2 drop fault", "a", frozenset({"PS1", "PS2", "TS1"}))
    b = Runbook("Valve", "pressure PS2 drop fault", "b", frozenset({"PS2"}))
    for emb in (None, Meaning()):
        assert RunbookStore([a, b], emb).retrieve("pressure PS2 drop", k=1, sensors=("PS2",))[0].title == "Valve"


def test_hashing_embedder_is_unit_length_offline_and_matches_word_parts():
    e = HashingEmbedder()
    v1, v2, v3 = e.embed(["pump vibration", "pump vibrating hard", "chocolate cake recipe"])
    assert abs(cosine(v1, v1) - 1) < 1e-9 and cosine(v1, v2) > cosine(v1, v3)


def test_make_embedder_choices():
    assert make_embedder("none") is None and make_embedder("hashing").name == "hashing"
    try:
        make_embedder("bogus")
    except ValueError as err:
        assert "choose from" in str(err)
    else:
        raise AssertionError


def test_real_runbooks_work_in_hybrid_mode():
    store = RunbookStore.from_folder(Path(RUNBOOK_ROOT) / "water", HashingEmbedder())
    assert store.retrieve("blocked strainer low flow line", k=2)


def test_router_accepts_an_embedder():
    router = build_router(None, ListDataSource([]), embedder=HashingEmbedder())
    assert router.agents["water"].line_agent.runbooks.embedder is not None


def test_cache_embeds_each_text_once_and_survives_restart(tmp_path):
    from agents.embeddings import CachedEmbedder
    class Counting(Meaning):
        n = 0
        model = "m1"
        def embed(self, texts):
            Counting.n += len(texts)
            return super().embed(texts)
    first = CachedEmbedder(Counting(), tmp_path)
    first.embed(["pump shaking", "gas leak"]); first.embed(["pump shaking"])
    assert Counting.n == 2
    again = CachedEmbedder(Counting(), tmp_path)           # a new start-up reads the file
    assert again.embed(["gas leak", "pump shaking"]) == first.embed(["gas leak", "pump shaking"]) and Counting.n == 2
    again.embed(["new runbook"]); assert Counting.n == 3     # only the new text costs anything


def test_cache_is_separate_per_model(tmp_path):
    from agents.embeddings import CachedEmbedder
    a, b = Meaning(), Meaning(); a.model, b.model = "m1", "m2"
    assert CachedEmbedder(a, tmp_path)._path != CachedEmbedder(b, tmp_path)._path


def test_auto_without_key_or_fastembed_is_bm25_only(monkeypatch):
    import agents.embeddings as E
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.setattr("agents.env.load_env", lambda *a, **k: None)
    monkeypatch.setattr(E, "FastEmbedder", lambda *a, **k: (_ for _ in ()).throw(ImportError()))
    assert E._auto() is None


def test_if_indexing_fails_the_store_works_with_words_only():
    class Dead:
        name = "dead"
        def embed(self, texts):
            raise RuntimeError("429 too many requests")
    store = RunbookStore(BOOKS, Dead())
    assert store.embedder is None and store.retrieve("methane detector", k=1)[0].title == "Gas leak"
