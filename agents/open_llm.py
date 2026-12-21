"""A free, open-source LLM behind the same interface: complete(prompt) -> text.

Talks to any server that speaks the common "OpenAI-compatible" chat API. That includes:
  - Ollama (runs open models such as Llama or Qwen on YOUR machine: free, no key,
    and the incident data never leaves the computer)  <- the default
  - free hosted tiers (Groq, OpenRouter, ...): set the three variables below.

Settings come from the environment (nothing secret is ever in the code):
    FACTORY_LLM_BASE_URL   default http://localhost:11434/v1   (Ollama)
    FACTORY_LLM_MODEL      default llama3.1
    FACTORY_LLM_API_KEY    only for hosted services; Ollama needs none

Uses only the standard library, so there is nothing extra to install.
"""
import json
import os
import time
import urllib.error
import urllib.request

DEFAULT_BASE_URL = "http://localhost:11434/v1"
DEFAULT_MODEL = "llama3.1"


class OpenLLM:
    def __init__(self, model: str | None = None, base_url: str | None = None,
                 api_key: str | None = None, timeout_s: float = 120, opener=None, retries: int = 3,
                 sleep=time.sleep):
        env = os.environ.get
        self.model = model or env("FACTORY_LLM_MODEL", DEFAULT_MODEL)
        self.base_url = (base_url or env("FACTORY_LLM_BASE_URL", DEFAULT_BASE_URL)).rstrip("/")
        self.api_key = api_key if api_key is not None else env("FACTORY_LLM_API_KEY", "")
        self.timeout_s = timeout_s
        self._open = opener or urllib.request.urlopen
        self.retries, self._sleep = retries, sleep

    def complete(self, prompt: str) -> str:
        body = json.dumps({"model": self.model, "temperature": 0,
                           "messages": [{"role": "user", "content": prompt}]}).encode()
        headers = {"Content-Type": "application/json", "User-Agent": "factory-infra-ai/1.0"}
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"
        request = urllib.request.Request(f"{self.base_url}/chat/completions", body, headers)
        for attempt in range(self.retries + 1):
            try:
                with self._open(request, timeout=self.timeout_s) as response:
                    data = json.loads(response.read())
                break
            except urllib.error.HTTPError as err:
                detail = err.read().decode(errors="replace")[:300]
                if err.code in (429, 500, 502, 503, 504) and attempt < self.retries:
                    wait = err.headers.get("retry-after") if err.headers else None
                    self._sleep(min(float(wait), 60) if wait and wait.replace(".", "").isdigit() else 2 ** attempt * 2)
                    continue          # busy or rate-limited: wait and try again
                raise RuntimeError(f"HTTP {err.code} from {self.base_url}: {detail}") from None
            except TimeoutError:                  # slow model: try again (once per retry) instead of giving up
                if attempt < self.retries:
                    continue
                raise
        return data["choices"][0]["message"].get("content") or ""

    @classmethod
    def grok(cls, model: str | None = None, **kw) -> "OpenLLM":
        """xAI's Grok. The key is read from XAI_API_KEY (never from the code)."""
        return cls(model=model or os.environ.get("FACTORY_LLM_MODEL", "grok-4"),
                   base_url="https://api.x.ai/v1",
                   api_key=os.environ.get("XAI_API_KEY", ""), **kw)

    @classmethod
    def groq(cls, model: str | None = None, **kw) -> "OpenLLM":
        """Groq (free tier, runs open models). The key is read from GROQ_API_KEY."""
        return cls(model=model or os.environ.get("FACTORY_LLM_MODEL", "openai/gpt-oss-120b"),
                   base_url="https://api.groq.com/openai/v1",
                   api_key=os.environ.get("GROQ_API_KEY", ""), **kw)

    @classmethod
    def gemini(cls, model: str | None = None, **kw) -> "OpenLLM":
        """Google Gemini (free tier via AI Studio). Key from GEMINI_API_KEY."""
        return cls(model=model or os.environ.get("FACTORY_LLM_MODEL", "gemini-2.5-flash"),
                   base_url="https://generativelanguage.googleapis.com/v1beta/openai",
                   api_key=os.environ.get("GEMINI_API_KEY", ""), **kw)

    @classmethod
    def openrouter(cls, model: str | None = None, **kw) -> "OpenLLM":
        """OpenRouter (many models, some free: names ending in ':free'). Key from OPENROUTER_API_KEY."""
        return cls(model=model or os.environ.get("FACTORY_LLM_MODEL", "openai/gpt-oss-120b:free"),
                   base_url="https://openrouter.ai/api/v1",
                   api_key=os.environ.get("OPENROUTER_API_KEY", ""), **kw)

    @classmethod
    def ollama(cls, model: str | None = None, **kw) -> "OpenLLM":
        """Ollama on this computer: free, no key, no daily limit, data never leaves the machine."""
        return cls(model=model or os.environ.get("FACTORY_LLM_MODEL", "llama3.1"),
                   base_url="http://localhost:11434/v1", api_key="", **kw)

    @classmethod
    def ollama_cloud(cls, model: str | None = None, **kw) -> "OpenLLM":
        """Ollama's hosted service (nothing to download). Key from OLLAMA_API_KEY (ollama.com > Settings > Keys)."""
        return cls(model=model or os.environ.get("FACTORY_LLM_MODEL", "gpt-oss:120b"),
                   base_url="https://ollama.com/v1",
                   api_key=os.environ.get("OLLAMA_API_KEY", ""), **kw)

    @classmethod
    def openai(cls, model: str | None = None, **kw) -> "OpenLLM":
        """OpenAI (the ChatGPT company). Paid API, separate from a ChatGPT subscription. Key from OPENAI_API_KEY."""
        return cls(model=model or os.environ.get("FACTORY_LLM_MODEL", "gpt-4o-mini"),
                   base_url="https://api.openai.com/v1",
                   api_key=os.environ.get("OPENAI_API_KEY", ""), **kw)

    @classmethod
    def gemma(cls, model: str | None = None, **kw) -> "OpenLLM":
        """Gemma: Google's OPEN-weights model, served free through the same AI Studio key (GEMINI_API_KEY)."""
        kw.setdefault("timeout_s", 300)          # Gemma can take 30-120 s for one answer
        return cls(model=model or os.environ.get("FACTORY_LLM_MODEL", "gemma-4-31b-it"),
                   base_url="https://generativelanguage.googleapis.com/v1beta/openai",
                   api_key=os.environ.get("GEMINI_API_KEY", ""), **kw)
