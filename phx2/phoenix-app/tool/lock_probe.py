"""Independent two-process probe on a disposable local file."""
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
from contextlib import contextmanager


@contextmanager
def hold(path):
    with path.open("a+b") as stream:
        stream.seek(0)
        if os.name == "nt":
            import msvcrt
            msvcrt.locking(stream.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl
            fcntl.lockf(stream, fcntl.LOCK_EX | fcntl.LOCK_NB, 1)
        yield


def check(cmd, expected):
    result = subprocess.run([*cmd, "try"], capture_output=True, text=True,
                            check=True, timeout=30)
    assert result.stdout.strip() == expected, result.stdout


def probe(folder):
    path = Path(folder) / "synthetic.enc.phoenix-lock"
    cmd = ([sys.executable, __file__] if "--python-only" in sys.argv else
           [shutil.which("dart"), str(Path(__file__).with_suffix(".dart"))])
    cmd.append(str(path) if "--python-only" in sys.argv else str(path.with_suffix("")))
    check(cmd, "held")
    with hold(path):
        check(cmd, "busy")
    with subprocess.Popen([*cmd, "hold"], stdin=subprocess.PIPE,
                          stdout=subprocess.PIPE, text=True) as child:
        try:
            assert child.stdout.readline().strip() == "held"
            try:
                with hold(path):
                    raise AssertionError("simultaneous holders")
            except (PermissionError, BlockingIOError):
                pass
        finally:
            child.communicate("\n", timeout=15)
        assert child.returncode == 0
    with hold(path):
        pass
    assert path.stat().st_size == 0
    print("Exclusive byte 0, both directions and release passed", sys.platform)


if __name__ == "__main__":
    if sys.argv[-1] in ("hold", "try"):
        try:
            with hold(Path(sys.argv[1])):
                print("held", flush=True)
                if sys.argv[-1] == "hold":
                    input()
        except (PermissionError, BlockingIOError):
            print("busy")
    else:
        with tempfile.TemporaryDirectory() as tmp:
            probe(tmp)
