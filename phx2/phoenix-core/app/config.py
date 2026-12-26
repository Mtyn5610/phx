from pydantic import EmailStr, Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    PROJECT_NAME: str = "Phoenix Core API"
    DATABASE_URL: str = "sqlite+aiosqlite:///./phoenix_core.db"
    JWT_SECRET_KEY: str = Field(min_length=32)
    JWT_ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 10080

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

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")


settings = Settings()
