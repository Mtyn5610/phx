import os
import re
import shutil
import subprocess
import threading
import uuid
from dataclasses import dataclass


@dataclass
class SandboxExecutionResult:
    success: bool
    stdout: str
    stderr: str
    return_code: int


class LocalCodingSandbox:
    """Run only in an explicitly installed restricted Docker container.

    No host-Python fallback. Containers are defense in depth, not a guarantee
    against a compromised runtime/kernel; do not use on sensitive host systems.
    """
    MAX_CODE_BYTES = 32 * 1024
    MAX_OUTPUT_BYTES = 64 * 1024

    def __init__(self, timeout_seconds: int = 8, image: str = "phoenix-sandbox:local") -> None:
        if not 1 <= timeout_seconds <= 60:
            raise ValueError("Invalid execution timeout")
        if not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9./:_@-]{0,255}", image):
            raise ValueError("Invalid sandbox image")
        self.timeout_seconds = timeout_seconds
        self.image = image

    def _command(self, docker: str, name: str) -> list[str]:
        return [
            docker, "--context", "default", "run", "--rm", "--pull=never", "-i",
            "--name", name, "--network=none", "--read-only",
            "--cap-drop=ALL", "--security-opt=no-new-privileges",
            "--pids-limit=32", "--memory=128m", "--memory-swap=128m", "--cpus=0.5",
            "--user=65534:65534", "--tmpfs=/tmp:rw,noexec,nosuid,nodev,size=16m",
            "--workdir=/tmp", "--log-driver=none",
            self.image, "python", "-I", "-",
        ]

    def run_python(self, code: str) -> SandboxExecutionResult:
        source = code.encode("utf-8")
        if not source or len(source) > self.MAX_CODE_BYTES:
            return SandboxExecutionResult(False, "", "Invalid or oversized source", -1)
        docker = shutil.which("docker")
        if not docker:
            return SandboxExecutionResult(False, "", "Docker sandbox unavailable; execution refused", -1)
        name = "phoenix-sandbox-" + uuid.uuid4().hex
        # Do not forward application credentials, proxy variables or DOCKER_HOST.
        env = {key: os.environ[key] for key in ("PATH", "HOME", "USERPROFILE", "SYSTEMROOT", "WINDIR")
               if key in os.environ}
        try:
            proc = subprocess.Popen(
                self._command(docker, name), stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                stderr=subprocess.PIPE, env=env, shell=False,
            )
        except OSError:
            return SandboxExecutionResult(False, "", "Docker sandbox unavailable; execution refused", -1)

        buffers = [bytearray(), bytearray()]
        truncated = threading.Event()

        def feed():
            try:
                proc.stdin.write(source)
                proc.stdin.close()
            except (OSError, ValueError):
                pass

        def drain(stream, buffer):
            try:
                while chunk := stream.read(4096):
                    remaining = self.MAX_OUTPUT_BYTES - len(buffer)
                    if len(chunk) > remaining:
                        truncated.set()
                    if remaining > 0:
                        buffer.extend(chunk[:remaining])
            except (OSError, ValueError):
                pass

        threads = [threading.Thread(target=feed, daemon=True),
                   threading.Thread(target=drain, args=(proc.stdout, buffers[0]), daemon=True),
                   threading.Thread(target=drain, args=(proc.stderr, buffers[1]), daemon=True)]
        for thread in threads:
            thread.start()
        timed_out = False
        try:
            proc.wait(timeout=self.timeout_seconds)
        except subprocess.TimeoutExpired:
            timed_out = True
            proc.kill()
            proc.wait(timeout=5)
        finally:
            # Killing the CLI is not sufficient to stop a container.
            try:
                subprocess.run([docker, "--context", "default", "rm", "-f", name],
                               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                               env=env, timeout=5, shell=False, check=False)
            except (OSError, subprocess.TimeoutExpired):
                pass
            for thread in threads:
                thread.join(timeout=1)

        stdout, stderr = (b.decode("utf-8", errors="replace") for b in buffers)
        if timed_out:
            return SandboxExecutionResult(False, stdout, "Execution timed out", -1)
        if truncated.is_set():
            return SandboxExecutionResult(False, stdout, "Output limit exceeded", -1)
        return SandboxExecutionResult(proc.returncode == 0, stdout, stderr, proc.returncode)
