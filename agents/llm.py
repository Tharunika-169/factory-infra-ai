"""The LLM, behind one tiny interface: complete(prompt) -> text.

Agents only call complete(). Tests plug in FakeLLM (no key, no cost, same answer
every time). A real provider class with the same method is added once chosen.
"""
from typing import Callable, Protocol


class LLM(Protocol):
    def complete(self, prompt: str) -> str: ...


class FakeLLM:
    """A stand-in LLM for tests.

    reply: a string (always returned), a list of strings (returned one by one,
           the last one repeats), or a function prompt -> string.
    Every prompt it receives is kept in self.prompts so tests can inspect it.
    """
    def __init__(self, reply: str | list[str] | Callable[[str], str]):
        self._reply = reply
        self.prompts: list[str] = []

    def complete(self, prompt: str) -> str:
        self.prompts.append(prompt)
        if callable(self._reply):
            return self._reply(prompt)
        if isinstance(self._reply, list):
            return self._reply[min(len(self.prompts), len(self._reply)) - 1]
        return self._reply
