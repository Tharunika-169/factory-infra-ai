import os
from types import SimpleNamespace as NS

import pytest

from agents.anthropic_llm import DEFAULT_MODEL, FALLBACK_BETA, AnthropicLLM


def reply(text="hi", stop="end_turn", extra=()):
    return NS(stop_reason=stop, content=[*extra, NS(type="text", text=text)])


class StubClient:
    """Pretends to be anthropic.Anthropic(); records what it was asked."""
    def __init__(self, response):
        self.calls = []
        outer = self

        class _M:
            def create(self, **kw):
                outer.calls.append(kw)
                return response
        self.messages = _M()
        self.beta = NS(messages=_M())


def test_prompt_goes_out_and_text_comes_back():
    stub = StubClient(reply("the answer"))
    assert AnthropicLLM(client=stub).complete("the question") == "the answer"
    call = stub.calls[0]
    assert call["messages"] == [{"role": "user", "content": "the question"}]
    assert call["model"] == DEFAULT_MODEL and call["max_tokens"] == 16000


def test_refusal_fallback_is_on_by_default():
    stub = StubClient(reply())
    AnthropicLLM(client=stub).complete("x")
    assert stub.calls[0]["betas"] == [FALLBACK_BETA] and stub.calls[0]["fallbacks"] == "default"


def test_fallback_can_be_turned_off():
    stub = StubClient(reply())
    AnthropicLLM(client=stub, fallbacks=False).complete("x")
    assert "fallbacks" not in stub.calls[0] and "betas" not in stub.calls[0]


def test_no_sampling_or_thinking_arguments_are_sent():
    stub = StubClient(reply())
    AnthropicLLM(client=stub).complete("x")
    assert not {"temperature", "top_p", "top_k", "thinking"} & set(stub.calls[0])


def test_only_text_blocks_are_returned():
    stub = StubClient(reply("answer", extra=[NS(type="thinking", thinking="hmm")]))
    assert AnthropicLLM(client=stub).complete("x") == "answer"


def test_a_refusal_becomes_an_empty_reply_so_the_agent_uses_its_backup():
    assert AnthropicLLM(client=StubClient(reply("no", stop="refusal"))).complete("x") == ""


def test_model_can_be_chosen_by_environment(monkeypatch):
    monkeypatch.setenv("FACTORY_LLM_MODEL", "claude-sonnet-5-5")
    stub = StubClient(reply())
    AnthropicLLM(client=stub).complete("x")
    assert stub.calls[0]["model"] == "claude-sonnet-5-5"


def test_a_refusal_leads_the_agent_to_a_code_only_report():
    from agents.data_source import ListDataSource
    from agents.router import build_router
    from detector.detector import detect
    from simulator.scenarios import run_scenario
    run = run_scenario("PWR-01", seed=0)
    llm = AnthropicLLM(client=StubClient(reply("no", stop="refusal")))
    reports = build_router(llm, ListDataSource(run.readings)).handle(detect(run.readings))
    assert len(reports) == 1 and not reports[0].llm_ok and reports[0].location == run.truth.location


@pytest.mark.skipif(not os.environ.get("ANTHROPIC_API_KEY"), reason="needs ANTHROPIC_API_KEY (live call, costs money)")
def test_live_real_llm_diagnoses_a_water_blockage():
    from agents.data_source import ListDataSource
    from agents.router import build_router
    from detector.detector import detect
    from simulator.scenarios import run_scenario
    run = run_scenario("WTR-01", seed=0)
    reports = build_router(AnthropicLLM(), ListDataSource(run.readings)).handle(detect(run.readings))
    r = reports[0]
    assert r.llm_ok and r.location == run.truth.location
    assert any(w in (r.root_cause + " ".join(r.recommended_steps)).lower() for w in ("strainer", "valve"))
