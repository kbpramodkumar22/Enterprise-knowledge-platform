from supabase import Client, create_client

from app.core.config import SupabaseSettings, get_supabase_settings


class SupabaseConfigurationError(RuntimeError):
    """Raised when required Supabase environment variables are missing."""


def get_supabase_client(settings: SupabaseSettings | None = None) -> Client:
    """Create and return a Supabase client, raising if credentials are missing."""
    resolved = settings or get_supabase_settings()
    if not resolved.is_configured:
        raise SupabaseConfigurationError(
            "Supabase is not configured. Set SUPABASE_URL and SUPABASE_SERVICE_ROLE_KEY."
        )

    assert resolved.supabase_url is not None
    assert resolved.supabase_service_role_key is not None

    return create_client(
        resolved.supabase_url.strip(),
        resolved.supabase_service_role_key.get_secret_value().strip(),
    )


def get_optional_supabase_client(settings: SupabaseSettings | None = None) -> Client | None:
    """Return a Supabase client when configured, or None when credentials are absent."""
    resolved = settings or get_supabase_settings()
    if not resolved.is_configured:
        return None
    return get_supabase_client(resolved)
