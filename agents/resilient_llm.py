"""ResilientLLM: stops hammering a provider that is down or rate-limited.

After `max_failures` errors in a row the circuit OPENS: for `cooldown_s` seconds complete() raises
at once (no waiting, no quota burned) and the agents fall back to code-only reports, which they
already do when the LLM fails. After the cooldown one call is let through (half-open); success closes
the circuit again. A `clock` can be passed so tests need no sleeping.
"""
import time
from typing import Callable

from agents.llm import LLM


class CircuitOpen(RuntimeError):
    pass


class ResilientLLM:
    def __init__(self, inner: LLM, max_failures: int = 3, cooldown_s: float = 300.0,
                 clock: Callable[[], float] = time.monotonic):
        self.inner, self.max_failures, self.cooldown_s, self.clock = inner, max_failures, cooldown_s, clock
        self.failures = 0
        self.opened_at: float | None = None

    @property
    def is_open(self) -> bool:
        return self.opened_at is not None and self.clock() - self.opened_at < self.cooldown_s

    def complete(self, prompt: str) -> str:
        if self.is_open:
            raise CircuitOpen(f"LLM paused after {self.failures} failures; retrying in "
                              f"{int(self.cooldown_s - (self.clock() - self.opened_at))} s")
        try:
            text = self.inner.complete(prompt)
        except Exception:
            self.failures += 1
            if self.failures >= self.max_failures:
                self.opened_at = self.clock()
            raise
        self.failures, self.opened_at = 0, None
        return text
