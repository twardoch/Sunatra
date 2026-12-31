"""Offline smoke test: load the unpacked extension, serve a fake Suno, run downloads.

Covers the whole panel path: license through the signed-in tab, HTTPS media
fetch, decryption, container sniffing, a save, and the MP3 conversion.

Run it from the repository root:

    uv run --no-project --with playwright --with cryptography python tests/smoke_extension_panel.py

It needs Chrome for Testing (run ``uv run --extra browser python -m
sunatra.browser`` once to install it) and ffmpeg on PATH for the synthetic
audio.

Playwright's CDP download interception names saved files after a UUID and takes
the extension from the MIME type, so paths and names are asserted in the unit
tests and this script checks the bytes and the MIME-derived extension instead.
"""

import asyncio
import base64
import hashlib
import json
import os
import secrets
import shutil
import subprocess
import sys
import time
from pathlib import Path

from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from playwright.async_api import async_playwright

ROOT = Path(__file__).resolve().parent.parent
EXT = ROOT / "chrome_extension"
sys.path.insert(0, str(ROOT))

from sunatra.bridge import _extension_id  # noqa: E402

TMP = Path(os.environ.get("TMPDIR", "/tmp")) / "sunatra-smoke"
TMP.mkdir(parents=True, exist_ok=True)


def find_chrome() -> Path:
    cache = Path.home() / "Library/Caches/ms-playwright"
    found = sorted(
        cache.glob("chromium-*/chrome-mac*/Google Chrome for Testing.app/Contents/MacOS/Google Chrome for Testing")
    )
    if not found:
        raise SystemExit(
            "Chrome for Testing is not installed; run `uv run --extra browser python -m sunatra.browser` once."
        )
    return found[-1]


CHROME = find_chrome()
PROFILE = TMP / "sunatra-smoke-profile"
DOWNLOADS = TMP / "sunatra-smoke-downloads"
CLIP = "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa"
OWNER = "cccccccc-cccc-4ccc-8ccc-cccccccccccc"
TITLE = "Étude smoke"
KEY = secrets.token_bytes(16)
IV = secrets.token_bytes(16)


def b64url(data: dict) -> str:
    return base64.urlsafe_b64encode(json.dumps(data, separators=(",", ":")).encode()).rstrip(b"=").decode()


TOKEN = (
    "header." + b64url({"sid": "sess-smoke", "suno.com/claims/user_id": OWNER, "exp": int(time.time()) + 3600}) + ".sig"
)


def plain_audio() -> bytes:
    out = TMP / "sunatra-smoke.m4a"
    subprocess.run(
        [
            "ffmpeg",
            "-y",
            "-loglevel",
            "error",
            "-f",
            "lavfi",
            "-i",
            "sine=frequency=440:duration=1.5",
            "-ac",
            "2",
            "-ar",
            "48000",
            "-c:a",
            "aac",
            "-b:a",
            "128k",
            str(out),
        ],
        check=True,
    )
    data = out.read_bytes()
    assert data[4:8] == b"ftyp", data[:16]
    return data


PLAIN = plain_audio()
CIPHER = Cipher(algorithms.AES(KEY), modes.CTR(IV)).encryptor().update(PLAIN)

PAGE = "<!doctype html><meta charset=utf-8><title>suno</title><p>fake suno library</p>"


def wrap(secret: bytes) -> str:
    kek = AESGCM(hashlib.sha256(TOKEN.encode()).digest())
    nonce = secrets.token_bytes(12)
    return base64.b64encode(nonce + kek.encrypt(nonce, secret, CLIP.encode())).decode()


def files() -> list[Path]:
    return sorted(path for path in DOWNLOADS.rglob("*") if path.is_file())


async def save(page, format_value: str) -> Path:
    """Download the (single) ticked song and return the file it produced."""
    before = {path.name for path in files()}
    await page.select_option("#format", format_value)
    await page.click("#tracks input[type=checkbox]")
    if not await page.is_enabled("#download"):
        raise AssertionError("download button stayed disabled")
    await page.click("#download")
    await page.wait_for_selector(".job.done, .job.failed", timeout=60_000)
    status = await page.inner_text(".job .job-status")
    if not status.startswith("Saved:"):
        raise AssertionError(status)
    await asyncio.sleep(1)
    try:
        return next(path for path in files() if path.name not in before)
    except StopIteration:
        raise AssertionError(f"no new file for {format_value}; have {sorted(before)}")


async def main() -> int:
    shutil.rmtree(DOWNLOADS, ignore_errors=True)
    for path in (PROFILE, DOWNLOADS):
        path.mkdir(parents=True, exist_ok=True)
    errors: list[str] = []
    async with async_playwright() as p:
        context = await p.chromium.launch_persistent_context(
            str(PROFILE),
            executable_path=str(CHROME),
            headless=False,
            accept_downloads=True,
            args=[f"--disable-extensions-except={EXT}", f"--load-extension={EXT}"],
        )
        cdp = await context.new_cdp_session(await context.new_page())
        await cdp.send(
            "Browser.setDownloadBehavior", {"behavior": "allow", "downloadPath": str(DOWNLOADS), "eventsEnabled": True}
        )
        await context.add_cookies(
            [
                {
                    "name": "__session",
                    "value": TOKEN,
                    "domain": "suno.com",
                    "path": "/",
                    "secure": True,
                    "sameSite": "Lax",
                }
            ]
        )

        # The first song and license requests are rate-limited, so the first download pauses twice (30 s, then 60 s).
        limited = ["/a/api/clip/" + CLIP, "/a/api/mango/rights"]

        async def route(route):
            url = route.request.url
            if limited and url.endswith(limited[0]):
                limited.pop(0)
                return await route.fulfill(status=429, body="slow down")
            if url.endswith("/a/api/clip/" + CLIP):
                return await route.fulfill(
                    json={
                        "id": CLIP,
                        "user_id": OWNER,
                        "status": "complete",
                        "title": TITLE,
                        "media_urls": [{"delivery": "progressive", "url": f"https://cdn1.suno.ai/1/clip/{CLIP}.m4a"}],
                    }
                )
            if url.endswith("/a/api/mango/rights"):
                return await route.fulfill(json={"key": wrap(KEY), "iv": wrap(IV)})
            if url.endswith("/a/api/session/"):
                return await route.fulfill(json={"user": {"id": OWNER}})
            if url.endswith("/a/api/feed/v3"):
                return await route.fulfill(
                    json={"clips": [{"id": CLIP, "user_id": OWNER, "title": TITLE}], "has_more": False}
                )
            if url.startswith("https://cdn1.suno.ai/"):
                return await route.fulfill(
                    body=CIPHER, content_type="audio/mp4", headers={"content-length": str(len(CIPHER))}
                )
            return await route.fulfill(body=PAGE, content_type="text/html")

        await context.route("https://**/*", route)

        worker = (
            context.service_workers[0] if context.service_workers else await context.wait_for_event("serviceworker")
        )
        id_ok = _extension_id(EXT) == worker.url.split("/")[2]
        print("extension ID computed from its path:", id_ok)
        page = await context.new_page()
        page.on("console", lambda msg: msg.type == "error" and errors.append(msg.text))
        page.on("pageerror", lambda err: errors.append(str(err)))
        # Record the rate-limit pauses but fast-forward through them.
        await page.add_init_script("""
            globalThis.pauses = [];
            const realTimeout = globalThis.setTimeout;
            globalThis.setTimeout = (task, delay, ...rest) => {
                if (delay >= 30_000 && location.protocol === "chrome-extension:") {
                    globalThis.pauses.push(delay);
                    delay = 50;
                }
                return realTimeout(task, delay, ...rest);
            };
        """)
        await page.goto(f"chrome-extension://{worker.url.split('/')[2]}/library.html")
        await page.evaluate(
            """library => chrome.storage.local.set({ library })""",
            {
                "schema": "sunatra.library.v1",
                "exported_at": "2026-11-29T00:00:00.000Z",
                "clips": {CLIP: {"title": TITLE, "artist": "Artist", "duration": 1.5}},
            },
        )
        await page.reload()
        suno = await context.new_page()
        await suno.goto("https://suno.com/me")
        await page.wait_for_selector("#tracks input[type=checkbox]")

        original = await save(page, "original")
        pauses = await page.evaluate("globalThis.pauses")
        pause_ok = not limited and pauses == [30_000, 60_000]
        print("paused for both rate limits:", pause_ok, pauses)
        original_bytes = original.read_bytes()
        print("original:", original.name, len(original_bytes), "bytes-ok:", original_bytes == PLAIN)
        print("original stays ticked-free:", await page.inner_text("#selection"))

        mp3 = await save(page, "mp3")
        mp3_bytes = mp3.read_bytes()
        print(
            "mp3:",
            mp3.name,
            len(mp3_bytes),
            "id3:",
            mp3_bytes[:3] == b"ID3",
            "title:",
            TITLE.encode("utf-16-le") in mp3_bytes,
        )
        print("summary:", await page.inner_text("#summary"))
        remembered = (await page.evaluate("chrome.storage.local.get('downloaded')"))["downloaded"] == [CLIP]
        print("remembered as downloaded:", remembered, await page.inner_text(".track-meta"))
        scanned = await page.evaluate("globalThis.sunatraScan()")
        scan_ok = scanned["schema"] == "sunatra.library.v1" and scanned["clips"] == {CLIP: {"title": TITLE}}
        print("sunatra-cli scan hook:", scan_ok)
        print("errors:", errors)
        # Chrome derives the extension from the MIME type here, so audio/mp4 lands as .mp4.
        ok = (
            original.suffix in {".m4a", ".mp4"}
            and original_bytes == PLAIN
            and mp3.suffix == ".mp3"
            and mp3_bytes[:3] == b"ID3"
            and len(mp3_bytes) > 1000
            and TITLE.encode("utf-16-le") in mp3_bytes
            and remembered
            and scan_ok
            and id_ok
            and pause_ok
            and not errors
        )
        await context.close()
        return 0 if ok else 1


sys.exit(asyncio.run(main()))
