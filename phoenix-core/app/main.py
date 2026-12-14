from contextlib import asynccontextmanager
from fastapi import Depends, FastAPI, HTTPException
from pydantic import BaseModel

from app.auth import get_current_user
from app.config import settings
from app.database import Base, engine
from app.guardrails import guardrails
from app.i18n import get_lang, get_msg
from app.models import User
from app.routes import auth_routes, media_routes, payment_routes, vault_routes


@asynccontextmanager
async def lifespan(app: FastAPI):
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    yield


app = FastAPI(title=settings.PROJECT_NAME, lifespan=lifespan)

app.include_router(auth_routes.router)
app.include_router(payment_routes.router)
app.include_router(vault_routes.router)
app.include_router(media_routes.router)


class AgentTestRequest(BaseModel):
    prompt: str


_free_ephemeral_usage: dict[int, int] = {}
FREE_EPHEMERAL_LIMIT = 5


@app.post("/agent/ping")
async def agent_ping(
    body: AgentTestRequest,
    current_user: User = Depends(get_current_user),
    lang: str = Depends(get_lang),
):
    await guardrails.enforce(body.prompt, lang)

    if current_user.is_subscribed:
        return {
            "status": "ok",
            "mode": "unlimited_subscribed",
            "received_chars": len(body.prompt),
            "privacy_mode": "stateless_no_content_stored",
        }

    used = _free_ephemeral_usage.get(current_user.id, 0)
    if used >= FREE_EPHEMERAL_LIMIT:
        raise HTTPException(status_code=403, detail=await get_msg("free_limit_reached", lang))

    _free_ephemeral_usage[current_user.id] = used + 1
    return {
        "status": "ok",
        "mode": "free_tier",
        "remaining_free_requests": FREE_EPHEMERAL_LIMIT - (used + 1),
        "received_chars": len(body.prompt),
    }