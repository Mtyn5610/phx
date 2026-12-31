from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Literal, Protocol, runtime_checkable
from uuid import uuid4
from urllib.parse import urlsplit

import httpx

from app.client_privacy.local_memory import PhoenixLocalMemory

MediaKind = Literal["image", "video"]


@runtime_checkable
class BaseMediaProvider(Protocol):
    """رابط استاندارد موتورهای تولید تصویر یا ویدئو."""

    def generate(
        self,
        prompt: str,
        kind: MediaKind,
        output_path: str | Path,
        options: dict[str, Any] | None = None,
    ) -> Path:
        ...


class DummyMediaProvider:
    """
    موتور شبیه‌سازی‌شده برای تست جریان تولید تصویر/ویدئو و ذخیره‌سازی محلی
    پیش از اتصال به مدل یا API واقعی.
    """

    def generate(
        self,
        prompt: str,
        kind: MediaKind,
        output_path: str | Path,
        options: dict[str, Any] | None = None,
    ) -> Path:
        out = Path(output_path)
        out.parent.mkdir(parents=True, exist_ok=True)
        # Test fixture only. Do not write private prompts or pretend to create media.
        out.write_bytes(b"PHOENIX_TEST_FIXTURE_NOT_MEDIA\n")
        return out


@dataclass
class MediaGenerationResult:
    request_id: str
    kind: MediaKind
    prompt: str
    file_path: Path
    created_at: str
    server_authorized: bool = False
    metadata: dict[str, Any] = field(default_factory=dict)


class ServerPolicyClient:
    """
    بررسی سبک و بدون ذخیره تاریخچه با سرور (`phoenix-core`) برای guardrails و سهمیه/اشتراک.
    """

    def __init__(
        self,
        base_url: str = "http://127.0.0.1:8000",
        token: str | None = None,
        timeout: float = 10.0,
    ) -> None:
        parsed = urlsplit(base_url)
        if (parsed.scheme not in {"https", "http"} or not parsed.hostname
                or parsed.username is not None or parsed.password is not None
                or parsed.query or parsed.fragment):
            raise ValueError("Invalid media policy server URL")
        if parsed.scheme == "http" and parsed.hostname not in {"localhost", "127.0.0.1", "::1"}:
            raise ValueError("Remote media policy server must use HTTPS")
        self.base_url = base_url.rstrip("/")
        self.token = token
        self.timeout = timeout

    def check_media_permission(
        self,
        prompt: str,
        kind: MediaKind,
        size_or_duration: str | None = None,
    ) -> tuple[bool, str]:
        cleaned_prompt = prompt.strip()
        if len(cleaned_prompt) < 2:
            return False, "پرامپت تولید محتوا باید حداقل ۲ کاراکتر باشد."
        if len(cleaned_prompt) > 2000:
            return False, "طول پرامپت نباید از ۲۰۰۰ کاراکتر بیشتر باشد."

        if not self.token:
            return False, "Authentication is required for media authorization."
        headers = {"Authorization": f"Bearer {self.token}"}

        payload: dict[str, Any] = {
            "modality": kind,
            "prompt": cleaned_prompt,
        }
        if size_or_duration:
            payload["size_or_duration"] = size_or_duration

        try:
            with httpx.Client(timeout=self.timeout, trust_env=False, follow_redirects=False) as client:
                resp = client.post(
                    f"{self.base_url}/media/authorize",
                    json=payload,
                    headers=headers,
                )
                if resp.status_code == 200:
                    try:
                        data = resp.json()
                    except ValueError:
                        return False, "Invalid media authorization response"
                    if not isinstance(data, dict):
                        return False, "Invalid media authorization response"
                    allowed = (data.get("status") == "authorized" and data.get("modality") == kind)
                    reason = str(data.get("reason", data.get("detail", data.get("mode", ""))))
                    return allowed, reason

                if resp.status_code in (401, 402, 403, 422, 503):
                    try:
                        err_data = resp.json()
                        detail = err_data.get("detail", err_data) if isinstance(err_data, dict) else err_data
                    except ValueError:
                        detail = resp.text.strip() or f"وضعیت {resp.status_code} از سرور"
                    return False, f"خطای سرور ({resp.status_code}): {detail}"
        except httpx.HTTPError:
            return False, "ارتباط با سرور برای بررسی guardrails و سهمیه برقرار نشد. مطمئن شوید phoenix-core روشن است."

        return False, f"عدم تایید درخواست توسط سرور (کد {resp.status_code})."


class MediaPipeline:
    """
    هماهنگ‌کننده تولید تصویر و ویدئو در کلاینت با رعایت حریم خصوصی محلی.
    """

    def __init__(
        self,
        memory: PhoenixLocalMemory,
        provider: BaseMediaProvider | None = None,
        policy_client: ServerPolicyClient | None = None,
        output_dir: str | Path = "local_media_out",
    ) -> None:
        self.memory = memory
        self.provider = provider
        self.policy_client = policy_client
        self.output_dir = Path(output_dir)

    def generate_media(
        self,
        prompt: str,
        kind: MediaKind = "image",
        filename: str | None = None,
        options: dict[str, Any] | None = None,
        enforce_server_policy: bool = True,
    ) -> MediaGenerationResult:
        if kind not in {"image", "video"}:
            raise ValueError("Unsupported media kind")
        if self.provider is None:
            raise RuntimeError("No media provider configured")
        simulation = isinstance(self.provider, DummyMediaProvider)
        if (simulation and enforce_server_policy) or (not simulation and not enforce_server_policy):
            raise PermissionError("Dummy media is test-only; real providers require server authorization")

        req_id = uuid4().hex[:12]
        ext = "fixture" if simulation else ("png" if kind == "image" else "mp4")
        target_name = filename if filename is not None else f"{kind}_{req_id}.{ext}"
        if (not target_name or "/" in target_name or "\\" in target_name
                or ":" in target_name or "\0" in target_name
                or target_name in {".", ".."} or Path(target_name).suffix.lower() != f".{ext}"):
            raise ValueError("Media filename must be a basename with the expected extension")
        root = self.output_dir.resolve()
        root.mkdir(parents=True, exist_ok=True)
        out_path = root / target_name
        if out_path.exists() or out_path.is_symlink():
            raise FileExistsError("Media output already exists")

        authorized = False
        if enforce_server_policy:
            if self.policy_client is None:
                raise PermissionError("An authenticated media policy client is required")
            size_opt = (options or {}).get("size_or_duration")
            ok, reason = self.policy_client.check_media_permission(
                prompt=prompt,
                kind=kind,
                size_or_duration=str(size_opt) if size_opt else None,
            )
            if ok is not True:
                raise PermissionError(reason or "Media generation was not authorized")
            authorized = True

        # Providers are trusted local code, not sandboxed. The requested output
        # and returned path must stay in the selected output directory.
        saved_path = Path(self.provider.generate(
            prompt=prompt, kind=kind, output_path=out_path, options=options,
        ))
        if saved_path.resolve() != out_path or saved_path.is_symlink() or not saved_path.is_file():
            raise ValueError("Media provider returned an unexpected output path")

        created_at = datetime.now(timezone.utc).isoformat()
        meta = {
            "media_id": req_id,
            "kind": kind,
            "file_path": str(saved_path),
            "created_at": created_at,
            "server_authorized": authorized,
            "simulation": simulation,
        }
        if not simulation:
            # This memory is local only; it is not transmitted with authorization.
            meta["prompt"] = prompt
            self.memory.append_history(
                role="assistant", content=f"[{kind.upper()} GENERATED] {saved_path}", meta=meta,
            )
            self.memory.save()

        return MediaGenerationResult(
            request_id=req_id, kind=kind, prompt=prompt, file_path=saved_path,
            created_at=created_at, server_authorized=authorized, metadata=meta,
        )
