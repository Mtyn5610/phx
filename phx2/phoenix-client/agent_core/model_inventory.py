"""Read-only inventory of an explicitly trusted Ollama loopback runtime.

Metadata is reported by the runtime, not an attestation of model contents,
capability, licensing or offline operation. Never fetch or install weights.
"""
from dataclasses import dataclass
import json
import re

import httpx

from .local_model import ModelUnavailable, is_local_model_name


@dataclass(frozen=True)
class InstalledModel:
    name: str
    digest: str
    size_bytes: int


class ModelInventory:
    ENDPOINT = "http://127.0.0.1:11434/api/tags"
    MAX_BYTES = 256 * 1024
    MAX_MODELS = 256

    def __init__(self, *, transport: httpx.BaseTransport | None = None):
        self._transport = transport

    def installed(self, *, consent: bool = False) -> tuple[InstalledModel, ...]:
        """List eligible installed names; never send prompts or credentials."""
        if consent is not True:
            raise PermissionError("Local runtime discovery requires consent")
        try:
            with httpx.Client(timeout=httpx.Timeout(5.0, connect=2.0),
                              trust_env=False, follow_redirects=False,
                              transport=self._transport) as client:
                with client.stream("GET", self.ENDPOINT) as response:
                    if response.status_code != 200:
                        raise ModelUnavailable("Local model inventory unavailable")
                    data = bytearray()
                    for chunk in response.iter_bytes():
                        if len(chunk) > self.MAX_BYTES - len(data):
                            raise ModelUnavailable("Local model inventory too large")
                        data.extend(chunk)
            obj = json.loads(data)
            rows = obj.get("models") if isinstance(obj, dict) else None
            if not isinstance(rows, list) or len(rows) > self.MAX_MODELS:
                raise ModelUnavailable("Invalid local model inventory")
            models: dict[str, InstalledModel] = {}
            for row in rows:
                if not isinstance(row, dict):
                    raise ModelUnavailable("Invalid local model inventory")
                name = row.get("name")
                # Ignore remote/unsupported name syntax, including cloud tags.
                if not is_local_model_name(name):
                    continue
                if "model" in row and row["model"] != name:
                    raise ModelUnavailable("Inconsistent local model inventory")
                digest, size = row.get("digest"), row.get("size")
                if (not isinstance(digest, str)
                        or not re.fullmatch(r"[a-fA-F0-9]{64}", digest)
                        or type(size) is not int or not 0 < size < 2**63):
                    raise ModelUnavailable("Invalid local model metadata")
                item = InstalledModel(name, digest.lower(), size)
                if name in models and models[name] != item:
                    raise ModelUnavailable("Conflicting local model metadata")
                models[name] = item
            return tuple(models[name] for name in sorted(models))
        except (httpx.HTTPError, ValueError, TypeError, RecursionError):
            raise ModelUnavailable("Local model inventory unavailable") from None

    def select(self, name: str, *, expected_digest: str | None = None,
               consent: bool = False) -> InstalledModel:
        """Require an installed name; optionally compare a known manifest digest."""
        if not is_local_model_name(name):
            raise ValueError("Select an installed local model name, not a cloud model")
        if expected_digest is not None and (
            not isinstance(expected_digest, str)
            or not re.fullmatch(r"[a-fA-F0-9]{64}", expected_digest)
        ):
            raise ValueError("Expected digest must be 64 hexadecimal characters")
        models = {item.name: item for item in self.installed(consent=consent)}
        item = models.get(name)
        if item is None and ":" not in name:
            item = models.get(name + ":latest")
        if item is None:
            raise ModelUnavailable("Selected local model is not listed as installed")
        if expected_digest is not None and item.digest != expected_digest.lower():
            raise ModelUnavailable("Installed model digest does not match expected digest")
        return item
