import argparse
import sys
from getpass import getpass
from pathlib import Path

# A source checkout has no verified revision unless stamped by native CI.
if __name__ == "__main__" and sys.argv[1:] == ["--version"]:
    import re
    revision = ""
    if not re.fullmatch("[0-9a-f]{40}", revision) or revision == "0" * 40:
        revision = "unknown-development"
    print("Phoenix CLI", revision)
    raise SystemExit(0)

if __name__ == "__main__" and sys.argv[1:2] == ["backup"]:
    from recovery import run
    raise SystemExit(run(sys.argv[2:]))

# The one-shot Mini client needs neither vault dependencies nor a passphrase.
if __name__ == "__main__" and sys.argv[1:2] == ["mini"]:
    from mini_client import run
    raise SystemExit(run(sys.argv[2:]))

from agent_core import LocalCodingSandbox, PhoenixClientAgent
from agent_core.local_model import LocalModelClient, ModelUnavailable
from agent_core.model_inventory import ModelInventory
from client_privacy.vault import VaultConflict
from client_privacy import LocalPrivacyVault, PhoenixLocalMemory


def main() -> None:
    parser = argparse.ArgumentParser(description="Phoenix offline development client",
                                     epilog="For standalone skills run main_client.py mini --help")
    parser.add_argument("--vault", type=Path, default=Path.home()/".phoenix"/"vault.enc")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--run-python", type=Path, help="Run selected source in the restricted Docker runner")
    mode.add_argument("--local-model", help="Use an already-installed local Ollama model (opt-in)")
    mode.add_argument("--list-models", action="store_true", help="Inspect installed local model metadata")
    parser.add_argument("--model-digest", help="Expected 64-character manifest digest for --local-model")
    args = parser.parse_args()
    if args.model_digest is not None and not args.local_model:
        parser.error("--model-digest requires --local-model")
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
    if args.list_models or args.local_model:
        print("Only use a trusted loopback Ollama server with cloud features disabled.")
        if args.local_model:
            print("Current-session chat turns will be sent; vault history is not included. Do not enter secrets.")
        else:
            print("Read-only model metadata discovery; no prompts or vault contents are sent.")
        if input("I configured local-only mode and consent to model requests. [yes/no] ").strip().lower() != "yes":
            print("Cancelled.")
            return
        inventory = ModelInventory()
        try:
            if args.list_models:
                models = inventory.installed(consent=True)
                if not models:
                    print("No eligible installed local models reported.")
                for model in models:
                    print(f"{model.name}  {model.size_bytes} bytes  {model.digest}")
                return
            selected = inventory.select(args.local_model, expected_digest=args.model_digest,
                                        consent=True)
            local_model = LocalModelClient(selected.name)
            print(f"Selected {selected.name} (reported manifest: {selected.digest})")
        except (ValueError, ModelUnavailable) as exc:
            parser.error(str(exc))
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
        try:
            result = agent.handle_turn(prompt)
        except VaultConflict:
            print("Vault busy or changed. Reopen the latest vault before retrying.")
            raise SystemExit(2) from None
        print("فونیکس:", result.response_text)


if __name__ == "__main__":
    main()
