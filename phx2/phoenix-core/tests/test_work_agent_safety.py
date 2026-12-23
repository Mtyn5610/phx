import os

import pytest

import work_agent


def test_run_test_tool_never_uses_shell(monkeypatch):
    captured = {}

    class Result:
        returncode = 0
        stdout = "ok"
        stderr = ""

    def fake_run(argv, **kwargs):
        captured["argv"] = argv
        captured.update(kwargs)
        return Result()

    monkeypatch.setattr(work_agent.subprocess, "run", fake_run)
    result = work_agent.run_test_tool("pytest -q")

    assert "[EXIT=0]" in result
    assert captured["shell"] is False
    assert captured["argv"] == [work_agent.sys.executable, "-m", "pytest", "-q"]


@pytest.mark.parametrize(
    "command",
    [
        "pytest; echo compromised",
        "pytest && whoami",
        "python -c 'import os; os.remove(\"important\")'",
        "bash -c id",
        "pytest | cat",
    ],
)
def test_run_test_tool_rejects_shell_injection(monkeypatch, command):
    def unexpected_run(*args, **kwargs):
        pytest.fail("subprocess must not run for a rejected command")

    monkeypatch.setattr(work_agent.subprocess, "run", unexpected_run)
    assert work_agent.run_test_tool(command).startswith("[RUN_BLOCKED]")


def test_safe_path_rejects_symlink_escape(tmp_path, monkeypatch):
    root = tmp_path / "project"
    outside = tmp_path / "outside"
    root.mkdir()
    outside.mkdir()
    (outside / "secret.txt").write_text("secret", encoding="utf-8")
    link = root / "linked"
    try:
        link.symlink_to(outside, target_is_directory=True)
    except (OSError, NotImplementedError):
        pytest.skip("symlinks are unavailable on this platform")

    monkeypatch.setattr(work_agent, "PROJECT_ROOT", str(root))
    assert work_agent.safe_path("linked/secret.txt") is None
    assert work_agent.safe_path("inside.txt") == os.path.join(str(root), "inside.txt")
