import asyncio

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app import signup
from app.config import settings
from app.auth import create_access_token, get_current_user, hash_password, verify_password
from app.auth_limits import AttemptRoute, reserve
from app.database import get_db
from app.i18n import get_lang, get_msg
from app.models import User
from app.schemas import TokenResponse, UserLoginRequest, UserRegisterRequest, UserStatusResponse

router = APIRouter(prefix="/auth", tags=["Authentication"], route_class=AttemptRoute)
DUMMY_HASH = hash_password("synthetic timing padding")


@router.post("/register", response_model=TokenResponse, status_code=status.HTTP_201_CREATED)
async def register_user(
    body: UserRegisterRequest,
    db: AsyncSession = Depends(get_db),
    lang: str = Depends(get_lang),
):
    if settings.REQUIRE_EMAIL_VERIFICATION:
        raise HTTPException(403, "Email verification required")
    await reserve(db, "register", "email", body.email.lower())
    password_hash = await asyncio.to_thread(hash_password, body.password)
    user = User(email=body.email.lower(), hashed_password=password_hash)
    db.add(user)
    try:
        await db.commit()
    except IntegrityError:
        await db.rollback()
        raise HTTPException(status_code=400, detail=await get_msg("invalid_request", lang))
    await db.refresh(user)
    return TokenResponse(access_token=create_access_token(user.id))


@router.post("/login", response_model=TokenResponse)
async def login_user(
    body: UserLoginRequest,
    db: AsyncSession = Depends(get_db),
    lang: str = Depends(get_lang),
):
    await reserve(db, "login", "email", body.email.lower())
    result = await db.execute(select(User).where(User.email == body.email.lower()))
    user = result.scalar_one_or_none()
    valid = await asyncio.to_thread(verify_password, body.password,
                                    user.hashed_password if user else DUMMY_HASH)
    if not user or not valid:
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

@router.post("/signup/start", status_code=202)
async def begin_signup(body: signup.Start, db: AsyncSession = Depends(get_db)):
    return await signup.start(db, body.email.lower())


@router.post("/signup/finish", status_code=201, response_model=TokenResponse)
async def complete_signup(body: signup.Finish, db: AsyncSession = Depends(get_db)):
    user_id = await signup.finish(db, body)
    return TokenResponse(access_token=create_access_token(user_id))
