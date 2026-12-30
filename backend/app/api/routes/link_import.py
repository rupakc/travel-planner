"""POST /api/import/extract — plan a trip from a link, pasted text or
screenshots. Returns an ImportPreview for the traveller to review; planning
then runs as a normal search with ``must_include``."""

import asyncio
import base64
import binascii
import hashlib
import io
import json
import logging
from collections.abc import AsyncIterator

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import StreamingResponse

from ...agents.booking_import_agent import BookingImportAgent
from ...agents.link_import_agent import LinkImportAgent
from ...core import llm
from ...core.auth import get_current_user
from ...core.cache import get_cache
from ...core.config import settings
from ...core.rate_limit import caller_key, too_many, try_consume
from ...core.sse import guarded_stream
from ...schemas.booking_import import BookingPreview
from ...schemas.link_import import (
    MAX_IMAGES,
    ImportPreview,
    ImportRequest,
    ResolvedPlace,
    ResolvePlaceRequest,
    VideoSourceInfo,
)
from ...services.avatar import DECODE_SLOT, MAX_PIXELS
from ...services.link_fetch import (
    LinkFetchError,
    clip_bounds,
    read_link,
    video_platform,
    youtube_video_id,
    youtube_video_ref,
)
from ...services.link_import import build_preview, resolve_one_place
from ...services.video_download import staged_tiktok_video

logger = logging.getLogger(__name__)
router = APIRouter()

MAX_IMAGE_BYTES = 5 * 1024 * 1024
# Anthropic's per-image limit applies to the base64 text, so check that too
# (kept on Gemini, whose inline request limit is far larger)
MAX_IMAGE_BASE64 = 5 * 1024 * 1024
_MIN_SOURCE_CHARS = 40
_NO_PLACES_MESSAGE = (
    "We couldn't spot any places — try pasting the part of the article with the list."
)

_agent: LinkImportAgent | None = None
_booking_agent: BookingImportAgent | None = None


def get_import_agent() -> LinkImportAgent:
    global _agent
    if _agent is None:
        _agent = LinkImportAgent(settings.agents_dir)
    return _agent


def get_booking_agent() -> BookingImportAgent:
    global _booking_agent
    if _booking_agent is None:
        _booking_agent = BookingImportAgent(settings.agents_dir)
    return _booking_agent


def _fail(status: int, code: str, message: str) -> HTTPException:
    return HTTPException(status_code=status, detail={"code": code, "message": message})


def _sniff(data: bytes) -> str | None:
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if data.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if data[:6] in (b"GIF87a", b"GIF89a"):
        return "image/gif"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp"
    if data[4:8] == b"ftyp" and data[8:12] in (
        b"heic",
        b"heix",
        b"hevc",
        b"heim",
        b"heis",
        b"mif1",
        b"msf1",
    ):
        return "image/heic"
    return None


def _gif_to_png(data: bytes) -> bytes | None:
    """First frame of a GIF as PNG, or None when Pillow isn't installed.
    ValueError when it has too many pixels: the size is read from the header,
    before anything is decoded, and one image is decoded at a time."""
    try:
        from PIL import Image
    except ImportError:
        return None
    with Image.open(io.BytesIO(data), formats=["GIF"]) as img:
        if img.width * img.height > MAX_PIXELS:
            raise ValueError("too many pixels")
        with DECODE_SLOT:
            out = io.BytesIO()
            img.convert("RGBA").save(out, format="PNG")
    return out.getvalue()


def _checked_images(body: ImportRequest) -> list[dict]:
    """Runs in a worker thread: decoding megabytes must not stall the server."""
    images = body.images or []
    if len(images) > MAX_IMAGES:
        raise _fail(
            422,
            "too_many_images",
            f"Up to {MAX_IMAGES} screenshots at a time — remove a few and try again.",
        )
    checked = []
    for i, image in enumerate(images, start=1):
        if len(image.data_base64) > MAX_IMAGE_BASE64:
            raise _fail(
                422,
                "image_too_large",
                f"Screenshot {i} is too big to read. Crop it, or save it as a "
                "smaller PNG or JPEG.",
            )
        try:
            data = base64.b64decode(image.data_base64, validate=True)
        except (binascii.Error, ValueError):
            data = b""
        media_type = _sniff(data)
        declared = image.media_type.lower()
        if media_type == "image/heic" or declared in ("image/heic", "image/heif"):
            raise _fail(
                422,
                "heic_unsupported",
                "iPhone HEIC photos can't be read yet. Take a screenshot instead "
                "(screenshots are PNG), or export the photo as JPEG.",
            )
        if media_type is None:
            raise _fail(
                422,
                "unsupported_image",
                f"Screenshot {i} isn't an image we can read. Use PNG, JPEG or WebP.",
            )
        if len(data) > MAX_IMAGE_BYTES:
            raise _fail(
                422,
                "image_too_large",
                f"Screenshot {i} is over 5 MB. Crop it, or save it as a "
                "smaller PNG or JPEG.",
            )
        if media_type == "image/gif" and llm.provider() == "gemini":
            # Vertex AI reads PNG, JPEG and WebP but not GIF
            try:
                png = _gif_to_png(data)
            except Exception:
                png = None
            if png is None:
                raise _fail(
                    422,
                    "gif_unsupported",
                    f"Screenshot {i} is a GIF, which we can't read. Save it as "
                    "PNG or JPEG and try again.",
                )
            if len(png) > MAX_IMAGE_BYTES:
                raise _fail(
                    422,
                    "image_too_large",
                    f"Screenshot {i} is too big to read. Crop it, or save it as a "
                    "smaller PNG or JPEG.",
                )
            media_type, data = "image/png", png
        checked.append(
            {"media_type": media_type, "data_base64": base64.b64encode(data).decode()}
        )
    return checked


def _cache_key(body: ImportRequest) -> str:
    raw = json.dumps(body.model_dump(), sort_keys=True).encode()
    return "import:" + hashlib.sha256(raw).hexdigest()


@router.post("/import/extract", response_model=ImportPreview)
async def extract_trip(
    body: ImportRequest, user: dict = Depends(get_current_user)
) -> dict:
    kind = body.kind
    images = (
        await asyncio.to_thread(_checked_images, body) if kind == "images" else None
    )

    cache = get_cache()
    key = await asyncio.to_thread(_cache_key, body)
    if key in cache:
        return cache[key]

    agent = get_import_agent()
    source: dict = {"kind": kind}
    if kind == "url":
        try:
            content = await read_link(body.url)
        except LinkFetchError as exc:
            raise _fail(422, exc.code, exc.message) from exc
        source.update(
            url=body.url.strip(),
            title=content.title or None,
            site_name=content.site_name or None,
            favicon_url=content.favicon_url or None,
            author=content.author or None,
        )
        text = content.as_source_text()
        if len(content.text.strip()) + len(content.description) < _MIN_SOURCE_CHARS:
            raise _fail(
                422,
                "empty_page",
                "We couldn't read any text on that page. Paste the part of the "
                "article with the places, or drop a screenshot instead.",
            )
        result = await agent.run(text=text, source_kind="url")
    elif kind == "text":
        result = await agent.run(text=body.text.strip(), source_kind="text")
    else:
        result = await agent.run(images=images, source_kind="images")

    if paused := llm.user_error(result):
        raise _fail(503, paused["error_code"], paused["error"])
    if result.get("error"):
        logger.warning("Link import extraction failed: %s", result["error"])
        raise _fail(
            502,
            "extract_failed",
            "Our trip reader is busy right now. Give it a few seconds and try again.",
        )

    preview = await build_preview(result, source)
    if not preview["places"] and not preview["unresolved"]:
        raise _fail(
            422,
            "no_places",
            "We couldn't spot any places — try pasting the part of the article "
            "with the list.",
        )
    cache[key] = preview
    return preview


# ── SSE streaming import (full YouTube video understanding lives here) ────
#
# The ONLY place full video understanding runs (M1): the plain POST endpoint
# above stays caption/metadata-only for YouTube so an old SPA's 90s axios
# timeout can't abort a ~240s video call. Same request body; frames are
# `data: {json}\n\n` with types stage/preview/done/error. Error codes are the
# same as _fail(...) above plus video_unsupported/video_live/video_private, so
# both clients reuse their existing error cards.


def _sse(payload: dict) -> str:
    return f"data: {json.dumps(payload)}\n\n"


def _stage(name: str) -> str:
    return _sse({"type": "stage", "stage": name})


def _error_frame(code: str, message: str) -> str:
    return _sse({"type": "error", "error": message, "error_code": code})


def _stream_cache_key(identity: str, content_read: str, clip: int) -> str:
    """``importvideo:`` namespace keyed on a canonical ``identity`` (the video
    id for a video, the text/image payload or the URL otherwise) + content_read
    + clip, so (a) the caption preview and the video preview for one URL never
    poison each other, (b) a dropped-then-retried stream hits the cache (no
    double Gemini bill), and (c) the same clip reached by different URL forms of
    one video — ``watch?v=X``, ``youtu.be/X``, ``shorts/X``, ``&t=30``,
    ``&feature=share`` — shares a single key, so an abuser can't re-bill the
    full video call by tweaking the query string."""
    raw = json.dumps(
        {"id": identity, "content_read": content_read, "clip": clip},
        sort_keys=True,
    ).encode()
    return "importvideo:" + hashlib.sha256(raw).hexdigest()


def _result_error(result: dict) -> tuple[str, str] | None:
    """(code, message) for a failed extraction, mirroring the non-stream
    _fail(...) codes, or None when the result is usable."""
    if paused := llm.user_error(result):
        return paused["error_code"], paused["error"]
    if result.get("error"):
        return (
            "extract_failed",
            "Our trip reader is busy right now. Give it a few seconds and try again.",
        )
    return None


def _video_block(
    platform: str,
    kind: str,
    content_read: str,
    duration: int | None,
    clipped: bool,
    clip: int,
) -> dict:
    """The additive ``source.video`` block, built and validated through
    ``VideoSourceInfo`` (so the schema isn't dead and the literals are checked)."""
    return VideoSourceInfo(
        platform=platform,
        kind=kind,
        content_read=content_read,
        duration_seconds=duration,
        clipped=clipped,
        clip_seconds=clip,
    ).model_dump()


def _outcome(preview: dict | None, *, watched: bool) -> dict:
    """A cached terminal outcome: a preview, or ``None`` for a no_places
    result. ``watched`` keeps the replay's stage story honest (the video path
    replays "watching", the caption/text path "understanding")."""
    return {"preview": preview, "watched": watched}


async def _finish_preview(
    result: dict,
    source: dict,
    video_info: dict | None,
    ckey: str | None,
    cache,
    *,
    watched: bool,
) -> AsyncIterator[str]:
    """finding → mapping → preview → done (or a single no_places error).

    The SUCCESSFUL terminal outcome is cached under ``ckey`` — a preview, or a
    no_places result (both non-transient: the read completed, we just found no
    or some places) — so an identical retry replays from cache instead of
    re-billing the read. Transient failures never reach here (they error out
    earlier and stay retryable)."""
    yield _stage("finding")
    full_source = {**source, "video": video_info} if video_info else source
    preview = await build_preview(result, full_source)
    yield _stage("mapping")
    if not preview["places"] and not preview["unresolved"]:
        if ckey is not None:
            cache[ckey] = _outcome(None, watched=watched)
        yield _error_frame("no_places", _NO_PLACES_MESSAGE)
        return
    if ckey is not None:
        cache[ckey] = _outcome(preview, watched=watched)
    yield _sse({"type": "preview", "data": preview})
    yield _sse({"type": "done"})


async def _replay(outcome: dict) -> AsyncIterator[str]:
    """Re-emit a cached terminal outcome with its honest stage story (no model
    call): a preview+done, or the no_places error for a cached empty result."""
    yield _stage("watching" if outcome.get("watched") else "understanding")
    yield _stage("finding")
    yield _stage("mapping")
    if outcome.get("preview") is None:
        yield _error_frame("no_places", _NO_PLACES_MESSAGE)
        return
    yield _sse({"type": "preview", "data": outcome["preview"]})
    yield _sse({"type": "done"})


async def _extract_stream(
    body: ImportRequest, images: list[dict] | None
) -> AsyncIterator[str]:
    kind = body.kind
    cache = get_cache()
    agent = get_import_agent()
    source: dict = {"kind": kind}
    try:
        yield _stage("reading")

        if kind == "url":
            vp = video_platform(body.url)
            do_video = (
                vp is not None
                and vp[0] == "youtube"
                and llm.supports_video()
                and settings.import_video_enabled
            )
            # The video id keys the video (and the video→caption fallback)
            # outcome cache. Parsed here, pure and network-free, so a cached
            # replay is served BEFORE the ~2MB watch-page duration fetch. The
            # key uses the clip SETTING, not the duration-derived end, so it is
            # knowable pre-fetch and every URL form of the same clip shares it.
            video_id = youtube_video_id(body.url) if do_video else None
            vkey = (
                _stream_cache_key(video_id, "video", settings.import_video_clip_seconds)
                if video_id
                else None
            )
            if vkey is not None and (cached := cache.get(vkey)) is not None:
                async for f in _replay(cached):
                    yield f
                return

            # TikTok VIDEO download path (OFF by default). Vertex can't fetch a
            # TikTok URL itself, so we download the public clip and hand Gemini
            # the bytes via GCS — same understanding as YouTube. Keyed on the
            # canonical URL (there is no cheap pre-fetch id); the key uses the
            # clip SETTING so the caption fallback shares it and a retry never
            # re-downloads.
            do_download = (
                vp is not None
                and vp[0] == "tiktok"
                and llm.supports_video()
                and settings.import_video_download_enabled
                and bool(settings.import_video_bucket)
            )
            dlkey = (
                _stream_cache_key(
                    body.url.strip(), "video", settings.import_video_clip_seconds
                )
                if do_download
                else None
            )
            if dlkey is not None and (cached := cache.get(dlkey)) is not None:
                async for f in _replay(cached):
                    yield f
                return

            if do_video:
                ref = None
                try:
                    ref = await youtube_video_ref(body.url)
                except LinkFetchError as exc:
                    # A playlist/channel/search or a live stream is not a video
                    # we can watch: surface it. Private/unavailable → caption.
                    if exc.code in ("video_unsupported", "video_live"):
                        yield _error_frame(exc.code, exc.message)
                        return
                if ref is not None:
                    # Canonical id key (matches the pre-fetch vkey above);
                    # re-check in case a peer request filled it during the fetch.
                    vkey = _stream_cache_key(
                        ref.video_id, "video", settings.import_video_clip_seconds
                    )
                    if (cached := cache.get(vkey)) is not None:
                        async for f in _replay(cached):
                            yield f
                        return
                    end, clipped = clip_bounds(
                        ref.duration_s, settings.import_video_clip_seconds
                    )
                    yield _stage("watching")
                    result = await agent.run(video_url=ref.watch_url, clip_seconds=end)
                    err = _result_error(result)
                    if err and err[0] in llm.USER_ERROR_CODES:
                        yield _error_frame(*err)  # spend cap / billing mid-run
                        return
                    if err is None:
                        source.update(
                            url=body.url.strip(),
                            site_name="YouTube",
                            favicon_url="https://www.youtube.com/favicon.ico",
                        )
                        video_info = _video_block(
                            "youtube", ref.kind, "video", ref.duration_s, clipped, end
                        )
                        async for f in _finish_preview(
                            result, source, video_info, vkey, cache, watched=True
                        ):
                            yield f
                        return
                    # Any other video failure (transient/malformed/busy) →
                    # honest fallback to caption. The caption outcome is cached
                    # under the video id (vkey) too, so a retry of this URL
                    # replays from cache instead of re-billing the video read.

            if do_download:
                clip = settings.import_video_clip_seconds
                yield _stage("watching")
                dl_result = None
                # Download + stage the public clip for the one Gemini read; the
                # gs:// object and temp file are cleaned up on block exit.
                async with staged_tiktok_video(
                    body.url, settings.import_video_bucket
                ) as gs_uri:
                    if gs_uri is not None:
                        dl_result = await agent.run(video_url=gs_uri, clip_seconds=clip)
                if dl_result is not None:
                    err = _result_error(dl_result)
                    if err and err[0] in llm.USER_ERROR_CODES:
                        yield _error_frame(*err)  # spend cap / billing mid-run
                        return
                    if err is None:
                        source.update(
                            url=body.url.strip(),
                            site_name="TikTok",
                            favicon_url="https://www.tiktok.com/favicon.ico",
                        )
                        video_info = _video_block(
                            "tiktok", vp[1], "video", None, False, clip
                        )
                        async for f in _finish_preview(
                            dl_result,
                            source,
                            video_info,
                            dlkey,
                            cache,
                            watched=True,
                        ):
                            yield f
                        return
                # Download blocked/rate-limited/too big, staging failed, or the
                # read errored → honest fallback to the TikTok oEmbed caption.
                # The caption outcome caches under dlkey so a retry of this URL
                # doesn't re-download.

            # Caption / normal URL path (primary, or the YouTube video fallback).
            try:
                content = await read_link(body.url)
            except LinkFetchError as exc:
                yield _error_frame(exc.code, exc.message)
                return
            source.update(
                url=body.url.strip(),
                title=content.title or None,
                site_name=content.site_name or None,
                favicon_url=content.favicon_url or None,
                author=content.author or None,
            )
            text = content.as_source_text()
            if len(content.text.strip()) + len(content.description) < _MIN_SOURCE_CHARS:
                yield _error_frame(
                    "empty_page",
                    "We couldn't read any text on that page. Paste the part of "
                    "the article with the places, or drop a screenshot instead.",
                )
                return
            video_info = (
                _video_block(
                    vp[0],
                    vp[1],
                    "caption",
                    None,
                    False,
                    settings.import_video_clip_seconds,
                )
                if vp is not None
                else None
            )
            content_read = "caption" if vp is not None else "page"
            # A video fallback caches under the video key (YouTube id vkey, or
            # TikTok url dlkey) so a retry doesn't re-read/re-download the video;
            # a primary caption/page import caches under its own canonical URL
            # key.
            ckey = vkey or dlkey or _stream_cache_key(body.url.strip(), content_read, 0)
            if (cached := cache.get(ckey)) is not None:
                async for f in _replay(cached):
                    yield f
                return
            yield _stage("understanding")
            result = await agent.run(text=text, source_kind="url")
        elif kind == "text":
            video_info = None
            ckey = _stream_cache_key(body.text.strip(), "text", 0)
            if (cached := cache.get(ckey)) is not None:
                async for f in _replay(cached):
                    yield f
                return
            yield _stage("understanding")
            result = await agent.run(text=body.text.strip(), source_kind="text")
        else:  # images
            video_info = None
            ckey = _stream_cache_key(
                json.dumps(body.model_dump().get("images"), sort_keys=True),
                "images",
                0,
            )
            if (cached := cache.get(ckey)) is not None:
                async for f in _replay(cached):
                    yield f
                return
            yield _stage("understanding")
            result = await agent.run(images=images, source_kind="images")

        if (err := _result_error(result)) is not None:
            if err[0] == "extract_failed":
                logger.warning("Link import stream extraction failed: %s", result)
            yield _error_frame(*err)
            return
        async for f in _finish_preview(
            result, source, video_info, ckey, cache, watched=False
        ):
            yield f
    except Exception:  # noqa: BLE001 — never leak a stack trace into the stream
        logger.exception("Link import stream crashed")
        yield _error_frame(
            "extract_failed",
            "Our trip reader is busy right now. Give it a few seconds and try again.",
        )


@router.post("/import/extract/stream")
async def extract_trip_stream(
    body: ImportRequest, request: Request, user: dict = Depends(get_current_user)
):
    """Streaming sibling of /import/extract (SSE). The only endpoint that reads
    a YouTube video in full. Additive: same request body, old endpoint
    unchanged. The video sub-budget and spend cap are checked synchronously
    here, before the StreamingResponse opens, so an over-limit caller or a
    paused AI service gets a clean 429/503 instead of a one-frame error."""
    kind = body.kind
    images = (
        await asyncio.to_thread(_checked_images, body) if kind == "images" else None
    )
    # Decide whether this is a genuine video attempt BEFORE the budget check,
    # using the pure, network-free classify — and mirror the EXACT do_video
    # condition used inside _extract_stream, so a video request can't dodge the
    # budget. The import_video sub-budget is consumed ONLY for a real video
    # attempt; text/image/plain-url stream imports keep just the shared `import`
    # router bucket (20) and are not throttled by the smaller video bucket.
    vp = video_platform(body.url) if body.kind == "url" else None
    do_video = (
        vp is not None
        and vp[0] == "youtube"
        and llm.supports_video()
        and settings.import_video_enabled
    )
    # A TikTok download+read is at least as costly as a YouTube read, so it draws
    # on the same tighter video bucket (mirror the EXACT do_download condition
    # from _extract_stream).
    do_download = (
        vp is not None
        and vp[0] == "tiktok"
        and llm.supports_video()
        and settings.import_video_download_enabled
        and bool(settings.import_video_bucket)
    )
    # Admins are exempt from rate_limit() everywhere (mirrors the daily-quota
    # exemption); the hand-rolled consume must honor that too.
    if (do_video or do_download) and not (user and user.get("is_admin")):
        wait = try_consume("import_video", caller_key(request, user))
        if wait is not None:
            raise too_many(wait)
    if llm.spend_cap_active():
        err = llm.pause_error()
        raise _fail(503, err.user_code, str(err))

    return StreamingResponse(
        guarded_stream(
            _extract_stream(body, images), keepalive=settings.sse_keepalive_seconds
        ),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@router.post("/import/booking", response_model=BookingPreview)
async def extract_booking(
    body: ImportRequest, user: dict = Depends(get_current_user)
) -> dict:
    """Parse a booking confirmation (link, pasted text or screenshots) into
    reviewable flights, stays and ground transport. Additive sibling of
    /import/extract; shares the import rate bucket and image checks."""
    kind = body.kind
    images = (
        await asyncio.to_thread(_checked_images, body) if kind == "images" else None
    )

    cache = get_cache()
    key = "booking:" + (await asyncio.to_thread(_cache_key, body))[len("import:") :]
    if key in cache:
        return cache[key]

    agent = get_booking_agent()
    source: dict = {"kind": kind}
    if kind == "url":
        try:
            content = await read_link(body.url)
        except LinkFetchError as exc:
            raise _fail(422, exc.code, exc.message) from exc
        source.update(
            url=body.url.strip(),
            title=content.title or None,
            site_name=content.site_name or None,
        )
        text = content.as_source_text()
        if len(content.text.strip()) + len(content.description) < _MIN_SOURCE_CHARS:
            raise _fail(
                422,
                "empty_page",
                "We couldn't read any text on that page. Paste the booking "
                "confirmation, or drop a screenshot instead.",
            )
        result = await agent.run(text=text, source_kind="url")
    elif kind == "text":
        result = await agent.run(text=body.text.strip(), source_kind="text")
    else:
        result = await agent.run(images=images, source_kind="images")

    if paused := llm.user_error(result):
        raise _fail(503, paused["error_code"], paused["error"])
    if result.get("error"):
        logger.warning("Booking import extraction failed: %s", result["error"])
        raise _fail(
            502,
            "extract_failed",
            "Our booking reader is busy right now. Give it a few seconds and "
            "try again.",
        )

    preview = BookingPreview(
        flights=result.get("flights", []),
        stays=result.get("stays", []),
        ground=result.get("ground", []),
        source=source,
    )
    if preview.is_empty:
        raise _fail(
            422,
            "no_bookings",
            "We couldn't find any booking details — paste the confirmation "
            "email, or drop a screenshot of it.",
        )
    out = preview.model_dump()
    cache[key] = out
    return out


@router.post("/import/resolve-place", response_model=ResolvedPlace)
async def resolve_place_for_import(
    body: ResolvePlaceRequest, user: dict = Depends(get_current_user)
) -> dict:
    """Place one "Couldn't place" spot in the town the traveller typed."""
    resolved = await resolve_one_place(body.model_dump())
    if resolved is None:
        raise _fail(
            422,
            "city_not_found",
            f"We couldn't find a town called “{body.city}”. Check the spelling, "
            "or add the country (e.g. “Porto, Portugal”).",
        )
    return resolved
