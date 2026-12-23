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


@pytest.fixture(autouse=True)
def _test_client_is_local(monkeypatch):
    """TestClient calls the app "testserver"; count that as this PC's own name."""
    from app.utils import local_only
    monkeypatch.setattr(local_only, "LOCAL_NAMES", {*local_only.LOCAL_NAMES, "testserver"})


@pytest.fixture(autouse=True)
def font_search(monkeypatch):
    """A report would pick up fonts from this computer's Downloads folder. The
    value is the search itself, for the tests about it."""
    from app.services import brand_fonts
    search = brand_fonts._candidates
    monkeypatch.setattr(brand_fonts, "_candidates", lambda: [])
    return search


@pytest.fixture(autouse=True)
def _updates_stay_here(monkeypatch, tmp_path_factory):
    """No test asks GitHub for a new version, or notes one in this folder."""
    from app.utils import updater
    folder = tmp_path_factory.mktemp("update") / "update"
    monkeypatch.setattr(updater, "folder", lambda: folder)
    monkeypatch.setenv("CLIPPER_UPDATE_SOURCE", "http://127.0.0.1:9/releases.json")     # nobody there
    updater._job.clear()


@pytest.fixture(autouse=True)
def _no_credential_store(monkeypatch):
    """On Windows, secrets would go into the real Credential Manager: a test's
    made-up password over the developer's own. Tests keep them in .env."""
    from app.utils import secrets
    monkeypatch.setattr(secrets, "available", lambda: False)


@pytest.fixture(autouse=True)
def _clawd_stays_in(monkeypatch, tmp_path_factory):
    """No test sends Clawd out onto the desktop, or dresses the developer's own."""
    from app.clawd import companion, prefs
    folder = tmp_path_factory.mktemp("clawd")
    monkeypatch.setattr(prefs, "folder", lambda: folder)
    monkeypatch.setattr(companion, "possible", lambda: False)
    monkeypatch.setattr(companion, "_companion", None)
