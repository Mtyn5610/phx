from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth import get_current_user
from app.database import get_db
from app.guardrails import guardrails
from app.i18n import get_lang, get_msg
from app.models import User
from app.quota import consume_quota
from app.schemas import MediaGenerateRequest

router = APIRouter(prefix="/media", tags=["Stateless Media Gateway"])

FREE_MEDIA_LIMIT = 2


@router.post("/authorize")
async def authorize_media_generation(
    body: MediaGenerateRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
    lang: str = Depends(get_lang),
):
    await guardrails.enforce(body.prompt, lang)
    # Expired subscriptions have the same remaining free quota as other non-subscribers.

    if current_user.is_subscribed:
        return {
            "status": "authorized",
            "mode": "unlimited_subscribed",
            "modality": body.modality,
            "privacy_mode": "stateless_client_storage_only",
        }

    used = await consume_quota(db, current_user.id, "media", FREE_MEDIA_LIMIT)
    if used is None:
        raise HTTPException(
            status_code=403,
            detail=await get_msg("subscription_required_media", lang),
        )

    return {
        "status": "authorized",
        "mode": "free_tier",
        "modality": body.modality,
        "remaining_free_media": FREE_MEDIA_LIMIT - used,
    }
