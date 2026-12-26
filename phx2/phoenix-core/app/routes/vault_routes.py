from datetime import datetime, timezone
import base64
import hashlib
import json
from hmac import compare_digest
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select, update, delete
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.dialects.postgresql import insert as postgresql_insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth import get_current_user
from app.database import get_db
from app.i18n import get_lang, get_msg
from app.models import EncryptedVaultBackup, User
from app.request_limits import MAX_VAULT_BLOB_CHARS
from app.schemas import VaultBackupResponse, VaultBackupUploadRequest

router = APIRouter(prefix="/vault", tags=["E2EE Vault Sync"])


def validate_encrypted_backup(blob: str, digest: str) -> None:
    """Check only public framing and ciphertext digest; never decrypt on server."""
    try:
        if not isinstance(blob, str) or len(blob) > MAX_VAULT_BLOB_CHARS:
            raise ValueError("Invalid envelope length")
        if not compare_digest(hashlib.sha256(blob.encode("ascii")).hexdigest(), digest):
            raise ValueError("Ciphertext digest mismatch")
        envelope = json.loads(base64.b64decode(blob, validate=True))
        if not isinstance(envelope, dict) or type(envelope.get("v", 1)) is not int:
            raise ValueError("Invalid envelope")
        if envelope.get("v", 1) not in (1, 2):
            raise ValueError("Unsupported envelope")
        salt = base64.b64decode(envelope["salt"], validate=True)
        nonce = base64.b64decode(envelope["nonce"], validate=True)
        ciphertext = base64.b64decode(envelope["ciphertext"], validate=True)
        if len(salt) != 16 or len(nonce) != 12 or len(ciphertext) < 16:
            raise ValueError("Invalid public encryption parameters")
    except (TypeError, KeyError, ValueError, RecursionError) as exc:
        raise ValueError("Invalid encrypted backup") from exc


@router.put("/backup", response_model=VaultBackupResponse)
async def upload_vault_backup(
    body: VaultBackupUploadRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
    lang: str = Depends(get_lang),
):
    try:
        validate_encrypted_backup(body.encrypted_blob, body.state_hash)
    except ValueError:
        raise HTTPException(status_code=400, detail=await get_msg("vault_invalid", lang))

    user_id = current_user.id
    # Drop authentication read transaction before a new CAS write.
    await db.rollback()
    values = {"encrypted_blob": body.encrypted_blob, "state_hash": body.state_hash,
              "updated_at": datetime.now(timezone.utc)}
    if body.previous_state_hash is None:
        dialect = db.get_bind().dialect.name
        insert = {"sqlite": sqlite_insert, "postgresql": postgresql_insert}.get(dialect)
        if insert is None:
            raise HTTPException(status_code=503, detail="Unsupported database")
        stmt = insert(EncryptedVaultBackup).values(user_id=user_id, **values)
        stmt = stmt.on_conflict_do_nothing(index_elements=["user_id"])
    else:
        stmt = update(EncryptedVaultBackup).where(
            EncryptedVaultBackup.user_id == user_id,
            EncryptedVaultBackup.state_hash == body.previous_state_hash,
        ).values(**values)
    stmt = stmt.returning(EncryptedVaultBackup.encrypted_blob,
                          EncryptedVaultBackup.state_hash, EncryptedVaultBackup.updated_at)
    result = await db.execute(stmt)
    row = result.one_or_none()
    if row is None:
        await db.rollback()
        raise HTTPException(status_code=409, detail=await get_msg("vault_conflict", lang))
    response = VaultBackupResponse(encrypted_blob=row[0], state_hash=row[1], updated_at=row[2])
    await db.commit()
    return response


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
    user_id = current_user.id
    await db.rollback()
    await db.execute(delete(EncryptedVaultBackup).where(EncryptedVaultBackup.user_id == user_id))
    await db.commit()
    return {"status": "deleted"}