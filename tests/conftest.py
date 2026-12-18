"""Shared test setup."""
import pytest


@pytest.fixture(autouse=True)
def _isolated_watchlist(monkeypatch, tmp_path_factory):
    """Never read or write the developer's own team watchlist (state/watchlist.json)."""
    from app.services import watchlist
    path = tmp_path_factory.mktemp("state") / "watchlist.json"
    monkeypatch.setattr(watchlist, "file_path", lambda: path)
