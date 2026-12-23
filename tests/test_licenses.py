"""What others made goes out with its licence: the text a build carries, and where the app shows it."""
import re
from importlib import metadata

from fastapi.testclient import TestClient

from app import main
from app.utils import paths
from tools import licenses


def _heads(text: str) -> list[str]:
    return re.findall(r"\n=+\n(.+)\n.*\n=+\n", text)


def test_a_build_carries_the_licence_of_everything_in_it():
    text = licenses.collect(["anthropic._client", "PIL\\Image.py", "selenium/webdriver/atoms.js", "typing_extensions",
                             "app.main", "app/templates/index.html", "base_library.zip", "json.decoder"])
    names = [head.split()[0] for head in _heads(text)]
    assert names == ["Python", "anthropic", "pillow", "selenium", "typing_extensions",
                     "나눔글꼴", "Galmuri", "Newsreader", "Sortable"]
    assert f"\nanthropic {metadata.version('anthropic')}\n" in text and licenses.NO_TEXT not in text
    assert "Reserved Font Name Nanum" in text and "All contributors to Sortable" in text


def test_a_text_that_several_bring_is_printed_once(monkeypatch):
    monkeypatch.setattr(licenses, "texts", lambda package: [("LICENSE", "word for word the same")])
    first, _, rest = licenses.collect(["anthropic", "selenium"]).partition("word for word the same")
    assert "\nanthropic " in first and "word for word the same" not in rest
    assert f"[LICENSE] anthropic {metadata.version('anthropic')}의 LICENSE에 있는 글과 같습니다" in rest


def test_one_that_came_without_its_licence_is_named(monkeypatch):
    """The Windows check looks for exactly this and stops the release."""
    monkeypatch.setattr(licenses, "texts", lambda package: [])
    text = licenses.collect(["anthropic"])
    assert re.findall(r"\n(.+)\n.*\n=+\n\n" + re.escape(licenses.NO_TEXT), text) == [f"anthropic {metadata.version('anthropic')}"]


def test_fonts_and_scripts_by_others_are_all_accounted_for():
    """A new one goes into OTHERS in tools/licenses.py, its licence beside it.
    (brand: Anthropic Serif, which only a build on one's own PC may carry.)"""
    theirs = {p.parent for p in licenses.STATIC.rglob("*")
              if p.suffix in (".ttf", ".otf", ".woff", ".woff2") or p.parent.name == "vendor"}
    assert {p for p in theirs if p.name != "brand"} == {text.parent for *_, text in licenses.OTHERS}


def test_a_build_shows_them_on_the_settings_page(monkeypatch, tmp_path):
    client = TestClient(main.app)
    assert client.get("/licenses").status_code == 404 and 'href="/licenses"' not in client.get("/setup").text
    (tmp_path / "licenses.txt").write_text("나눔글꼴 OFL-1.1", encoding="utf-8")
    monkeypatch.setattr(paths, "resource_dir", lambda: tmp_path)
    answer = client.get("/licenses")
    assert answer.text == "나눔글꼴 OFL-1.1" and answer.headers["content-type"] == "text/plain; charset=utf-8"
    assert 'href="/licenses"' in client.get("/setup").text
