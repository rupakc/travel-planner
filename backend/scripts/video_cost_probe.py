#!/usr/bin/env python3
"""Manual cost/viability spike for link-import VIDEO understanding. NEVER CI.

Runs ONE real Gemini call on a public YouTube video, clipped and at the exact
media-resolution / fps the app uses (core/llm._gemini_kwargs), and prints the
token usage (with the per-modality breakdown when the provider returns it) plus
an estimated cost. This answers the two go/no-go questions in the build spec:

  1. Does the prod project accept the YouTube ``file_data`` video part?
     -> the call succeeds, or it raises with the provider's reason.
  2. Is a >5-min video billed only for the 300s clip (not full length)?
     -> compare total tokens for --clip 300 vs a longer clip; watch the AUDIO
        and VIDEO modality lines.

Credentials (same resolution as the app, Vertex first):
  * Vertex (prod path):   GCP_PROJECT=voyager-prod-ohzkl [GCP_LOCATION=global]
                          with Application Default Credentials.
  * AI Studio (local):    GEMINI_API_KEY=<key>  (reaches
                          generativelanguage.googleapis.com; the token math and
                          the file_data acceptance are the same as Vertex).

Examples:
  GCP_PROJECT=voyager-prod-ohzkl python3 scripts/video_cost_probe.py \
      --url https://www.youtube.com/watch?v=<id>
  GEMINI_API_KEY=... python3 scripts/video_cost_probe.py \
      --url https://www.youtube.com/watch?v=<id> --clip 300 --model gemini-3.5-flash-lite

Prices are a placeholder (--price-in / --price-out, USD per 1M tokens): confirm
the real numbers against the prod project's Vertex pricing before trusting the $.
"""

from __future__ import annotations

import argparse
import os
import re
import sys
import time

# Mirror core/llm._NO_MINIMAL: these tiers reject the `minimal` thinking level.
_NO_MINIMAL = re.compile(r"^gemini-3\.[78]-flash$")


def _client():
    from google import genai

    api_key = os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY")
    if api_key:
        return genai.Client(api_key=api_key), "ai_studio"
    project = os.environ.get("GCP_PROJECT") or os.environ.get("GOOGLE_CLOUD_PROJECT")
    if project:
        location = os.environ.get("GCP_LOCATION", "global")
        return genai.Client(vertexai=True, project=project, location=location), "vertex"
    sys.exit(
        "No credentials: set GEMINI_API_KEY (AI Studio) or GCP_PROJECT (+ ADC) "
        "for Vertex. See the module docstring."
    )


def _modality_lines(details) -> list[str]:
    out = []
    for d in details or []:
        modality = getattr(d, "modality", None)
        count = getattr(d, "token_count", None)
        if modality is not None and count is not None:
            name = getattr(modality, "name", str(modality))
            out.append(f"    {name:<8} {count:>8,}")
    return out


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--url", required=True, help="Public YouTube watch URL")
    ap.add_argument("--clip", type=int, default=300, help="Clip seconds (default 300)")
    ap.add_argument(
        "--fps", type=float, default=1.0, help="Frames per second (default 1.0)"
    )
    ap.add_argument("--model", default="gemini-3.5-flash-lite", help="Gemini model id")
    ap.add_argument(
        "--price-in", type=float, default=0.10, help="USD / 1M input tokens"
    )
    ap.add_argument(
        "--price-out", type=float, default=0.40, help="USD / 1M output tokens"
    )
    ap.add_argument(
        "--videos-per-month",
        type=int,
        default=1000,
        help="For the projected monthly cost line",
    )
    args = ap.parse_args()

    from google.genai import types

    client, backend = _client()
    print(f"provider={backend} model={args.model} clip={args.clip}s fps={args.fps}")

    contents = [
        types.Content(
            role="user",
            parts=[
                types.Part(
                    file_data=types.FileData(file_uri=args.url, mime_type="video/mp4"),
                    video_metadata=types.VideoMetadata(
                        start_offset="0s", end_offset=f"{args.clip}s", fps=args.fps
                    ),
                ),
                types.Part.from_text(
                    text=(
                        "Watch and listen to this travel video. List the real, "
                        "mappable place names shown or named, as a JSON array of "
                        "strings. Invent nothing; omit anything you cannot verify."
                    )
                ),
            ],
        )
    ]
    # Mirror core/llm: minimal thinking, bumped to low for a tier that rejects
    # minimal (3.7/3.8 Flash), plus a representative system prompt, so the token
    # count and $ reflect the real call — not an optimistic bare request.
    thinking = "LOW" if _NO_MINIMAL.fullmatch(args.model) else "MINIMAL"
    config = types.GenerateContentConfig(
        system_instruction=(
            "You are a travel place-extraction agent. Read what is said and shown "
            "in the source and return only real, commonly mappable place names."
        ),
        media_resolution=types.MediaResolution.MEDIA_RESOLUTION_LOW,
        response_mime_type="application/json",
        thinking_config=types.ThinkingConfig(thinking_level=thinking),
        max_output_tokens=2048,
    )

    started = time.monotonic()
    try:
        resp = client.models.generate_content(
            model=args.model, contents=contents, config=config
        )
    except Exception as exc:  # noqa: BLE001 — this is a probe; show the raw reason
        print(
            f"\nFAILED after {time.monotonic() - started:.1f}s — Vertex/AI Studio "
            f"rejected the call:\n  {type(exc).__name__}: {exc}"
        )
        sys.exit(1)

    elapsed = time.monotonic() - started
    u = resp.usage_metadata
    p_in = int(getattr(u, "prompt_token_count", 0) or 0)
    p_out = int(getattr(u, "candidates_token_count", 0) or 0)
    p_think = int(getattr(u, "thoughts_token_count", 0) or 0)
    p_total = int(getattr(u, "total_token_count", 0) or 0)
    # Thinking tokens bill as output.
    cost = p_in / 1e6 * args.price_in + (p_out + p_think) / 1e6 * args.price_out

    print(f"\nOK in {elapsed:.1f}s (thinking={thinking})")
    print(f"  input tokens    {p_in:>8,}")
    for line in _modality_lines(getattr(u, "prompt_tokens_details", None)):
        print(line)
    print(f"  output tokens   {p_out:>8,}")
    print(f"  thinking tokens {p_think:>8,}")
    print(f"  total tokens    {p_total:>8,}")
    print(
        f"\n  est cost / video   ${cost:.5f}  (@ ${args.price_in}/1M in, "
        f"${args.price_out}/1M out)"
    )
    print(
        f"  est cost / month   ${cost * args.videos_per_month:.2f}  "
        f"(@ {args.videos_per_month:,} videos)"
    )
    text = (resp.text or "").strip()
    print(f"\n  model replied with {len(text)} chars (first 200):\n  {text[:200]}")


if __name__ == "__main__":
    main()
