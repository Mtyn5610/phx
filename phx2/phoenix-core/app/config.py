from typing import Literal

from pydantic import EmailStr, Field, SecretStr, ValidationError, field_validator
from sqlalchemy.engine import make_url
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    PROJECT_NAME: str = "Phoenix Core API"
    DATABASE_URL: str = Field(default="sqlite+aiosqlite:///./phoenix_core.db", repr=False)
    JWT_SECRET_KEY: str = Field(min_length=32, repr=False)
    JWT_ALGORITHM: Literal["HS256", "HS384", "HS512"] = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = Field(default=10080, ge=1, le=525600)

    @field_validator("JWT_SECRET_KEY")
    @classmethod
    def check_secret(cls, value):
        key = value.strip()
        public = {
            "replace_with_a_random_secret_at_least_32_characters",
            "test-only-secret-key-with-at-least-32-characters",
            "ci-only-secret-key-with-at-least-32-characters",
            "synthetic-signup-fixture-only-no-real-key",
        }
        if (len(key) < 32 or not key.isprintable() or key.casefold() in public
                or key.casefold().startswith(("replace_with_", "change_me_", "your_jwt_secret", "change-me-", "replace-me-"))
                or len(set(key)) < 4 or key in (key + key)[1:-1]):
            raise ValueError("Unsafe signing key")
        return value

    @field_validator("DATABASE_URL")
    @classmethod
    def check_database_url(cls, value):
        try:
            make_url(value)
        except Exception:
            raise ValueError("Invalid database URL") from None
        return value

    REQUIRE_EMAIL_VERIFICATION: bool = False
    SIGNUP_SMTP_HOST: str | None = None
    SIGNUP_SMTP_PORT: int = Field(default=465, ge=1, le=65535)
    SIGNUP_SMTP_USER: str | None = None
    SIGNUP_SMTP_PASSWORD: SecretStr | None = None
    SIGNUP_FROM: EmailStr | None = None

    RPC_URL: str = "https://bsc-dataseed.binance.org/"
    TOKEN_CONTRACT_ADDRESS: str = "0xb23Bbd84ee9F220374ec6EdC2d9ee6CDeA127899"
    TREASURY_WALLET_ADDRESS: str = "0x108681C6eA42F0612D17Ff3Fb3698fc972119ab2"
    MONTHLY_PRICE_USD: float = 3.0
    YEARLY_PRICE_USD: float = 21.0

    # Exact payment amounts in TOKEN units, not USD. Leave unset until the
    # token's value/peg has been independently confirmed; verification fails closed.
    MONTHLY_TOKEN_AMOUNT: str | None = None
    YEARLY_TOKEN_AMOUNT: str | None = None
    # Stable, unique deployment namespace for wallet-signed claims; no default.
    PAYMENT_CLAIM_DOMAIN: str | None = Field(default=None, pattern=r"^[a-zA-Z0-9][a-zA-Z0-9._:-]{0,254}$")
    EXPECTED_CHAIN_ID: int = Field(default=56, ge=1)
    REQUIRED_PAYMENT_CONFIRMATIONS: int = Field(default=15, ge=1, le=100000)

    model_config = SettingsConfigDict(env_file=".env", extra="ignore", hide_input_in_errors=True)


class _FileOnly(Settings):
    @classmethod
    def settings_customise_sources(cls, settings_cls, init_settings, env_settings,
                                   dotenv_settings, file_secret_settings):
        return (init_settings,)


def _diagnostic(error):
    if isinstance(error, ValidationError):
        names = sorted({issue["loc"][0] for issue in error.errors(
            include_input=False, include_context=False, include_url=False)
            if issue["loc"] and issue["loc"][0] in Settings.model_fields})
        if names:
            return "Missing or unsafe settings: " + ", ".join(names)
    return "Invalid Core configuration"


def _startup():
    try:
        return Settings()
    except Exception as error:
        message = _diagnostic(error)
    raise RuntimeError(message)


def preflight(path):
    # Read only the named file. Never expand environment references.
    from io import StringIO
    from pathlib import Path
    from dotenv.parser import parse_stream

    file = Path(path)
    if not file.is_file():
        raise ValueError
    with file.open("rb") as stream:
        raw = stream.read(65537)
    if len(raw) > 65536 or 0 in raw or b"${" in raw:
        raise ValueError
    values = {}
    for entry in parse_stream(StringIO(raw.decode("utf-8-sig"))):
        if entry.error:
            raise ValueError
        if entry.key is None:
            continue
        name = entry.key.upper()
        if name not in Settings.model_fields or name in values or entry.value is None:
            raise ValueError
        values[name] = entry.value
    config = _FileOnly(_env_file=None, **values)
    if config.REQUIRE_EMAIL_VERIFICATION and not (
        config.SIGNUP_SMTP_HOST and config.SIGNUP_SMTP_HOST.strip()
        and config.SIGNUP_SMTP_USER and config.SIGNUP_SMTP_USER.strip()
        and config.SIGNUP_SMTP_PASSWORD and config.SIGNUP_SMTP_PASSWORD.get_secret_value().strip()
        and config.SIGNUP_FROM
    ):
        raise ValueError


if __name__ == "__main__":
    import sys
    if len(sys.argv) != 3 or sys.argv[1] != "--check":
        sys.exit("Usage: python -m app.config --check FILE")
    try:
        preflight(sys.argv[2])
    except Exception as error:
        print(_diagnostic(error), file=sys.stderr)
        sys.exit(2)
    print("Core settings validation passed (offline)")
else:
    settings = _startup()
