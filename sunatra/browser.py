# this_file: sunatra/browser.py
"""Open Suno in the persistent Chrome for Testing profile managed by Sunatra."""

from copy import deepcopy
from pathlib import Path
from urllib.parse import urlsplit

SUNO_LIBRARY = "https://suno.com/me"
PROFILE = "sunatra"
RELEASES = "https://github.com/twardoch/Sunatra/releases/latest"


def extension_folder() -> Path:
    """The unpacked Chrome extension: bundled in an installed app, or beside the source."""
    package = Path(__file__).resolve().parent
    bundled = package / "chrome_extension"
    return bundled if (bundled / "manifest.json").is_file() else package.parent / "chrome_extension"


def installed_extension() -> Path:
    """The extension folder, or an explanation when this build ships without it."""
    folder = extension_folder()
    if not (folder / "manifest.json").is_file():
        raise ValueError(f"This build has no Chrome extension inside. Get Sunatra-chrome.zip from {RELEASES}")
    return folder


def configure(author):
    """Point a PlaywrightAuthor browser at Chrome for Testing with the extension loaded."""
    author.config = deepcopy(author.config)
    author.config.browser.engine = "chrome"
    author.config.browser.headless = False
    author.config.monitoring.enabled = False
    extension = extension_folder()
    if (extension / "manifest.json").is_file():
        for flag in (f"--disable-extensions-except={extension}", f"--load-extension={extension}"):
            if flag not in author.config.browser.args:
                author.config.browser.args.append(flag)
    return author


def open_suno_browser() -> None:
    """Bring an existing Suno tab forward or open the library in the same profile."""
    try:
        from playwright.sync_api import Error as PlaywrightError
        from playwrightauthor import Browser
        from playwrightauthor.exceptions import PlaywrightAuthorError
    except ImportError as error:
        raise ValueError(
            "Install Sunatra's browser extra with Python 3.12 or later. "
            "From the checkout run uv run --extra browser python -m sunatra.browser."
        ) from error

    try:
        author = configure(Browser(profile=PROFILE, service="Suno", suppress_dialog=True))
        with author as browser:
            context = browser.contexts[0]
            library = None
            sign_in = None
            for page in context.pages:
                url = urlsplit(page.url)
                if url.scheme != "https":
                    continue
                if url.hostname == "suno.com" and url.path.rstrip("/") in {"/me", "/library"}:
                    library = page
                    break
                if sign_in is None and (
                    url.hostname == "auth.suno.com"
                    or (url.hostname == "suno.com" and url.path.rstrip("/") == "/sign-in")
                ):
                    sign_in = page
            library = library or sign_in
            if library is None:
                library = context.new_page()
                library.goto(SUNO_LIBRARY, wait_until="domcontentloaded")
            library.bring_to_front()
    except (PlaywrightAuthorError, PlaywrightError, OSError) as error:
        raise ValueError(
            "Chrome for Testing could not open. Install it in PlaywrightAuthor's browser cache and try again."
        ) from error


if __name__ == "__main__":
    try:
        open_suno_browser()
    except ValueError as error:
        raise SystemExit(str(error)) from None
    print("In the Chrome for Testing window, sign in to Suno and open the Sunatra side panel from the toolbar.")
