from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from app.core.config import SupabaseSettings, get_supabase_settings
from app.core.supabase_client import (
    SupabaseConfigurationError,
    get_optional_supabase_client,
    get_supabase_client,
)


def test_supabase_settings_reads_env_and_masks_secret(monkeypatch):
    monkeypatch.setenv("SUPABASE_URL", "https://example.supabase.co")
    monkeypatch.setenv("SUPABASE_SERVICE_ROLE_KEY", "test-secret-role-key")

    settings = SupabaseSettings(_env_file=None)

    assert settings.supabase_url == "https://example.supabase.co"
    assert settings.is_configured is True
    assert "test-secret-role-key" not in repr(settings)
    assert "test-secret-role-key" not in str(settings)


@pytest.mark.parametrize(
    ("url", "key"),
    [
        (None, None),
        ("https://example.supabase.co", None),
        (None, "some-key"),
        ("   ", "some-key"),
        ("https://example.supabase.co", "   "),
    ],
)
def test_supabase_settings_missing_or_blank_credentials(monkeypatch, url, key):
    monkeypatch.delenv("SUPABASE_URL", raising=False)
    monkeypatch.delenv("SUPABASE_SERVICE_ROLE_KEY", raising=False)

    if url is not None:
        monkeypatch.setenv("SUPABASE_URL", url)
    if key is not None:
        monkeypatch.setenv("SUPABASE_SERVICE_ROLE_KEY", key)

    settings = SupabaseSettings(_env_file=None)

    assert settings.is_configured is False
    assert get_optional_supabase_client(settings) is None

    with pytest.raises(SupabaseConfigurationError, match="SUPABASE_URL"):
        get_supabase_client(settings)


def test_get_supabase_client_uses_mocked_create_client(monkeypatch):
    monkeypatch.setenv("SUPABASE_URL", "  https://example.supabase.co  ")
    monkeypatch.setenv("SUPABASE_SERVICE_ROLE_KEY", "  mock-service-role-key  ")
    settings = get_supabase_settings()

    fake_client = MagicMock()
    with patch("app.core.supabase_client.create_client", return_value=fake_client) as mock_create:
        client = get_supabase_client(settings)

    assert client is fake_client
    mock_create.assert_called_once_with(
        "https://example.supabase.co",
        "mock-service-role-key",
    )


def test_get_optional_supabase_client_returns_client_when_configured():
    settings = SupabaseSettings(
        _env_file=None,
        supabase_url="https://example.supabase.co",
        supabase_service_role_key="mock-service-role-key",
    )
    fake_client = MagicMock()
    with patch("app.core.supabase_client.create_client", return_value=fake_client) as mock_create:
        client = get_optional_supabase_client(settings)

    assert client is fake_client
    mock_create.assert_called_once()


def test_env_example_and_gitignore_rules():
    root = Path(__file__).resolve().parent.parent
    env_example = (root / ".env.example").read_text(encoding="utf-8")
    gitignore = (root / ".gitignore").read_text(encoding="utf-8")

    assert "SUPABASE_URL=" in env_example
    assert "SUPABASE_SERVICE_ROLE_KEY=" in env_example
    assert "\n.env\n" in gitignore
    assert "!.env.example" in gitignore
