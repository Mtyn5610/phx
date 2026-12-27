"""Process boundaries, synthetic environment only. Never use the checkout dotenv."""
import os
from pathlib import Path
import secrets
import subprocess
import sys

import pytest

ROOT = Path(__file__).resolve().parents[1]
MARKER = "synthetic-private-marker"
EXAMPLE = next(line.split("=", 1)[1] for line in (ROOT / ".env.example").read_text().splitlines()
               if line.startswith("JWT_SECRET_KEY="))


def invoke(folder, text, *, startup=False, guard=False):
    env = {"PYTHONPATH": str(ROOT), "PYTHONUTF8": "1"}
    if startup:
        (folder / ".env").write_text(text, encoding="utf8")
        args = ["-c", "import app.main"]
    else:
        (folder / "selected").write_text(text, encoding="utf8")
        env["JWT_SECRET_KEY"] = secrets.token_urlsafe(48)
        (folder / ".env").write_text("JWT_ALGORITHM=none\n", encoding="utf8")
        args = ["-m", "app.config", "--check", "selected"]
    if guard:
        (folder / "sitecustomize.py").write_text("""
import sys
def guard(event, args):
    if event.startswith(('socket.', 'sqlite3.connect', 'smtplib.', 'subprocess.')):
        raise SystemExit(91)
sys.addaudithook(guard)
""", encoding="utf8")
        env["PYTHONPATH"] = str(folder) + os.pathsep + str(ROOT)
    result = subprocess.run([sys.executable, "-B", *args], env=env, cwd=folder,
                            capture_output=True, text=True, timeout=25)
    for value in [MARKER, EXAMPLE, env.get("JWT_SECRET_KEY"), *[
            line.partition("=")[2] for line in text.splitlines() if line.startswith("JWT_SECRET_KEY=")]]:
        if value and len(value) > 10:
            assert value not in result.stdout + result.stderr
    return result


@pytest.mark.parametrize("secret", [EXAMPLE, "x"*32, "abcd"*10, " " * 33, "changeme"*6,
                                     "ci-only-secret-key-with-at-least-32-characters"])
def test_unsafe_secret(tmp_path, secret):
    result = invoke(tmp_path, f'JWT_SECRET_KEY="{secret}"')
    assert result.returncode == 2 and "JWT_SECRET_KEY" in result.stderr


def test_file_only_and_no_connections(tmp_path):
    assert invoke(tmp_path, "PROJECT_NAME=fixture").returncode == 2
    valid = f"JWT_SECRET_KEY={secrets.token_urlsafe(48)}\n"
    for algorithm in ("HS256", "HS384", "HS512"):
        config = valid + f"JWT_ALGORITHM={algorithm}\nDATABASE_URL=sqlite+aiosqlite:///never.db\n"
        assert invoke(tmp_path, config, guard=True).returncode == 0
    assert not (tmp_path / "never.db").exists()
    for bad in ["JWT_ALGORITHM=none", "JWT_ALGORITHM=RS256", "ACCESS_TOKEN_EXPIRE_MINUTES=0",
                "ACCESS_TOKEN_EXPIRE_MINUTES=-1", "ACCESS_TOKEN_EXPIRE_MINUTES=525601",
                "REQUIRE_EMAIL_VERIFICATION=true", valid, "PROJECT_NAME=${PRIVATE}", MARKER + "=abc"]:
        assert invoke(tmp_path, valid + bad).returncode == 2


@pytest.mark.parametrize("config", ["", "JWT_SECRET_KEY=" + MARKER,
                                    "JWT_SECRET_KEY=REPLACED\nSIGNUP_FROM=" + MARKER,
                                    "JWT_SECRET_KEY=REPLACED\nDATABASE_URL=bad-" + MARKER])
def test_startup_traceback(tmp_path, config):
    text = (f"SIGNUP_SMTP_PASSWORD={MARKER}\nDATABASE_URL=postgresql+asyncpg://user:{MARKER}@localhost/dev\n"
            + config.replace("REPLACED", secrets.token_urlsafe(48)))
    result = invoke(tmp_path, text, startup=True)
    assert result.returncode != 0
    assert "RuntimeError: Missing or unsafe settings:" in result.stderr
    assert "input_value" not in result.stderr


def test_engine_initialization_error_is_fixed(tmp_path):
    text = (f"JWT_SECRET_KEY={secrets.token_urlsafe(48)}\n"
            f"DATABASE_URL=private_driver_marker://user:{MARKER}@localhost/dev")
    result = invoke(tmp_path, text, startup=True)
    assert result.returncode != 0
    assert "private_driver_marker" not in result.stderr
    assert "Cannot initialize Core database configuration" in result.stderr


def test_lifespan_failure_redacts_driver_error():
    import asyncio
    import traceback
    from unittest.mock import AsyncMock, patch
    from app.main import app, lifespan

    async def run():
        with patch("app.main.migrate", AsyncMock(side_effect=RuntimeError(MARKER))):
            with pytest.raises(RuntimeError, match="Core database startup failed") as error:
                async with lifespan(app):
                    pytest.fail("Unexpected startup")
            assert MARKER not in "".join(traceback.format_exception(error.value))

    asyncio.run(run())
