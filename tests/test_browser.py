# this_file: tests/test_browser.py
import sys
from types import SimpleNamespace
from unittest.mock import MagicMock, Mock

from sunatra.browser import PROFILE, SUNO_LIBRARY, open_suno_browser


def stub_playwrightauthor(monkeypatch, pages):
    context = Mock(pages=pages)
    browser = SimpleNamespace(contexts=[context])
    author = MagicMock()
    config = SimpleNamespace(
        browser=SimpleNamespace(engine="other", headless=True, args=[]),
        monitoring=SimpleNamespace(enabled=True),
    )
    author.config = config
    author.__enter__.return_value = browser
    factory = Mock(return_value=author)
    monkeypatch.setitem(sys.modules, "playwright.sync_api", SimpleNamespace(Error=RuntimeError))
    monkeypatch.setitem(sys.modules, "playwrightauthor", SimpleNamespace(Browser=factory))
    monkeypatch.setitem(sys.modules, "playwrightauthor.exceptions", SimpleNamespace(PlaywrightAuthorError=RuntimeError))
    return factory, author, config, context


def test_browser_reuses_signed_in_library_tab_without_navigation(monkeypatch):
    library = Mock(url="https://suno.com/me?section=songs")
    unrelated = Mock(url="https://suno.com.example.com/me")
    sign_in = Mock(url="https://auth.suno.com/sign-in")
    factory, author, config, context = stub_playwrightauthor(monkeypatch, [unrelated, sign_in, library])

    open_suno_browser()

    factory.assert_called_once_with(profile=PROFILE, service="Suno", suppress_dialog=True)
    assert author.config.browser.engine == "chrome"
    assert not author.config.browser.headless
    assert not author.config.monitoring.enabled
    assert config.browser.headless and config.browser.args == []
    library.bring_to_front.assert_called_once()
    library.goto.assert_not_called()
    unrelated.bring_to_front.assert_not_called()
    sign_in.bring_to_front.assert_not_called()
    context.new_page.assert_not_called()


def test_browser_keeps_existing_suno_sign_in_open(monkeypatch):
    sign_in = Mock(url="https://auth.suno.com/sign-in")
    unrelated = Mock(url="https://accounts.google.com/")
    _, _, _, context = stub_playwrightauthor(monkeypatch, [unrelated, sign_in])

    open_suno_browser()

    sign_in.bring_to_front.assert_called_once()
    context.new_page.assert_not_called()
    unrelated.bring_to_front.assert_not_called()


def test_browser_opens_library_when_no_suno_library_tab_exists(monkeypatch):
    unrelated = Mock(url="chrome://extensions/")
    _, _, _, context = stub_playwrightauthor(monkeypatch, [unrelated])

    open_suno_browser()

    context.new_page.assert_called_once()
    context.new_page.return_value.goto.assert_called_once_with(SUNO_LIBRARY, wait_until="domcontentloaded")
    context.new_page.return_value.bring_to_front.assert_called_once()
    unrelated.goto.assert_not_called()
