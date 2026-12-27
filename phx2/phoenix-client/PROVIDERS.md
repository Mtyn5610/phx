# Provider contracts (steps 8–11)

All providers are explicitly configured; the repository contains no real API keys, models, or generated output.
- CoinGecko: market observation with source timestamp, no trading functionality. A demo key can be provided locally.
- NewsReader: operator-selected trusted HTTPS RSS/Atom feeds. Source links are preserved; feeds are not blindly trusted as instruction or factual proof.
- Vosk: optional offline local STT and wake-word adapter. Install a supported local model and the optional vosk package yourself. Mono PCM16 at 16 kHz; the microphone is **not** opened automatically. Model accuracy, battery, permissions and device background behavior are not tested.
- GatewayProvider: configure a trusted HTTPS endpoint and a local bearer credential. POST /image with prompt+size returns image/*; POST /video with prompt+duration_sec returns video/*; POST /tts with text+language+voice returns audio/*. This is a contract adapter, not a hosted model. The pipeline requires user consent and separate moderation; a trusted moderator must actually inspect the returned content. No real service has been configured.
- Educational search: YouTube Data API search for education-category videos with strict safe search, after explicit consent. Metadata links only; not a download. Category is not a credibility guarantee—review source and content.
- Social/email: pass a specific sender implementation only after configuring platform permissions. Drafts are immutable; approval and sending are separate explicit actions. Sending is single-attempt, with an idempotency key and process-local limits. A persistent outbox, platform-specific rate limits, and inbox connectors are still required for production.
- The API client keeps the bearer token in memory and requests exact payment claim messages; users sign in their existing wallet. No private keys are accepted by the client.

- Optional Ollama chat: explicit session consent plus an installed model and a trusted local-only loopback service at `127.0.0.1:11434`. No keys, tool calls, automatic model downloads or remote endpoint are accepted by the adapter. Disable the service's cloud features explicitly; a loopback URL is not itself proof of offline processing. Provider tests use mock HTTP responses.

- Optional multilingual offline STT: `VoskLanguageRouter({"fa": installed_fa_directory, "en": installed_en_directory})` selects the declared language, never silently falls back, checks bounded PCM16, lazily loads the requested model, and keeps one cached model. Use through MediaPipeline for consent. Configured directories are not proof of valid weights. See [model plan](MODEL_PLAN_FA.md).

[آزمون بی‌صدای Windows Desktop](WINDOWS_VOICE_FA.md)
