# Backlog: Instagram public-video download (Option B — deferred)

**Status:** deferred backup. Not built. Recorded 2026-12-30 at the owner's request.

**Context.** Legal cleared downloading public TikTok/Instagram videos with
yt-dlp/Instaloader for **internal, non-commercial testing**, given that prod
access is admin-provisioned-only and every user is Legal-reviewed (re-evaluate
before any commercial use). We shipped the real download→Gemini path for
**TikTok + YouTube** (behind `IMPORT_VIDEO_DOWNLOAD_ENABLED`, OFF by default;
see `docs/Configuration.md`). **Instagram was deliberately left on the honest
screenshot/caption fallback** — this is the "Option A" the owner chose, with
Option B (below) kept as the backup if Option A proves insufficient.

## Why Instagram is hard (research 2026-12-30)

- **No official API returns a stranger's public reel video file.** oEmbed (now
  tokenless) gives embed HTML + a thumbnail only, and Meta's terms prohibit
  using its media beyond front-end embedding. Graph API `media_url` is only for
  accounts you own/manage (omitted if copyrighted). Basic Display API is
  deprecated. **So creating an IG app / "service account" does not help.**
- **yt-dlp anonymous (no cookies) is unreliable and trending to broken** — public
  reels that play in a browser return "empty media response" without cookies
  (yt-dlp #17074).
- **Anonymous access is hard rate-limited, worst from datacenter IPs.** A yt-dlp
  maintainer notes logged-out users get only a handful of posts before every
  request is redirected to login for ~24h (429 / `is_from_rle`). Cloud/GCP IPs
  (our prod VM) are treated far more strictly than home/mobile.

### Empirically confirmed from a cloud IP (2026-12-30)

Run directly, not assumed — Instaloader 4.16.2 and the latest yt-dlp, anonymous
(no cookies), from a datacenter IP (the same class as the prod VM), against
public accounts/reels:

- **Instaloader:** `Profile.from_username` for `@nasa` and `@instagram` (both
  public) → `LoginRequiredException: Redirected to login page. Use --login or
  --load-cookies.` Instagram gates even a public profile's post list behind
  login for anonymous datacenter requests.
- **yt-dlp:** every reel/post URL → `HTTP Error 429: Too Many Requests` on the
  very first request, with no prior traffic from this host.

Both tools fail anonymously, by the two distinct mechanisms above. This matches
the research and is why an IG app/service account does not help — only a
logged-in account cookie (Option B) changes the outcome.

## Option B (the backup, if we ever need IG video)

Only a **logged-in session (throwaway account) cookie** meaningfully improves
yt-dlp's success on public reels — an *account*, not an app — and from the GCP
datacenter IP it will likely still need a **residential proxy**. Both carry
ToS/ban risk. Concretely, if pursued:

1. Add optional settings (unused today): `IMPORT_VIDEO_COOKIES_FILE` (Netscape
   cookies.txt for a throwaway IG account) and `IMPORT_VIDEO_PROXY` (residential
   proxy URL). Wire both into `services/video_download.py` yt-dlp opts
   (`cookiefile`, `proxy`) and widen the route's `do_download` to include
   `instagram` when a cookies file is configured.
2. Prefer running IG downloads from a **non-datacenter IP** (a dev box or a
   residential-proxied egress), not the bare prod VM.
3. Keep the same graceful fallback to the screenshot/caption path on any
   failure, and the same OFF-by-default gating.
4. Re-confirm Legal scope before any commercial use.

**Owner action if adopting:** provision a throwaway IG account + cookies and a
residential proxy; the code changes above are small and additive. Until then,
Instagram stays on the honest screenshot/caption fallback.
