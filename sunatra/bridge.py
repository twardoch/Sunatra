# this_file: sunatra/bridge.py
"""Drive the Sunatra Chrome extension from Python through its signed-in browser profile."""

from __future__ import annotations

import hashlib
import re
import sys
import time
from pathlib import Path

from sunatra.browser import PROFILE, SUNO_LIBRARY, configure, extension_folder

_SIGNED_IN_JS = """() => {
  for (const part of document.cookie.split(";")) {
    const cookie = part.trim();
    if (!cookie.startsWith("__session=")) continue;
    try {
      const token = decodeURIComponent(cookie.slice("__session=".length));
      const parts = token.split(".");
      if (parts.length !== 3) continue;
      const base64 = parts[1].replace(/-/g, "+").replace(/_/g, "/");
      const padded = base64.padEnd(base64.length + ((4 - (base64.length % 4)) % 4), "=");
      const bytes = Uint8Array.from(atob(padded), (c) => c.charCodeAt(0));
      const claims = JSON.parse(new TextDecoder().decode(bytes));
      if (claims["suno.com/claims/visitor"] === true) continue;
      if (typeof claims["suno.com/claims/user_id"] !== "string") continue;
      if (typeof claims.sid !== "string" || !claims.sid) continue;
      if (typeof claims.exp === "number" && claims.exp <= Date.now() / 1000) continue;
      return true;
    } catch {}
  }
  return false;
}"""


def _suno_library_page(context):
    for page in context.pages:
        try:
            url = page.url.split("?", 1)[0].split("#", 1)[0].rstrip("/")
        except Exception:
            continue
        if url in {"https://suno.com/me", "https://suno.com/library"}:
            return page
    return None


def _is_signed_in(page) -> bool:
    try:
        return bool(page.evaluate(_SIGNED_IN_JS))
    except Exception:
        return False


def _ensure_suno_page(context, wait_seconds: float):
    page = _suno_library_page(context)
    if page is None:
        page = context.new_page()
        page.goto(SUNO_LIBRARY, wait_until="domcontentloaded")
    try:
        page.bring_to_front()
    except Exception:
        pass
    deadline = time.monotonic() + max(0.0, wait_seconds)
    announced = False
    while not _is_signed_in(page):
        if time.monotonic() >= deadline:
            raise ValueError(
                "No signed-in Suno session was found. Sign in to Suno in the Sunatra Chrome window, then try again."
            )
        if not announced:
            print(
                "Sign in to Suno in the Chrome window; waiting for the signed-in session…",
                file=sys.stderr,
                flush=True,
            )
            announced = True
        time.sleep(1)
    return page


def _extension_id(folder: Path) -> str:
    """Chrome derives an unpacked extension's ID from its path, so a sleeping worker can still be found."""
    path = str(folder).encode("utf-16-le" if sys.platform == "win32" else "utf-8")
    return "".join(chr(ord("a") + int(digit, 16)) for digit in hashlib.sha256(path).hexdigest()[:32])


def _extension_page(context):
    """Return the open library page, or open one, and whether this call opened it."""
    for page in context.pages:
        url = page.url.split("?", 1)[0]
        if url.startswith("chrome-extension://") and url.endswith("/library.html"):
            return page, False
    page = context.new_page()
    try:
        page.goto(f"chrome-extension://{_extension_id(extension_folder())}/library.html", wait_until="domcontentloaded")
    except Exception as error:
        page.close()
        raise ValueError(
            "The Sunatra Chrome extension is not loaded in this profile. "
            "Quit that Chrome window and run the command again."
        ) from error
    return page, True


def _plain_message(error: Exception) -> str:
    """Playwright wraps the extension's own message as "Page.evaluate: SomeError: …" plus a stack trace."""
    first = str(error).splitlines()[0] if str(error) else type(error).__name__
    return re.sub(r"^Page\.evaluate: (?:\w*Error: )?", "", first)


def _relay(message) -> None:
    """Print the extension's progress notes, such as a rate-limit pause, without touching JSON on stdout."""
    if message.type == "info":
        print(message.text, file=sys.stderr, flush=True)


def _call_extension(function: str, options: dict, *, profile: str, wait_seconds: float, browser_factory=None):
    """Run one of the extension page's published functions in the persistent Chrome profile."""
    gated_errors: tuple[type[Exception], ...] = (OSError,)
    if browser_factory is None:
        try:
            from loguru import logger
            from playwright.sync_api import Error as PlaywrightError
            from playwrightauthor import Browser
            from playwrightauthor.exceptions import PlaywrightAuthorError
        except ImportError as error:
            raise ValueError(
                "Install Sunatra's browser extra with Python 3.12 or later. "
                "From the checkout run uv sync --extra browser."
            ) from error
        logger.disable("playwrightauthor")
        browser_factory = lambda: Browser(profile=profile, service="Suno", suppress_dialog=True)  # noqa: E731
        gated_errors = (PlaywrightAuthorError, PlaywrightError, OSError)

    try:
        with configure(browser_factory()) as browser:
            context = browser.contexts[0]
            _ensure_suno_page(context, wait_seconds)
            page, opened = _extension_page(context)
            page.on("console", _relay)
            try:
                page.wait_for_function(f"typeof globalThis.{function} === 'function'", timeout=15_000)
                return page.evaluate(f"async (options) => await globalThis.{function}(options)", options)
            finally:
                page.remove_listener("console", _relay)
                if opened:
                    try:
                        page.close()
                    except Exception:
                        pass
    except gated_errors as error:
        raise ValueError(_plain_message(error)) from error


def download_with_browser(
    clip_id: str,
    *,
    format: str = "original",
    folder: str = "Suno",
    profile: str = PROFILE,
    wait_seconds: float = 300.0,
    browser_factory=None,
) -> dict:
    """Save one song through the side panel's own pipeline."""
    return _call_extension(
        "sunatraDownload",
        {"id": clip_id, "format": format, "folder": folder},
        profile=profile,
        wait_seconds=wait_seconds,
        browser_factory=browser_factory,
    )


def scan_with_browser(*, profile: str = PROFILE, wait_seconds: float = 300.0, browser_factory=None) -> dict:
    """Run the side panel's library scan and return its ``sunatra.library.v1`` export."""
    return _call_extension(
        "sunatraScan", {}, profile=profile, wait_seconds=wait_seconds, browser_factory=browser_factory
    )
