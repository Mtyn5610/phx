"""Run only as a standalone test. No production DB, sender or credentials."""
import asyncio
import os
from pathlib import Path
import socket
import sys
from tempfile import TemporaryDirectory

import uvicorn


async def smoke(folder):
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]/"phoenix-core"))
    os.environ.update(DATABASE_URL=f"sqlite+aiosqlite:///{folder}/test.db",
                      JWT_SECRET_KEY="synthetic-signup-fixture-only-no-real-key",
                      REQUIRE_EMAIL_VERIFICATION="true", SIGNUP_SMTP_HOST="smtp.invalid",
                      SIGNUP_SMTP_USER="fake", SIGNUP_SMTP_PASSWORD="fake",
                      SIGNUP_FROM="fixture@example.org")
    from app import signup
    from app.database import engine
    from app.main import app
    from app.migrate import migrate

    mailbox = []
    def fake(address, code):
        if address != "signup@example.org":
            raise ValueError("Unexpected recipient")
        mailbox.append(code)
    signup.deliver = fake
    await migrate(engine, upgrade=True)
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
        server = uvicorn.Server(uvicorn.Config(app, access_log=False, log_level="error"))
        task = asyncio.create_task(server.serve(sockets=[sock]))
        proc = None
        try:
            while not server.started:
                if task.done():
                    raise RuntimeError("Core startup failed")
                await asyncio.sleep(.05)
            proc = await asyncio.create_subprocess_exec(
                "dart", "tool/signup_smoke.dart", str(port), stdin=asyncio.subprocess.PIPE,
                stdout=asyncio.subprocess.PIPE)
            if await proc.stdout.readline() != b"READY\n" or len(mailbox) != 1:
                raise RuntimeError("Signup start failed")
            await proc.communicate((mailbox.pop()+"\n").encode())
            if proc.returncode:
                raise RuntimeError("Signup verification failed")
            print("Dart to temporary Core: start, rejection, finish, account and replay passed")
        finally:
            if proc and proc.returncode is None:
                proc.kill()
                await proc.wait()
            server.should_exit = True
            await task
            await engine.dispose()


if __name__ == "__main__":
    with TemporaryDirectory() as tmp:
        asyncio.run(asyncio.wait_for(smoke(tmp), timeout=60))
