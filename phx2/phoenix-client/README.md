# Phoenix Python client

[راهنمای آفلاین پروژه](../phoenix-app/GUIDE_FA.md)

[Standalone offline Mini CLI and Windows quick start (فارسی)](MINI_LOCAL_FA.md) — run `python main_client.py mini work` without installing client packages.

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

## Optional local language model

The default remains rule-based. To enable general/coding chat, configure a
trusted **local-only** Ollama service on `127.0.0.1:11434`, disable its cloud
features (`OLLAMA_NO_CLOUD=1` or `disable_ollama_cloud` in the server
configuration; restart and verify the logs), and choose an already-installed
local model. See [Ollama local-only configuration](https://docs.ollama.com/faq).
Then run:

```sh
python main_client.py --local-model YOUR_INSTALLED_MODEL
```

The client asks for explicit session consent. Only recent accepted model chat
turns in this session are sent to the loopback service; the encrypted vault,
saved preferences and previous-session history are not automatically included by the
adapter. Avoid entering secrets in chat because current prompts are transmitted. `/reset` clears the in-memory session context, not the vault.
Model output is text only, passes the existing limited local guardrails, and
never authorizes tools or executes code. Requests are bounded, redirects and
environment proxies are disabled, and connection/format failures are explicit.
The application cannot independently verify whether a trusted local server is
forwarding requests; keep that service offline. Model quality, actual local
inference and comprehensive semantic moderation still require validation.

### Discover installed models before chat

After configuring the trusted service and installing weights separately, use:

```sh
python main_client.py --list-models
python main_client.py --local-model YOUR_INSTALLED_NAME --model-digest YOUR_EXPECTED_64_HEX_DIGEST
```

Discovery is read-only and requires consent; it does not open the vault or
download any models. Selection rejects absent names and optional digest
mismatches before opening the vault. The digest is **reported by Ollama**, not
a hash independently computed by Phoenix or a guarantee of offline processing.
Omitting the digest is allowed for development; pin a reviewed digest when
validating a model release. The selection check occurs at session startup.
Rename or replace a model only after ending the session. See [MODEL_PLAN_FA.md](MODEL_PLAN_FA.md).
