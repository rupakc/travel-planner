"""Download a public TikTok video with yt-dlp and stage it in GCS so Vertex
Gemini can read it by ``gs://`` URI — the same video understanding a YouTube
link gets, but from a downloaded file (Vertex only *fetches* YouTube URLs
itself; any other platform must be handed real bytes).

Design notes / honesty:

* **TikTok only.** Instagram is deliberately not handled: there is no reliable
  cookieless way to download a public reel, and an IG app / Graph API cannot
  return a stranger's video file (oEmbed gives embed HTML + a thumbnail, never
  the media). Instagram keeps the honest screenshot/caption fallback. The
  backup approach for IG (logged-in cookies + a residential proxy, run from a
  non-datacenter IP) is recorded in the backlog.
* **Never raises.** The one entry point, :func:`staged_tiktok_video`, yields
  ``None`` on any failure (blocked, rate-limited, too big, timeout, staging) so
  the caller falls back to the caption path. Platform-side datacenter-IP
  rate-limiting we cannot control; a throttled download simply becomes a
  caption import.
* **Bounded for a tiny VM.** Downloads are gated to a small concurrency, the
  deadline is enforced *inside* the worker thread (a yt-dlp progress hook, not
  just an ``asyncio`` timeout that can't stop a thread), the size cap is checked
  from the file on disk before anything is read into memory, and the clip is
  streamed to GCS from the file (never buffered twice). mp4 only, so the mime we
  hand Gemini/GCS is never a lie.
* **Whole clip, capped.** TikTok videos are short, so the whole file is fetched
  (no ffmpeg re-encode); the 5-minute cap is still enforced by the Gemini
  ``video_metadata`` end-offset the agent sets, so the model never reads — or is
  billed for — more than ``import_video_clip_seconds``.
* **Staged, then deleted.** The clip lives in ``import_video_bucket`` only for
  the one Gemini read and is deleted in a ``finally`` right after. (A SIGKILL
  between upload and delete could orphan one object; set a short lifecycle rule
  on the ``import-video/`` prefix as belt-and-suspenders — see docs.)

OFF by default (``settings.import_video_download_enabled``); see config.py.
"""

from __future__ import annotations

import asyncio
import logging
import tempfile
import time
import uuid
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager, suppress
from pathlib import Path

from app.core.config import settings

log = logging.getLogger(__name__)

_MIB = 1024 * 1024
_DOWNLOAD_CONCURRENCY = 2  # mirror the 2-slot Gemini video gate
_download_semaphore: asyncio.Semaphore | None = None


def _get_download_semaphore() -> asyncio.Semaphore:
    global _download_semaphore
    if _download_semaphore is None:
        _download_semaphore = asyncio.Semaphore(_DOWNLOAD_CONCURRENCY)
    return _download_semaphore


class _DownloadAborted(Exception):
    """Raised inside the worker thread to stop yt-dlp at a deadline / size cap."""


def _redact(url: str) -> str:
    """A log-safe form of the URL: scheme+host+path, no query string."""
    base, _, _ = url.partition("?")
    return base[:120]


def _download_blocking(
    url: str, dest_dir: str, max_bytes: int, deadline_s: float
) -> str | None:
    """Fetch the public mp4 to ``dest_dir`` with yt-dlp; return its path, or
    ``None`` on any failure or if it exceeds ``max_bytes``. Pure/blocking — call
    it in a thread. Never raises.

    The deadline and size cap are enforced *inside* this call via a yt-dlp
    progress hook, so the worker thread stops itself instead of lingering after
    an outer ``asyncio`` timeout (which cannot cancel a thread)."""
    try:
        import yt_dlp
    except Exception:  # pragma: no cover - dependency guard
        log.warning("yt-dlp not installed; video download disabled")
        return None

    start = time.monotonic()

    def _hook(status: dict) -> None:
        if time.monotonic() - start > deadline_s:
            raise _DownloadAborted("deadline")
        got = status.get("downloaded_bytes") or 0
        if got > max_bytes:
            raise _DownloadAborted("too big")

    out_tmpl = str(Path(dest_dir) / "clip.%(ext)s")
    opts = {
        "outtmpl": out_tmpl,
        "quiet": True,
        "no_warnings": True,
        "noplaylist": True,
        "noprogress": True,
        "cachedir": False,
        "retries": 1,
        "socket_timeout": 20,
        "progress_hooks": [_hook],
        # mp4 only: never hand Gemini/GCS a container we'd mislabel as mp4. No
        # mp4 available → download "fails" and we fall back to the caption.
        "format": f"best[ext=mp4][filesize<{max_bytes}]/best[ext=mp4]/mp4",
        "max_filesize": max_bytes,
    }
    try:
        with yt_dlp.YoutubeDL(opts) as ydl:
            ydl.download([url])
    except Exception as exc:  # noqa: BLE001 - never propagate; fall back to caption
        log.info("video download failed for %s: %s", _redact(url), exc)
        return None

    files = sorted(p for p in Path(dest_dir).iterdir() if p.is_file())
    if not files:
        log.info("video download produced no file for %s", _redact(url))
        return None
    path = files[0]
    # Stat the file on disk — do NOT read it into memory to measure it.
    size = path.stat().st_size
    if size <= 0 or size > max_bytes:
        log.info(
            "video download empty or over cap (%d bytes) for %s",
            size,
            _redact(url),
        )
        return None
    return str(path)


@asynccontextmanager
async def staged_tiktok_video(url: str, bucket: str) -> AsyncIterator[str | None]:
    """Download a public TikTok clip and stage it in ``bucket`` for the duration
    of the ``with`` block, yielding its ``gs://`` URI — or ``None`` on any
    failure (caller falls back to the caption path). The clip is streamed to GCS
    from disk (never buffered twice) and the object + temp file are removed on
    exit. Never raises out of the context; concurrency is gated to a small
    number so a burst can't exhaust the VM's threads or memory."""
    max_bytes = max(1, settings.import_video_max_mb) * _MIB
    deadline_s = settings.import_video_download_timeout_s
    name = f"import-video/{uuid.uuid4().hex}.mp4"
    uploaded = False
    sem = _get_download_semaphore()
    await sem.acquire()
    try:
        with tempfile.TemporaryDirectory(prefix="voyager-vid-") as tmp:
            try:
                path = await asyncio.wait_for(
                    asyncio.to_thread(
                        _download_blocking, url, tmp, max_bytes, deadline_s
                    ),
                    # Outer bound: the in-thread hook already stops at
                    # deadline_s; give it headroom to unwind + clean up.
                    timeout=deadline_s + 15,
                )
            except (TimeoutError, asyncio.CancelledError):
                log.info("video download timed out for %s", _redact(url))
                path = None
            except Exception as exc:  # noqa: BLE001 - defensive; fall back
                log.info("video download errored for %s: %s", _redact(url), exc)
                path = None

            if path is None:
                yield None
                return

            try:
                from google.cloud import storage
            except Exception:  # pragma: no cover - dependency guard
                log.warning("google-cloud-storage missing; staging disabled")
                yield None
                return

            def _upload() -> None:
                storage.Client().bucket(bucket).blob(name).upload_from_filename(
                    path, content_type="video/mp4"
                )

            try:
                await asyncio.to_thread(_upload)
                uploaded = True
            except Exception as exc:  # noqa: BLE001 - fall back to caption
                log.info("video staging upload failed: %s", exc)
                yield None
                return

            yield f"gs://{bucket}/{name}"
    finally:
        if uploaded:

            def _delete() -> None:
                from google.cloud import storage

                storage.Client().bucket(bucket).blob(name).delete()

            with suppress(Exception):
                await asyncio.to_thread(_delete)
        sem.release()
