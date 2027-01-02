"""All configuration, read from environment variables or a local .env file."""

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    # Model provider (any OpenAI-compatible endpoint works)
    openrouter_api_key: str = ""
    llm_base_url: str = "https://openrouter.ai/api/v1"
    # Comma-separated. The first is the default, the rest are fallbacks.
    # The free router comes last: it picks any model, often one that takes a minute.
    anu_models: str = (
        "nvidia/nemotron-3.5-lightning:free,recursive/flint-v1.1:free,"
        "z-ai/glm-5.3:free,google/gemma-4-26b-a4b-it:free,openrouter/free"
    )
    # How long models think first: low, medium or high. Empty: they decide.
    anu_reasoning: Literal["", "low", "medium", "high"] = "low"
    # Used when a chat contains images.
    anu_vision_models: str = (
        "google/gemma-4-31b-it:free,nvidia/nemotron-3.5-super-vl:free,"
        "particle-ai/particle-1:free,google/gemma-4-26b-a4b-it:free,openrouter/free"
    )
    # Creates images. Empty: the free Pollinations service. "off": no images.
    # An OpenRouter model such as black-forest-labs/flux-3-image-klein costs credit.
    anu_image_model: str = ""
    tavily_api_key: str = ""  # web search, news and page reading
    serpapi_api_key: str = ""  # prices, and web search without Tavily
    duffel_api_key: str = ""  # test flight bookings; only duffel_test_ works
    anu_save_tokens: bool = True  # send only the tools a message could need
    anu_secret_key: str = ""  # encrypts users' keys; empty makes data/secret.key
    anu_admin_emails: str = ""  # who sees /admin; empty means the first account

    # Signing in with Google, and mail for forgotten passwords. See .env.example.
    google_client_id: str = ""
    google_client_secret: str = ""
    smtp_host: str = ""
    smtp_port: int = 587  # 465 for TLS from the start, otherwise STARTTLS
    smtp_user: str = ""
    smtp_password: str = ""
    mail_from: str = ""
    # Where people reach Anu. Google returns them here and reset links use it.
    anu_public_url: str = "http://localhost:8000"

    # Tokens a day of the shared models, such as "Free:50000,Plus:300000,Pro:0".
    # 0 has no limit and the first is for everyone new. Empty: no limits at all.
    anu_plans: str = ""

    # LangSmith records every step of a reply. On when the key is set.
    langsmith_api_key: str = ""
    langsmith_project: str = "anu"
    langsmith_endpoint: str = "https://api.smith.langchain.com"
    langsmith_hide_content: bool = False  # true sends only timings and errors

    # Storage
    database_url: str = "sqlite+aiosqlite:///./data/anu.db"
    data_dir: Path = Path("data")
    redis_url: str = ""

    # Reads scanned PDFs and photos on this computer. "devanagari" is for Hindi, Marathi
    # and English. Others: ta, te, arabic, latin, korean, cyrillic, th, or en for
    # English only. Empty: off.
    anu_ocr_language: str = "devanagari"

    # Security
    anu_cookie_secure: bool = False  # set to true when served over HTTPS
    anu_allow_signup: bool = True
    session_days: int = 30

    # Load control
    max_concurrent_runs: int = 20
    max_queued_runs: int = 50
    queue_wait_seconds: float = 15
    runs_per_minute: int = 20
    requests_per_minute: int = 300
    max_upload_mb: int = 15
    max_user_storage_mb: int = 200

    # Agent
    agent_max_steps: int = 10
    run_timeout_seconds: float = 180
    history_char_budget: int = 48_000

    # Runs scheduled and tracking tasks.
    anu_worker: bool = True

    # Unfinished: ordering and booking inside Anu, and MCP servers.
    # The agent code exists, but its screens and API do not. Leave this off.
    anu_agent_features: bool = False
    mcp_config: Path = Path("mcp_servers.json")

    @property
    def models(self) -> list[str]:
        return [m.strip() for m in self.anu_models.split(",") if m.strip()]

    @property
    def vision_models(self) -> list[str]:
        return [m.strip() for m in self.anu_vision_models.split(",") if m.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()
