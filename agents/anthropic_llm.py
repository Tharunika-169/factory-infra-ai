"""The real LLM: Claude through the official Anthropic SDK.

Same tiny interface as FakeLLM, complete(prompt) -> text, so nothing else changes.

Credentials are NOT in the code. The SDK reads them from the environment:
    export ANTHROPIC_API_KEY=...        (or sign in once with: ant auth login)
Model: claude-opus-5-5 by default; override with FACTORY_LLM_MODEL.

Notes (current API rules for this model):
  - no `thinking`, `temperature` or `top_p` arguments are sent (thinking is always on,
    sampling arguments are rejected);
  - refusals: the server may decline a request; with `fallbacks` on, the API retries it
    on a fallback model by itself. If the final answer is still a refusal we return ""
    so the agent treats it as an unusable reply and uses its backup report.
"""
import os

DEFAULT_MODEL = "claude-opus-5-5"
FALLBACK_BETA = "server-side-fallback-2026-07-01"


class AnthropicLLM:
    def __init__(self, model: str | None = None, max_tokens: int = 16000,
                 fallbacks: bool = True, client=None):
        self.model = model or os.environ.get("FACTORY_LLM_MODEL", DEFAULT_MODEL)
        self.max_tokens, self.fallbacks = max_tokens, fallbacks
        if client is None:
            import anthropic            # imported here so the rest of the project works without it
            client = anthropic.Anthropic()
        self.client = client

    def complete(self, prompt: str) -> str:
        request = dict(model=self.model, max_tokens=self.max_tokens,
                       messages=[{"role": "user", "content": prompt}])
        if self.fallbacks:
            response = self.client.beta.messages.create(
                betas=[FALLBACK_BETA], fallbacks="default", **request)
        else:
            response = self.client.messages.create(**request)
        if response.stop_reason == "refusal":
            return ""
        return "".join(b.text for b in response.content if b.type == "text")

