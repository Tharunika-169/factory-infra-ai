"""Users for the report page: who may look, who may approve.

users.json (git-ignored) holds, per person:  {"name": ..., "role": "viewer"|"approver", "salt": hex, "hash": hex}
Only a PBKDF2 hash of each person's token is stored, never the token itself.
Create one with:  python -m scripts.add_user NAME --role approver   (prints the token ONCE)
"""
import hashlib
import hmac
import json
import secrets
from dataclasses import dataclass
from pathlib import Path

ROLES = ("viewer", "approver")
ITERATIONS = 100_000


def _hash(token: str, salt: bytes) -> str:
    return hashlib.pbkdf2_hmac("sha256", token.encode(), salt, ITERATIONS).hex()


@dataclass(frozen=True)
class User:
    name: str
    role: str

    @property
    def can_approve(self) -> bool:
        return self.role == "approver"


class UserStore:
    def __init__(self, path: str | Path):
        self.path = Path(path)
        self._rows = json.loads(self.path.read_text()) if self.path.exists() else []

    def add(self, name: str, role: str = "viewer") -> str:
        """Create a user and return their token (shown once, never stored)."""
        if role not in ROLES:
            raise ValueError(f"role must be one of {ROLES}")
        name = name.strip()
        if not name or any(r["name"] == name for r in self._rows):
            raise ValueError("name is empty or already used")
        token, salt = secrets.token_urlsafe(24), secrets.token_bytes(16)
        self._rows.append({"name": name, "role": role, "salt": salt.hex(), "hash": _hash(token, salt)})
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(json.dumps(self._rows, indent=2))
        self.path.chmod(0o600)
        return token

    def add_with_key(self, name: str, role: str, key: str) -> bool:
        """Create a user with a key YOU chose (used to set up a hosted site from a secret). False if the name exists."""
        if role not in ROLES:
            raise ValueError(f"role must be one of {ROLES}")
        if len(key) < 16:
            raise ValueError(f"the access key for {name!r} must be at least 16 characters")
        if any(r["name"] == name.strip() for r in self._rows):
            return False
        salt = secrets.token_bytes(16)
        self._rows.append({"name": name.strip(), "role": role, "salt": salt.hex(), "hash": _hash(key, salt)})
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(json.dumps(self._rows, indent=2))
        self.path.chmod(0o600)
        return True

    def bootstrap_from_env(self, value: str) -> int:
        """FACTORY_USERS="alice:approver:KEY1,vera:viewer:KEY2". Adds only people who do not exist yet."""
        added = 0
        for item in filter(None, (x.strip() for x in value.split(","))):
            name, role, key = (item.split(":", 2) + ["", ""])[:3]
            added += self.add_with_key(name, role, key)
        return added

    def check(self, token: str) -> User | None:
        for r in self._rows:
            if token and hmac.compare_digest(_hash(token, bytes.fromhex(r["salt"])), r["hash"]):
                return User(r["name"], r["role"])
        return None

    def __len__(self) -> int:
        return len(self._rows)
