"""Opt-in adapter for a trusted, locally configured Ollama chat service.

The application never downloads a model or sends prompts to a remote URL.
Loopback alone does not prove that the local service is offline; the operator
must disable its cloud features and use an already installed local model.
"""

import json
import re
from typing import Any

import httpx


class ModelUnavailable(RuntimeError):
    """No usable model reply; deliberately contains no private input/output."""


def is_local_model_name(model: object) -> bool:
    """Restrict both discovery and chat to simple non-cloud model identifiers."""
    return (isinstance(model, str)
            and re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._:-]{0,127}", model) is not None
            and "cloud" not in model.casefold())


class LocalModelClient:
    ENDPOINT = "http://127.0.0.1:11434/api/chat"
    MAX_HISTORY_MESSAGES = 6
    MAX_PROMPT_CHARS = 2000
    MAX_REPLY_CHARS = 8000
    MAX_RESPONSE_BYTES = 256 * 1024
    SYSTEM_PROMPT = (
        "You are the Phoenix assistant. Respond in the user's language. "
        "Only provide text; never claim to have executed code, searched live "
        "sources, accessed private memory, or performed external actions. "
        "If data is missing, ask for clarification or state the limitation. "
        "Do not request passwords, private keys or authentication tokens."
    )

    def __init__(self, model: str, *, transport: httpx.BaseTransport | None = None):
        if not is_local_model_name(model):
            raise ValueError("Select an installed local model name, not a cloud model")
        self.model = model
        self._transport = transport

    def complete(self, messages: list[dict[str, str]]) -> str:
        # Only bounded, explicitly supplied current-session text. No vault,
        # tools, provider credentials or historical preferences in the payload.
        count = len(messages)
        if not 1 <= count <= self.MAX_HISTORY_MESSAGES + 1 or count % 2 == 0:
            raise ModelUnavailable("Invalid model context")
        checked: list[dict[str, str]] = []
        for i, message in enumerate(messages):
            role = "user" if i % 2 == 0 else "assistant"
            limit = self.MAX_PROMPT_CHARS if role == "user" else self.MAX_REPLY_CHARS
            if (not isinstance(message, dict) or message.get("role") != role
                    or not isinstance(message.get("content"), str)
                    or not 1 <= len(message["content"]) <= limit):
                raise ModelUnavailable("Invalid model context")
            checked.append({"role": role, "content": message["content"]})

        payload: dict[str, Any] = {
            "model": self.model,
            "messages": [{"role": "system", "content": self.SYSTEM_PROMPT}] + checked,
            "stream": False,
            "options": {"num_predict": 1024},
        }
        try:
            with httpx.Client(timeout=httpx.Timeout(60.0, connect=3.0),
                              trust_env=False, follow_redirects=False,
                              transport=self._transport) as client:
                with client.stream("POST", self.ENDPOINT, json=payload) as response:
                    if response.status_code != 200:
                        raise ModelUnavailable("Local model unavailable")
                    data = bytearray()
                    for chunk in response.iter_bytes():
                        if len(chunk) > self.MAX_RESPONSE_BYTES - len(data):
                            raise ModelUnavailable("Local model response too large")
                        data.extend(chunk)
            result = json.loads(data)
            if not isinstance(result, dict) or result.get("done") is not True:
                raise ModelUnavailable("Incomplete local model reply")
            message = result.get("message")
            if (not isinstance(message, dict) or message.get("role") != "assistant"
                    or message.get("tool_calls")):
                raise ModelUnavailable("Invalid local model reply")
            reply = message.get("content")
            if (not isinstance(reply, str) or not reply.strip()
                    or len(reply) > self.MAX_REPLY_CHARS):
                raise ModelUnavailable("Invalid local model reply")
            # Thinking traces and any unknown metadata are deliberately ignored.
            return reply.strip()
        except (httpx.HTTPError, ValueError, TypeError, RecursionError):
            raise ModelUnavailable("Local model unavailable") from None
