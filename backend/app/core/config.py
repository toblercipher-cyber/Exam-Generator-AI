"""Typed settings loaded from environment variables (values are never logged)."""
import os
from functools import lru_cache
from urllib.parse import quote, unquote

from dotenv import load_dotenv
from pydantic import BaseModel, ConfigDict

load_dotenv()


class Settings(BaseModel):
    model_config = ConfigDict(frozen=True)

    supabase_url: str = ""
    supabase_key: str = ""
    database_url: str = ""
    google_api_key: str = ""
    groq_api_key: str = ""
    openrouter_api_key: str = ""

    cors_origins: tuple[str, ...] = ("http://localhost:3000",)
    max_retries: int = 3
    chunks_per_clo: int = 4  # Keeps prompts small for Groq's 8K TPM free tier
    chunk_size: int = 800
    chunk_overlap: int = 150
    max_pdfs_per_upload: int = 10

    def require(self, *names: str) -> None:
        missing = [n.upper() for n in names if not getattr(self, n)]
        if missing:
            raise RuntimeError(f"Missing required environment variables: {', '.join(missing)}")

    def __repr__(self) -> str:  # Never expose secret values
        return "Settings(<redacted>)"

    __str__ = __repr__


def normalize_pg_url(url: str) -> str:
    """Percent-encode user/password so passwords containing @ [ ] : / # ? still parse."""
    scheme, sep, rest = url.partition("://")
    if not sep or "@" not in rest:
        return url
    userinfo, _, hostpart = rest.rpartition("@")
    user, colon, pwd = userinfo.partition(":")
    return f"{scheme}://{quote(unquote(user), safe='')}{colon}{quote(unquote(pwd), safe='')}@{hostpart}"


@lru_cache
def get_settings() -> Settings:
    return Settings(
        supabase_url=os.getenv("SUPABASE_URL", ""),
        supabase_key=os.getenv("SUPABASE_KEY", ""),
        database_url=normalize_pg_url(os.getenv("DATABASE_URL", "").strip()),
        google_api_key=os.getenv("GOOGLE_API_KEY", ""),
        groq_api_key=os.getenv("GROQ_API_KEY", ""),
        openrouter_api_key=os.getenv("OPENROUTER_API_KEY", ""),
    )
