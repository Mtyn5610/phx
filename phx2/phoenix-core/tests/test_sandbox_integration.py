import os
from pathlib import Path
import pytest


@pytest.mark.skipif(os.environ.get("PHOENIX_TEST_DOCKER") != "1", reason="requires explicitly built local Docker image")
def test_real_docker_sandbox(monkeypatch):
    client = Path(__file__).resolve().parents[2] / "phoenix-client"
    monkeypatch.syspath_prepend(str(client))
    from agent_core.coding_sandbox import LocalCodingSandbox
    result = LocalCodingSandbox(timeout_seconds=20).run_python("print(6 * 7)")
    assert result.success, result.stderr
    assert result.stdout.strip() == "42"
    info = LocalCodingSandbox(timeout_seconds=20).run_python(
        "import os; print(os.getuid()); print(','.join(sorted(os.listdir('/sys/class/net'))))")
    assert info.success, info.stderr
    assert info.stdout.splitlines() == ["65534", "lo"]
    timeout = LocalCodingSandbox(timeout_seconds=3).run_python("import time; time.sleep(20)")
    assert not timeout.success and "timed out" in timeout.stderr
