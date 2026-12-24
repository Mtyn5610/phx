# Phoenix Python client

This development client works locally without a hosted model. Install the tested
dependencies, then run:

```sh
python -m venv .venv
# activate the virtual environment appropriate to your operating system
python -m pip install -r requirements.txt
python main_client.py
```

It prompts for a vault passphrase, keeps notes/history encrypted locally, and
uses a bounded rule-based multi-turn demonstration (not a general LLM).
Use `--vault` to choose another file. Never reuse the old demo passphrase.
For optional Python execution, install Docker, build the local sandbox image
(`docker build -t phoenix-sandbox:local sandbox`), then run
`python main_client.py --run-python path/to/reviewed.py`. No host fallback.

`api_client.py` provides explicit authenticated API calls, including wallet claim
messages and ciphertext-only backup synchronization. It does not send transactions.
See [PROVIDERS.md](PROVIDERS.md) and [VAULT.md](VAULT.md) before connecting external services.
