from agents.env import load_env


def test_loads_values_skips_comments_and_keeps_real_environment(tmp_path, monkeypatch):
    f = tmp_path / ".env"
    f.write_text("# note\nA_KEY=abc\nexport B_KEY='quoted'\nEMPTY=\nC_KEY=from_file\n")
    for n in ("A_KEY", "B_KEY", "EMPTY"):
        monkeypatch.delenv(n, raising=False)
    monkeypatch.setenv("C_KEY", "from_shell")
    assert sorted(load_env(f)) == ["A_KEY", "B_KEY"]
    import os
    assert os.environ["A_KEY"] == "abc" and os.environ["B_KEY"] == "quoted"
    assert os.environ["C_KEY"] == "from_shell" and "EMPTY" not in os.environ
    monkeypatch.delenv("A_KEY"); monkeypatch.delenv("B_KEY")


def test_missing_file_is_fine(tmp_path):
    assert load_env(tmp_path / "nope") == []
