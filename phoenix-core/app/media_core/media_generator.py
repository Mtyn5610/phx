from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Literal, Protocol, runtime_checkable
from uuid import uuid4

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
        opts = options or {}
        payload = (
            f"[PHONIX_LOCAL_MEDIA]\n"
            f"kind={kind}\n"
            f"prompt={prompt}\n"
            f"options={opts}\n"
        ).encode("utf-8")
        out.write_bytes(payload)
        return out


@dataclass
class MediaGenerationResult:
    request_id: str
    kind: MediaKind
    prompt: str
    file_path: Path
    created_at: str
    server_authorized: bool = True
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

        headers: dict[str, str] = {}
        if self.token:
            headers["Authorization"] = f"Bearer {self.token}"

        payload: dict[str, Any] = {
            "modality": kind,
            "prompt": cleaned_prompt,
        }
        if size_or_duration:
            payload["size_or_duration"] = size_or_duration

        try:
            with httpx.Client(timeout=self.timeout, trust_env=False) as client:
                resp = client.post(
                    f"{self.base_url}/media/authorize",
                    json=payload,
                    headers=headers,
                )
                if resp.status_code == 200:
                    data = resp.json()
                    if isinstance(data, dict):
                        if "status" in data:
                            allowed = data.get("status") == "authorized"
                        else:
                            allowed = bool(data.get("allowed", False))
                        reason = str(data.get("reason", data.get("detail", data.get("mode", ""))))
                        return allowed, reason
                    return True, ""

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
        self.provider = provider or DummyMediaProvider()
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
        authorized = True
        if enforce_server_policy:
            client = self.policy_client or ServerPolicyClient()
            size_opt = (options or {}).get("size_or_duration")
            ok, reason = client.check_media_permission(
                prompt=prompt,
                kind=kind,
                size_or_duration=str(size_opt) if size_opt else None,
            )
            if not ok:
                raise PermissionError(reason or "اجازه تولید محتوای چندرسانه‌ای صادر نشد.")
            authorized = True

        req_id = uuid4().hex[:12]
        ext = "png" if kind == "image" else "mp4"
        target_name = filename or f"{kind}_{req_id}.{ext}"
        out_path = self.output_dir / target_name

        saved_path = self.provider.generate(
            prompt=prompt,
            kind=kind,
            output_path=out_path,
            options=options,
        )

        created_at = datetime.now(timezone.utc).isoformat()
        meta = {
            "media_id": req_id,
            "kind": kind,
            "prompt": prompt,
            "file_path": str(saved_path),
            "created_at": created_at,
            "server_authorized": authorized,
        }

        self.memory.append_history(
            role="assistant",
            content=f"[{kind.upper()} GENERATED] {saved_path}",
            meta=meta,
        )
        self.memory.save()

        return MediaGenerationResult(
            request_id=req_id,
            kind=kind,
            prompt=prompt,
            file_path=saved_path,
            created_at=created_at,
            server_authorized=authorized,
            metadata=meta,
        )