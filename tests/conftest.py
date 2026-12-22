"""Shared test setup."""
import pytest


@pytest.fixture(autouse=True)
def _isolated_watchlist(monkeypatch, tmp_path_factory):
    """Never read or write the developer's own team watchlist (state/watchlist.json)."""
    from app.services import watchlist
    path = tmp_path_factory.mktemp("state") / "watchlist.json"
    monkeypatch.setattr(watchlist, "file_path", lambda: path)


@pytest.fixture(autouse=True)
def _default_coverage(monkeypatch):
    """Tests see the default contents industries and thebell sections,
    whatever the developer's own .env has chosen."""
    from app.config import settings
    monkeypatch.setattr(settings, "TOC_INDUSTRIES", "")
    monkeypatch.setattr(settings, "CRAWL_SECTIONS", "")


@pytest.fixture(autouse=True)
def _offline_models(monkeypatch, tmp_path_factory):
    """No test asks Anthropic which models exist or reads the developer's own
    state/models.json. Tests about that bring their own answers."""
    import asyncio

    from app.services import claude_models
    path = tmp_path_factory.mktemp("models") / "models.json"

    async def no_network():
        raise ConnectionError("tests stay offline")
    monkeypatch.setattr(claude_models, "file_path", lambda: path)
    monkeypatch.setattr(claude_models, "_refresh", no_network)
    monkeypatch.setattr(claude_models, "_lock", asyncio.Lock())     # one per event loop
