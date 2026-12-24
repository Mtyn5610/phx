import argparse
from getpass import getpass
from pathlib import Path

from agent_core import LocalCodingSandbox, PhoenixClientAgent
from client_privacy import LocalPrivacyVault, PhoenixLocalMemory


def main() -> None:
    parser = argparse.ArgumentParser(description="Phoenix offline development client")
    parser.add_argument("--vault", type=Path, default=Path.home()/".phoenix"/"vault.enc")
    parser.add_argument("--run-python", type=Path, help="Run selected source in the restricted Docker runner")
    args = parser.parse_args()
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
    passphrase = getpass("Vault passphrase (not sent to server): ")
    vault = LocalPrivacyVault(passphrase=passphrase, storage_path=args.vault)
    memory = PhoenixLocalMemory(vault=vault)
    agent = PhoenixClientAgent(memory=memory)
    print("فونیکس: موتور محلی آزمایشی؛ برای خروج /exit را وارد کنید.")
    while True:
        try:
            prompt = input("شما: ").strip()
        except (EOFError, KeyboardInterrupt):
            break
        if prompt == "/exit":
            break
        if not prompt or len(prompt) > 2000:
            print("متن باید بین ۱ تا ۲۰۰۰ کاراکتر باشد.")
            continue
        result = agent.handle_turn(prompt)
        print("فونیکس:", result.response_text)


if __name__ == "__main__":
    main()
