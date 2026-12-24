from datetime import datetime
from pydantic import BaseModel, EmailStr, Field

from app.request_limits import MAX_VAULT_BLOB_CHARS


class UserRegisterRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=8, max_length=128)


class UserLoginRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=1, max_length=128)


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"


class UserStatusResponse(BaseModel):
    id: int
    email: EmailStr
    is_subscribed: bool
    subscription_expires_at: datetime | None


class TokenPaymentClaimRequest(BaseModel):
    tx_hash: str = Field(min_length=10, max_length=128)
    plan_type: str = Field(pattern="^(monthly|yearly)$")


class VerifyTokenPaymentRequest(TokenPaymentClaimRequest):
    signature: str = Field(pattern=r"^0x[0-9a-fA-F]{130}$")


class VaultBackupUploadRequest(BaseModel):
    encrypted_blob: str = Field(min_length=16, max_length=MAX_VAULT_BLOB_CHARS)
    state_hash: str = Field(pattern=r"^[0-9a-f]{64}$")
    # None means create only. An existing backup requires its current hash.
    previous_state_hash: str | None = Field(default=None, pattern=r"^[0-9a-fA-F]{32,128}$")


class VaultBackupResponse(BaseModel):
    encrypted_blob: str
    state_hash: str
    updated_at: datetime


class MediaGenerateRequest(BaseModel):
    modality: str = Field(pattern="^(image|video)$")
    prompt: str = Field(min_length=2, max_length=2000)
    size_or_duration: str = "1024x1024"