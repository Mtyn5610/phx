from datetime import datetime, timezone
from fastapi import APIRouter, Depends, HTTPException, status

from app.auth import get_current_user
from app.guardrails import guardrails
from app.i18n import get_lang, get_msg
from app.models import User
from app.schemas import MediaGenerateRequest

router = APIRouter(prefix="/media", tags=["Stateless Media Gateway"])

_free_media_usage: dict[int, int] = {}
FREE_MEDIA_LIMIT = 2


def _as_utc(dt: datetime | None) -> datetime | None:
    if dt is None:
        return None
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def enforce_subscription_expiration(user: User) -> None:
    """اگر کاربر تاریخ انقضای اشتراک داشته و گذشته باشد، خطای 403 می‌دهد."""
    expires_at = _as_utc(getattr(user, "subscription_expires_at", None))
    if expires_at is not None and expires_at <= datetime.now(timezone.utc):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail={
                "error_code": "subscription_expired",
                "category": "billing",
                "message": "اشتراک شما منقضی شده است. برای تولید رسانه اشتراک را تمدید کنید.",
            },
        )


@router.post("/authorize")
async def authorize_media_generation(
    body: MediaGenerateRequest,
    current_user: User = Depends(get_current_user),
    lang: str = Depends(get_lang),
):
    await guardrails.enforce(body.prompt, lang)
    enforce_subscription_expiration(current_user)

    if current_user.is_subscribed:
        return {
            "status": "authorized",
            "mode": "unlimited_subscribed",
            "modality": body.modality,
            "privacy_mode": "stateless_client_storage_only",
        }

    used = _free_media_usage.get(current_user.id, 0)
    if used >= FREE_MEDIA_LIMIT:
        raise HTTPException(
            status_code=403,
            detail=await get_msg("subscription_required_media", lang),
        )

    _free_media_usage[current_user.id] = used + 1
    return {
        "status": "authorized",
        "mode": "free_tier",
        "modality": body.modality,
        "remaining_free_media": FREE_MEDIA_LIMIT - (used + 1),
    }