"""Environment-driven settings. Every credential comes from the environment."""

from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    gemini_api_key: str = ""
    gemini_model: str = "gemini-2.5-flash"

    # Tried in order when the primary model is overloaded or rate limited.
    # Comma separated; run `scripts/list_models.py` to see what a key can use.
    gemini_fallback_models: str = ""
    gemini_max_attempts: int = 3
    gemini_retry_base_delay: float = 1.0

    @property
    def fallback_models(self) -> list[str]:
        return [name.strip() for name in self.gemini_fallback_models.split(",") if name.strip()]

    # Blank URI falls back to the in-memory store, so the app still boots for
    # local work without Atlas. The duplicate ledger then dies with the process.
    mongodb_uri: str = ""
    mongodb_db: str = "smart-invoice"

    # Money is compared to the penny; 0.02 absorbs per-line rounding without
    # hiding a real discrepancy.
    amount_tolerance: float = 0.02
    near_duplicate_days: int = 7
    max_upload_mb: int = 15

    @property
    def max_upload_bytes(self) -> int:
        return self.max_upload_mb * 1024 * 1024


@lru_cache
def get_settings() -> Settings:
    return Settings()
