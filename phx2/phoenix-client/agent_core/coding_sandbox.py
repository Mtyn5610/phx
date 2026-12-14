import subprocess
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path


@dataclass
class SandboxExecutionResult:
    success: bool
    stdout: str
    stderr: str
    return_code: int


class LocalCodingSandbox:
    """اجرای ایمن اسکریپت‌های پایتون در پوشه موقت با سقف زمان اجرا"""

    def __init__(self, timeout_seconds: int = 8) -> None:
        self.timeout_seconds = timeout_seconds

    def run_python(self, code: str) -> SandboxExecutionResult:
        with tempfile.TemporaryDirectory() as tmpdir:
            script_path = Path(tmpdir) / "snippet.py"
            script_path.write_text(code, encoding="utf-8")
            try:
                proc = subprocess.run(
                    [sys.executable, "-I", str(script_path)],
                    capture_output=True,
                    text=True,
                    timeout=self.timeout_seconds,
                    cwd=tmpdir,
                )
                return SandboxExecutionResult(
                    success=proc.returncode == 0,
                    stdout=proc.stdout,
                    stderr=proc.stderr,
                    return_code=proc.returncode,
                )
            except subprocess.TimeoutExpired:
                return SandboxExecutionResult(
                    success=False,
                    stdout="",
                    stderr=f"Execution timed out after {self.timeout_seconds}s.",
                    return_code=-1,
                )