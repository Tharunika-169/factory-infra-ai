"""Sessions, login limits and set-up of users from a secret (groundwork for the public site)."""
import pytest

from agents.auth import LoginLimiter, Sessions
from agents.users import User, UserStore


def test_session_lives_until_it_expires_and_can_be_ended():
    now = [0.0]
    s = Sessions(ttl_s=100, clock=lambda: now[0])
    sid, sess = s.create(User("alan", "approver"))
    assert s.get(sid).user.name == "alan" and s.get(sid).csrf == sess.csrf and len(sid) > 30
    now[0] = 99
    assert s.get(sid)
    now[0] = 101
    assert s.get(sid) is None and s.get("nonsense") is None and s.get("") is None
    sid2, _ = s.create(User("vera", "viewer")); s.delete(sid2)
    assert s.get(sid2) is None


def test_every_session_gets_its_own_secret_values():
    s = Sessions()
    a, b = s.create(User("a", "viewer")), s.create(User("b", "viewer"))
    assert a[0] != b[0] and a[1].csrf != b[1].csrf


def test_login_is_blocked_after_too_many_wrong_keys_and_recovers():
    now = [0.0]
    lim = LoginLimiter(max_fails=3, lockout_s=60, clock=lambda: now[0])
    for _ in range(3):
        assert not lim.blocked("1.2.3.4"); lim.fail("1.2.3.4")
    assert lim.blocked("1.2.3.4") and not lim.blocked("9.9.9.9")
    now[0] = 61
    assert not lim.blocked("1.2.3.4")
    lim.fail("1.2.3.4"); lim.ok("1.2.3.4")
    assert not lim.blocked("1.2.3.4")


def test_users_can_be_created_from_a_secret_and_only_once(tmp_path):
    store = UserStore(tmp_path / "u.json")
    assert store.bootstrap_from_env("alice:approver:a-very-long-secret-key,vera:viewer:another-long-secret-key") == 2
    assert store.check("a-very-long-secret-key").name == "alice" and store.check("another-long-secret-key").role == "viewer"
    assert UserStore(tmp_path / "u.json").bootstrap_from_env("alice:approver:a-very-long-secret-key") == 0     # restart: no duplicates
    assert "a-very-long-secret-key" not in (tmp_path / "u.json").read_text()


@pytest.mark.parametrize("bad", ["bob:approver:short", "bob:boss:a-very-long-secret-key"])
def test_weak_keys_and_unknown_roles_are_refused(tmp_path, bad):
    with pytest.raises(ValueError):
        UserStore(tmp_path / "u.json").bootstrap_from_env(bad)
