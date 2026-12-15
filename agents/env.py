"""Tiny .env loader (no extra package). Lines look like NAME=value; '#' starts a comment.

Variables already set in the real environment win over the file.
"""
import os
from pathlib import Path


def load_env(path: str | Path = ".env") -> list[str]:
    """Load NAME=value pairs into os.environ. Returns the names that were set."""
    p = Path(path)
    if not p.is_file():
        return []
    loaded = []
    for line in p.read_text().splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        name, value = line.split("=", 1)
        name, value = name.strip().removeprefix("export ").strip(), value.strip().strip("'\"")
        if name and value and name not in os.environ:
            os.environ[name] = value
            loaded.append(name)
    return loaded
