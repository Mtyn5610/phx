import asyncio

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth import create_access_token, get_current_user, hash_password, verify_password
from app.database import get_db
from app.i18n import get_lang, get_msg
from app.models import User
from app.schemas import TokenResponse, UserLoginRequest, UserRegisterRequest, UserStatusResponse

router = APIRouter(prefix="/auth", tags=["Authentication"])


@router.post("/register", response_model=TokenResponse, status_code=status.HTTP_201_CREATED)
async def register_user(
    body: UserRegisterRequest,
    db: AsyncSession = Depends(get_db),
    lang: str = Depends(get_lang),
):
    existing = await db.execute(select(User).where(User.email == body.email.lower()))
    if existing.scalar_one_or_none():
        raise HTTPException(status_code=400, detail=await get_msg("email_exists", lang))

    password_hash = await asyncio.to_thread(hash_password, body.password)
    user = User(email=body.email.lower(), hashed_password=password_hash)
    db.add(user)
    try:
        await db.commit()
    except IntegrityError:
        await db.rollback()
        raise HTTPException(status_code=400, detail=await get_msg("email_exists", lang))
    await db.refresh(user)
    return TokenResponse(access_token=create_access_token(user.id))


@router.post("/login", response_model=TokenResponse)
async def login_user(
    body: UserLoginRequest,
    db: AsyncSession = Depends(get_db),
    lang: str = Depends(get_lang),
):
    result = await db.execute(select(User).where(User.email == body.email.lower()))
    user = result.scalar_one_or_none()
    if not user or not await asyncio.to_thread(verify_password, body.password, user.hashed_password):
        raise HTTPException(status_code=401, detail=await get_msg("invalid_credentials", lang))

    return TokenResponse(access_token=create_access_token(user.id))


@router.get("/me", response_model=UserStatusResponse)
async def get_me(current_user: User = Depends(get_current_user)):
    return UserStatusResponse(
        id=current_user.id,
        email=current_user.email,
        is_subscribed=current_user.is_subscribed,
        subscription_expires_at=current_user.subscription_expires_at,
    )