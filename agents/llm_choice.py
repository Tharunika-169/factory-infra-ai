"""One place that turns a name (fake | open | groq | grok | real) into an LLM object."""
from agents.llm import FakeLLM

CHOICES = ["fake", "open", "ollama", "ollama-cloud", "openai", "gemma", "gemini", "openrouter", "groq", "grok", "real"]


def make_llm(name: str, agentic: bool = False, llm_led: bool = False):
    if name == "fake":
        from tests.fakes import diagnose_agentic, diagnose_boss, diagnose_generic
        if llm_led:
            return FakeLLM(diagnose_boss), "the FAKE LLM in boss mode (it searches the runbooks and reads the data itself)"
        if agentic:
            return FakeLLM(diagnose_agentic), "the FAKE LLM that investigates (asks two tool questions, then answers)"
        return FakeLLM(diagnose_generic), "the FAKE LLM (it copies from the prompt)"
    if name in ("open", "ollama", "ollama-cloud", "openai", "gemma", "gemini", "openrouter", "groq", "grok"):
        from agents.open_llm import OpenLLM
        llm = {"open": OpenLLM, "ollama": OpenLLM.ollama, "ollama-cloud": OpenLLM.ollama_cloud, "openai": OpenLLM.openai, "gemma": OpenLLM.gemma, "gemini": OpenLLM.gemini,
               "openrouter": OpenLLM.openrouter, "groq": OpenLLM.groq, "grok": OpenLLM.grok}[name]()
        return llm, f"{name}: {llm.model} at {llm.base_url}"
    if name == "real":
        from agents.anthropic_llm import AnthropicLLM
        llm = AnthropicLLM()
        return llm, f"Claude: {llm.model}"
    raise ValueError(f"unknown LLM {name!r}; choose from {CHOICES}")
