import argparse
from getpass import getpass
from pathlib import Path

from agent_core import LocalCodingSandbox, PhoenixClientAgent
from agent_core.local_model import LocalModelClient
from client_privacy import LocalPrivacyVault, PhoenixLocalMemory


def main() -> None:
    parser = argparse.ArgumentParser(description="Phoenix offline development client")
    parser.add_argument("--vault", type=Path, default=Path.home()/".phoenix"/"vault.enc")
    parser.add_argument("--run-python", type=Path, help="Run selected source in the restricted Docker runner")
    parser.add_argument("--local-model", help="Use an already-installed local Ollama model (opt-in)")
    args = parser.parse_args()
    if args.run_python and args.local_model:
        parser.error("Select either --run-python or --local-model")
    if args.run_python:
        if not args.run_python.is_file() or args.run_python.stat().st_size > LocalCodingSandbox.MAX_CODE_BYTES:
            parser.error("Select a small Python source file")
        if input("Run this selected code in a restricted Docker container? [yes/no] ").strip().lower() != "yes":
            print("Cancelled.")
            return
        result = LocalCodingSandbox().run_python(args.run_python.read_text(encoding="utf-8"))
        print(result.stdout)
        if not result.success:
            print(result.stderr)
        return
    local_model = None
    if args.local_model:
        try:
            local_model = LocalModelClient(args.local_model)
        except ValueError as exc:
            parser.error(str(exc))
        print("Only use a trusted loopback Ollama server with cloud features disabled.")
        print("Current-session chat turns will be sent; vault history is not included. Do not enter secrets.")
        if input("I configured local-only mode and consent to model requests. [yes/no] ").strip().lower() != "yes":
            print("Cancelled.")
            return
    passphrase = getpass("Vault passphrase (not sent to server): ")
    vault = LocalPrivacyVault(passphrase=passphrase, storage_path=args.vault)
    memory = PhoenixLocalMemory(vault=vault)
    agent = PhoenixClientAgent(memory=memory, local_model=local_model)
    mode = "مدل محلی انتخاب‌شده" if local_model else "موتور قاعده‌محور آزمایشی"
    print(f"فونیکس: {mode}؛ /exit خروج، /reset پاک کردن زمینه این نشست.")
    while True:
        try:
            prompt = input("شما: ").strip()
        except (EOFError, KeyboardInterrupt):
            break
        if prompt == "/exit":
            break
        if prompt == "/reset":
            agent.reset_session_context()
            print("زمینه این نشست پاک شد؛ خزانه محلی تغییر نکرد.")
            continue
        if not prompt or len(prompt) > 2000:
            print("متن باید بین ۱ تا ۲۰۰۰ کاراکتر باشد.")
            continue
        result = agent.handle_turn(prompt)
        print("فونیکس:", result.response_text)


if __name__ == "__main__":
    main()
