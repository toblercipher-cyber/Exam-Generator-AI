"""Shared Supabase client (service-role key, backend only)."""
from functools import lru_cache

from supabase import Client, create_client

from app.core.config import get_settings


@lru_cache
def get_supabase() -> Client:
    s = get_settings()
    s.require("supabase_url", "supabase_key")
    return create_client(s.supabase_url, s.supabase_key)
