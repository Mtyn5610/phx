from datetime import datetime, timezone
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth import get_current_user
from app.database import get_db
from app.i18n import get_lang, get_msg
from app.models import EncryptedVaultBackup, User
from app.schemas import VaultBackupResponse, VaultBackupUploadRequest

router = APIRouter(prefix="/vault", tags=["E2EE Vault Sync"])


@router.put("/backup", response_model=VaultBackupResponse)
async def upload_vault_backup(
    body: VaultBackupUploadRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    result = await db.execute(select(EncryptedVaultBackup).where(EncryptedVaultBackup.user_id == current_user.id))
    record = result.scalar_one_or_none()
    now = datetime.now(timezone.utc)

    if record:
        record.encrypted_blob = body.encrypted_blob
        record.state_hash = body.state_hash
        record.updated_at = now
    else:
        record = EncryptedVaultBackup(
            user_id=current_user.id,
            encrypted_blob=body.encrypted_blob,
            state_hash=body.state_hash,
            updated_at=now,
        )
        db.add(record)

    await db.commit()
    await db.refresh(record)
    return VaultBackupResponse(
        encrypted_blob=record.encrypted_blob,
        state_hash=record.state_hash,
        updated_at=record.updated_at,
    )


@router.get("/backup", response_model=VaultBackupResponse)
async def download_vault_backup(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
    lang: str = Depends(get_lang),
):
    result = await db.execute(select(EncryptedVaultBackup).where(EncryptedVaultBackup.user_id == current_user.id))
    record = result.scalar_one_or_none()
    if not record:
        raise HTTPException(status_code=404, detail=await get_msg("vault_not_found", lang))

    return VaultBackupResponse(
        encrypted_blob=record.encrypted_blob,
        state_hash=record.state_hash,
        updated_at=record.updated_at,
    )


@router.delete("/backup")
async def delete_vault_backup(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    result = await db.execute(select(EncryptedVaultBackup).where(EncryptedVaultBackup.user_id == current_user.id))
    record = result.scalar_one_or_none()
    if record:
        await db.delete(record)
        await db.commit()
    return {"status": "deleted"}