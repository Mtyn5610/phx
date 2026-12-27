from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth import get_current_user
from app.config import settings
from app.database import engine, get_db
from app.migrate import SchemaError, migrate
from app.guardrails import guardrails
from app.i18n import get_lang, get_msg
from app.models import User
from app.quota import consume_quota
from app.request_limits import RequestBodyLimitMiddleware
from app.routes import auth_routes, media_routes, payment_routes, vault_routes


@asynccontextmanager
async def lifespan(app: FastAPI):
    try:
        await migrate(engine)
    except SchemaError:
        raise SchemaError("Schema check failed. See MIGRATIONS_FA.md") from None
    except Exception:
        raise RuntimeError("Core database startup failed") from None
    yield


app = FastAPI(title=settings.PROJECT_NAME, lifespan=lifespan)


@app.middleware("http")
async def prevent_sensitive_response_caching(request: Request, call_next):
    response = await call_next(request)
    response.headers["Cache-Control"] = "no-store"
    return response


app.add_middleware(RequestBodyLimitMiddleware)


@app.exception_handler(RequestValidationError)
async def safe_validation_error(request: Request, exc: RequestValidationError):
    # FastAPI's default validation response includes the original input value.
    # Return a fixed localized message, never private content.
    lang = await get_lang(request.headers.get("accept-language", "en"))
    return JSONResponse(status_code=422, content={
        "detail": await get_msg("invalid_request", lang),
    })

app.include_router(auth_routes.router)
app.include_router(payment_routes.router)
app.include_router(vault_routes.router)
app.include_router(media_routes.router)


class AgentTestRequest(BaseModel):
    prompt: str = Field(min_length=2, max_length=2000)


FREE_EPHEMERAL_LIMIT = 5


@app.post("/agent/ping")
async def agent_ping(
    body: AgentTestRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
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

    used = await consume_quota(db, current_user.id, "agent", FREE_EPHEMERAL_LIMIT)
    if used is None:
        raise HTTPException(
            status_code=403,
            detail=await get_msg("free_limit_reached", lang),
        )

    return {
        "status": "ok",
        "mode": "free_tier",
        "remaining_free_requests": FREE_EPHEMERAL_LIMIT - used,
        "received_chars": len(body.prompt),
    }
