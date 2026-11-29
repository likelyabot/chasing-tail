#!/usr/bin/env python3
"""End-to-end smoke test against a RUNNING Chasing Tail(s) server.

Usage: python3 scripts/smoke_test.py [BASE_URL]   (default http://localhost:8090)

Verifies the acceptance criteria:
  1. /healthz returns 200
  2. a second user can be created via API (multi-user capability)
  3. trip + catch CRUD round-trip (create/list/update/delete); trip responses
     expose water_slug (drives the inline per-card "in season + regs" panel)
  4. weather endpoint returns real live NWS data for Collins Lake
  5. kayak gate: Loon Lake always NO KAYAK
  6. dossier integration (2026-11-23 research-scout dossiers):
     - regs seeds match dossier §4 exactly (all four waters)
     - weather panel queries the correct USGS station IDs via OGC API
     - mid-Dec Sacramento trip recommends chinook (2/day, 4 possession)
     - Loon trip shows NO KAYAK flag AND road-status reminder
     - invalid ?date= -> 422
  7. gear: GET default shape, PUT round-trip, 422 on invalid payloads,
     DELETE resets to defaults, recommend works with edited gear
     (DB state restored before the final cleanup)
  8. inline plan: GET /api/recommend with a created trip's water_slug+date
     returns 200 with suggestions (the per-card Plan panel's data source)
  9. lunar: GET /api/weather/<slug> carries a `lunar` object (valid phase,
     illumination 0-100, day countdowns) for at least two waters, and the
     pure function app.services.lunar.moon_phase reproduces three published
     almanac dates (2026-11-09 new, 2026-11-24 full, 2026-12-09 new) within
     tolerance via direct import (no server needed for those checks)
  10. catch import (relocated from the Community tab, task t_ecd42a85):
      FishBrain CSV+JSON import (fuzzy columns, tolerant dates, water
      matching, batch undo), unified GET filters, Reddit disabled path
      (env unset), hermetic parser/matching fixtures (no live Reddit calls)
  11. live conditions (task t_04a00997):
      - /api/conditions/<slug>: USGS IV block for NBB (site 11413515) +
        Sacramento (site 11389500) with as_of_iso/age_hours/qualifiers;
        null for Collins/Loon (no gauge — never fabricated); alerts list
        (may be empty) with stable key/signature/severity/message shape
      - weather bundle carries a pressure block (hPa/inHg + trend)
      - recommend stays 200 with the new live soft modifiers
      - hermetic (no network): IV wire-shape parsing, forced-outage
        degradation (stale cache served / no_data — never a 500), pressure
        trend classification, alert derivation + stable dedupe signatures
  12. visual assets (task t_c90d8d5a):
      - fish-tail favicon: /favicon.svg (root route) + /static/favicon.svg
        -> 200 image/svg+xml; PNG fallback /icons/favicon-32.png +
        /static/icons/* -> 200 image/png (magic bytes verified)
      - species sprites: /static/img/fish/{salmon,rainbow-trout,generic}.png
        -> 200 image/png; all 12 sprites + 4 icons present on disk
      - species->sprite mapping via /api/species-icon/<name>: every keyword
        (incl. coho/channel/blue-cat/sunfish aliases) resolves correctly,
        unrecognized names fall back to generic.png (always 200), and the
      - client-side JS table in app/static/app.js mirrors the server table
  13. catch photos (task t_99817b0c): multipart upload (hand-parsed, no
      python-multipart) with magic-byte type detection (jpg/png/webp), ~10 MB
      cap (413), optional catch association, serve-back byte-identity, delete
      (row + file), trip-delete cascade, and the trip-card UI wiring
      (upload button, canvas downscale, thumbnail grid, lightbox)
  14. productive-spot map (task t_99817b0c): /api/spots CRUD (unknown water
      -> 404, coord bounds -> 422, water filter) + Leaflet-via-CDN wiring
      (assets, OSM tiles, offline "needs a connection" degradation,
      click-to-add, spot list, trip-card map jump)
  16. shell hardening (task t_d4814b4e): PWA + regs staleness
      - manifest: GET /manifest.webmanifest -> 200 application/manifest+json
        with name "Chasing Tail(s)", short_name, display standalone,
        theme/background colors, 192+512 PNG icons (served, magic bytes);
        /static/manifest.webmanifest twin; index.html <link rel=manifest>
        + theme-color
      - service worker: GET /sw.js -> 200 application/javascript with
        versioned caches (ct-shell-/ct-runtime-), activate() purge, and
        PATTERN-based caching (all /static/*, all /api/* GETs, Leaflet CDN);
        /static/sw.js twin; app.js registers /sw.js + offline indicator
        (navigator.onLine + "ct:stale" SW message + #net-banner)
      - regs staleness: GET /api/regs/meta -> 200 with the stored as-of
        date (matches knowledge.REGS_AS_OF), not stale for the current
        seed; recommend plans carry regs_meta; hermetic staleness logic
        (exactly 12 months -> not stale, +1 day -> stale with the CDFW/July
        warning, backdated fixture -> stale, refreshed seed -> clears,
        corrupt date -> no raise)
  17. trim + tier-1 + quick wins (task t_ecd42a85):
      - approved cuts: Community tab gone from nav/page (FishBrain import
        relocated to a quiet collapsed card UNDER the Trips tab — import
        machinery + batch undo preserved; community feed UI gone), wx-fit
        COMPOSITE score no longer rendered in the UI (honest activity
        labels kept; score stays in the API for tie-breaking), trip cards
        collapsed to primary actions + "…" overflow menu + human-readable
        dates (not raw ISO), Chat tab hidden (dead phase-2 placeholder;
        the /api/chat stub API remains for a later phase)
      - tier-1 map framing: per-water framing with a MIN-ZOOM FLOOR
        (small lakes frame at lake scale, not regional) + visible permanent
        water-name label; "Focus water" reframes via the same framer
      - quick wins: forecast chips render the unit from the API's tempUnit
        field (FE/BE contract), page <title> is proper (no horse emoji)
  18. engine logic + verified data corrections + GO/NO-GO (task t_2da2286a):
      - every water's winter focus is a machine-readable species key that
        matches >=1 of its species (Loon's dead prose-focus path is gone)
      - Loon Dec: residual rainbow trout ranks FIRST (ranking no longer
        inverted by kokanee)
      - curve shapes: steelhead Jan–Mar prime / Nov–Dec early-run (2) /
        Aug–Oct entry (1); chinook Aug–Oct reopened window (2) / Nov–Dec prime
      - kayak gate anchored to the TRIP DATE's daylight window; a trip beyond
        the forecast horizon says "outside forecast window — check closer to
        launch" (level unknown); past dates use the last-known snapshot
      - NBB low-reservoir rule fires on baseline-relative drawdown (>15 ft
        below the ~1,875 ft late-autumn baseline, or >=15 ft over 30 days) —
        the normal winter pool is SUPPRESSED (no more every-winter-day alarm)
      - regs/data: chinook SPLIT season (Aug 1–Oct 31 AND Nov 1–Dec 31),
        sturgeon season windows (Oct 1–Jun 30 downstream / Oct 1–Dec 31
        upstream, tributaries closed) + report card, steelhead card "all
        year" stands (no unverified date window), Keswick closure relocated
        to an upstream-reach note, NBB access = NE of Marysville (~27 mi),
        Collins creek = Dry Creek (alias French Dry Creek), no "nonresident
        trout endorsement" reference anywhere
      - deterministic GO/CAUTION verdict in the briefing, consistent with
        its own signals (kayak level + severe-wind band + high flow +
        road contingency); UI renders the verdict line + unknown kayak badge
  19. frontend polish (task t_30aaeeba):
      - mobile: bottom tab bar on <=720px (header nav hidden, one .tabs
        handler syncing both), all touch targets >=44px, de-densified
        condition cards, secondary-text contrast raised (outdoor glare)
      - inline errors: ZERO native alert() calls left (11 replaced);
        inlineError helper renders .err[role=alert] beside the failing
        control, auto-clearing; Plan tab's "Planning failed:" pattern kept
      - gear brand: the Sahara 2500J is a PENN reel — every TACTICS rod
        citing the Sahara and the live plan output say "Penn Sahara 2500J"
        (no Shimano)
      - Plan tab output structured into labelled sections in reading
        order: targets -> conditions -> gear -> limits (narrative tips
        under their target; hard data Rod/Lure/Line/Limit separated)
      - SW CT_VERSION bumped to 9 (shell changed: dialogs + map click/framing fixes)
  20. hardening (task t_fc2254e4):
      - concurrency: PRAGMA busy_timeout on every connection; a concurrent
        write held >5 s waits and succeeds (hermetic lock-hold test); a
        lock held past busy_timeout yields a friendly 503 "database busy";
        community import commits in chunks (per 200 rows)
      - security: CORS middleware DROPPED (cross-origin requests get no
        ACAO header); FishBrain photo_url only rendered as a link when
        ^https?:// (scheme guard; javascript: URLs show as inert text);
        community
        import pre-checks Content-Length before buffering; oversized
        uploads drain to the declared length (bounded ceiling) then 413
        cleanly; /api/weather strips underscore-prefixed internals
        (_fetched_ts) from the public bundle
      - robustness: renderCatches try/catch + inline error + retry (mirror
        renderPhotos); edit-trip is a full-field modal (water <select> +
        date/species/notes/status) and spot add/edit is a name+notes modal —
        NO native blocking prompt() anywhere in app.js (wave contract);
        orphaned user degrades to user_name=null (hermetic); startup
        reconciliation deletes photo files with no DB row (hermetic)
      - SW: per-family runtime cache cap (32 entries, oldest-by-timestamp
        eviction via X-Ct-Ts stamp); OSM tiles intentionally uncached —
        offline limitation documented in the UI chip
      - lunar: demoted to a collapsible "extra" in Plan + Weather
        (display-only, folded; still shown)
  21. grounded assistant (Phase 1 MVP, task t_38d49bbc):
      - POST /api/assistant/query present; FAIL-SOFT when the LLM env is
        unset (200 + status "disabled" + offline message pointing at the
        deterministic briefing — never a 500, never a hang); trip_id
        context inherits the trip's water/date; 422/404 validation
      - hermetic: grounded prompt assembly (verdict line + regs as-of date
        in the user prompt; anti-hallucination, verdict-protection,
        heuristic-label, staleness rules in the system prompt);
        unconfigured -> "disabled"; unreachable LLM -> "unavailable";
        requirements.txt still exactly fastapi/uvicorn/httpx (zero new deps)
Exit code 0 = all pass.
"""
import base64
import json
import os
import re
import struct
import sys
import time
import urllib.error
import urllib.request
import uuid
import zlib
from datetime import date, datetime, timedelta, timezone

_REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _REPO_ROOT not in sys.path:
    sys.path.insert(0, _REPO_ROOT)
# Pure stdlib module (app/__init__.py and app/services/__init__.py are
# docstring-only), so this import works without fastapi installed.
from app.services.lunar import moon_phase
from app.services import species_icons
from app.services import gear_rules

BASE = sys.argv[1] if len(sys.argv) > 1 else "http://localhost:8090"
PASS, FAIL = 0, 0

# Hermetic community parser/matching checks (pure functions only — no
# server, no network, no live Reddit calls; repo root already on sys.path).
from app.services.community import (  # noqa: E402
    match_water,
    normalize_reddit_child,
    parse_fishbrain_export,
)


def check(name, cond, detail=""):
    global PASS, FAIL
    if cond:
        PASS += 1
        print(f"  ok  {name}")
    else:
        FAIL += 1
        print(f" FAIL {name} {detail}")


def req(method, path, body=None, timeout=90):
    data = json.dumps(body).encode() if body is not None else None
    r = urllib.request.Request(
        BASE + path, data=data, method=method,
        headers={"Content-Type": "application/json"},
    )
    try:
        with urllib.request.urlopen(r, timeout=timeout) as resp:
            raw = resp.read().decode()
            return resp.status, (json.loads(raw) if raw else None)
    except urllib.error.HTTPError as e:
        raw = e.read().decode(errors="replace")
        try:
            return e.code, json.loads(raw)
        except ValueError:
            return e.code, raw


def req_raw(method, path, text, ctype="text/plain", timeout=90):
    """Like req() but sends a RAW text body (FishBrain CSV/JSON paste)."""
    r = urllib.request.Request(
        BASE + path, data=text.encode("utf-8"), method=method,
        headers={"Content-Type": ctype},
    )
    try:
        with urllib.request.urlopen(r, timeout=timeout) as resp:
            raw = resp.read().decode()
            return resp.status, (json.loads(raw) if raw else None)
    except urllib.error.HTTPError as e:
        raw = e.read().decode(errors="replace")
        try:
            return e.code, json.loads(raw)
        except ValueError:
            return e.code, raw


def as_dict(x):
    """Coerce a response body to dict (non-JSON error bodies arrive as str)."""
    return x if isinstance(x, dict) else {}


def req_bin(path, timeout=90):
    """GET returning (status, raw_bytes, content_type) — for binary assets."""
    r = urllib.request.Request(BASE + path, method="GET")
    try:
        with urllib.request.urlopen(r, timeout=timeout) as resp:
            return resp.status, resp.read(), (resp.headers.get("Content-Type") or "")
    except urllib.error.HTTPError as e:
        return e.code, e.read(), (e.headers.get("Content-Type") or "")


def req_multipart(path, files, fields=None, timeout=120):
    """POST a multipart/form-data body using stdlib only.

    (The stack bans new Python deps, so there is no multipart library — the
    app parses these bodies by hand; this builder mirrors what browsers send.)
    files:  [(field, filename, content_bytes, content_type), ...]
    fields: {field: text_value}
    Returns (status, raw_bytes, headers_dict).
    """
    boundary = "smoke-" + uuid.uuid4().hex
    parts = []
    for name, value in (fields or {}).items():
        parts.append(
            f'--{boundary}\r\nContent-Disposition: form-data; name="{name}"\r\n\r\n'
            f"{value}\r\n".encode()
        )
    for field, fname, content, ctype in files:
        parts.append(
            (f'--{boundary}\r\nContent-Disposition: form-data; name="{field}"; '
             f'filename="{fname}"\r\nContent-Type: {ctype}\r\n\r\n').encode()
            + content + b"\r\n"
        )
    parts.append(f"--{boundary}--\r\n".encode())
    body = b"".join(parts)
    r = urllib.request.Request(
        BASE + path, data=body, method="POST",
        headers={"Content-Type": f"multipart/form-data; boundary={boundary}"},
    )
    try:
        with urllib.request.urlopen(r, timeout=timeout) as resp:
            return resp.status, resp.read(), dict(resp.headers)
    except urllib.error.HTTPError as e:
        return e.code, e.read(), dict(e.headers)
    except urllib.error.URLError as e:
        # Connection died mid-transfer (server reset, etc.): report as a
        # failed request (status 0) instead of crashing the whole suite.
        return 0, str(e).encode(), {}


def make_png(width=16, height=16):
    """Build a real, decodable PNG entirely in the stdlib (test fixture)."""
    def chunk(tag, payload):
        return (struct.pack(">I", len(payload)) + tag + payload
                + struct.pack(">I", zlib.crc32(tag + payload) & 0xFFFFFFFF))
    ihdr = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    rows = b"".join(
        b"\x00" + b"".join(
            bytes(((x * 13 + y * 7) % 256, (x * 5 + y * 11) % 256, 90))
            for x in range(width)
        )
        for y in range(height)
    )
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr)
            + chunk(b"IDAT", zlib.compress(rows)) + chunk(b"IEND", b""))


# Real 24x24 JPEG (gradient), generated once with Pillow and frozen here so
# the suite itself stays stdlib-only. Exercises the jpg magic path.
_JPEG_FIXTURE_B64 = (
    "/9j/4AAQSkZJRgABAQAAAQABAAD/2wBDAAUDBAQEAwUEBAQFBQUGBwwIBwcHBw8LCwkMEQ8SEhEP"
    "ERETFhwXExQaFRERGCEYGh0dHx8fExciJCIeJBweHx7/2wBDAQUFBQcGBw4ICA4eFBEUHh4eHh4e"
    "Hh4eHh4eHh4eHh4eHh4eHh4eHh4eHh4eHh4eHh4eHh4eHh4eHh4eHh4eHh7/wAARCAAYABgDASIA"
    "AhEBAxEB/8QAHwAAAQUBAQEBAQEAAAAAAAAAAAECAwQFBgcICQoL/8QAtRAAAgEDAwIEAwUFBAQA"
    "AAF9AQIDAAQRBRIhMUEGE1FhByJxFDKBkaEII0KxwRVS0fAkM2JyggkKFhcYGRolJicoKSo0NTY3"
    "ODk6Q0RFRkdISUpTVFVWV1hZWmNkZWZnaGlqc3R1dnd4eXqDhIWGh4iJipKTlJWWl5iZmqKjpKWm"
    "p6ipqrKztLW2t7i5usLDxMXGx8jJytLT1NXW19jZ2uHi4+Tl5ufo6erx8vP09fb3+Pn6/8QAHwEA"
    "AwEBAQEBAQEBAQAAAAAAAAECAwQFBgcICQoL/8QAtREAAgECBAQDBAcFBAQAAQJ3AAECAxEEBSEx"
    "BhJBUQdhcRMiMoEIFEKRobHBCSMzUvAVYnLRChYkNOEl8RcYGRomJygpKjU2Nzg5OkNERUZHSElK"
    "U1RVVldYWVpjZGVmZ2hpanN0dXZ3eHl6goOEhYaHiImKkpOUlZaXmJmaoqOkpaanqKmqsrO0tba3"
    "uLm6wsPExcbHyMnK0tPU1dbX2Nna4uPk5ebn6Onq8vP09fb3+Pn6/9oADAMBAAIRAxEAPwD5703R"
    "OnyV02m6J0+Sul03ROnyV0+m6J0+SvqsZnHmYcNZ9tqc1puidPkor0vTdE6fJRXzVXOPe3P27Ls+/"
    "crUbpuidPkrp9N0Tp8lFFfO4zFVO5/G3DWMq6anTabonT5KKKK+aq4qpzbn7dl2Mq+xWp//2Q=="
)
JPEG_FIXTURE = base64.b64decode(_JPEG_FIXTURE_B64)


def test_conditions(base):
    """11. Live conditions: /api/conditions contract + pressure + recommend."""
    site_expect = {
        "new-bullards-bar": "11413515",
        "sacramento-river-westport": "11389500",
    }
    for slug in ("collins-lake", "new-bullards-bar", "loon-lake", "sacramento-river-westport"):
        st, body = req("GET", f"/api/conditions/{slug}")
        check(f"conditions {slug}: HTTP 200 (never 500)", st == 200, f"(got {st} {body!r:.120})")
        if st != 200:
            continue
        body = as_dict(body)
        usgs = body.get("usgs")
        alerts = body.get("alerts")
        check(f"conditions {slug}: alerts is a list (may be empty)", isinstance(alerts, list),
              f"(got {type(alerts).__name__})")
        for a in alerts or []:
            check(f"conditions {slug}: alert shape ({a.get('key')})",
                  isinstance(a, dict)
                  and all(k in a for k in ("key", "signature", "severity", "message")),
                  f"(got {a!r})")
        if slug in site_expect:
            check(f"conditions {slug}: usgs block present", isinstance(usgs, dict),
                  f"(got {usgs!r:.120})")
            if isinstance(usgs, dict):
                check(f"conditions {slug}: site id {site_expect[slug]}",
                      usgs.get("site") == site_expect[slug], f"(got {usgs.get('site')!r})")
                if usgs.get("status") not in ("no_recent_reading", "no_data"):
                    check(f"conditions {slug}: at least one real reading",
                          any(usgs.get(f) is not None for f in ("stage_ft", "flow_cfs", "temp_c")),
                          f"(got {usgs!r:.160})")
                    check(f"conditions {slug}: as_of_iso + age_hours present",
                          isinstance(usgs.get("as_of_iso"), str) and usgs["as_of_iso"]
                          and isinstance(usgs.get("age_hours"), (int, float)),
                          f"(as_of={usgs.get('as_of_iso')!r} age={usgs.get('age_hours')!r})")
                if usgs.get("qualifiers") is not None:
                    check(f"conditions {slug}: qualifiers surfaced (displayed, not fatal)",
                          isinstance(usgs["qualifiers"], str) and usgs["qualifiers"],
                          f"(got {usgs['qualifiers']!r})")
        else:
            check(f"conditions {slug}: usgs is null (no gauge — never fabricated)",
                  usgs is None, f"(got {usgs!r:.120})")

    # Pressure block in the weather bundle (hourly + trend + inHg conversion).
    st, wb = req("GET", "/api/weather/sacramento-river-westport")
    if st == 200:
        om = as_dict(as_dict(wb).get("open_meteo"))
        p = om.get("pressure")
        check("weather bundle: pressure block present", isinstance(p, dict), f"(got {p!r:.120})")
        if isinstance(p, dict):
            check("pressure: trend in rising/falling/steady/unknown",
                  p.get("trend") in ("rising", "falling", "steady", "unknown"),
                  f"(got {p.get('trend')!r})")
            check("pressure: hPa/inHg numeric + conversion consistent",
                  isinstance(p.get("hpa"), (int, float)) and isinstance(p.get("inhg"), (int, float))
                  and abs(p["inhg"] - p["hpa"] * 0.02953) < 0.01, f"(got {p!r})")
    else:
        check("weather bundle reachable for pressure check", False, f"(got {st})")

    # Recommend stays healthy with the new live soft modifiers.
    st, plan = req("GET", "/api/recommend?water_slug=sacramento-river-westport&live_weather=true")
    check("recommend live (soft USGS/pressure modifiers): HTTP 200", st == 200,
          f"(got {st} {plan!r:.120})")
    if st == 200:
        check("recommend live: weather_notes is a list",
              isinstance(as_dict(plan).get("weather_notes"), list))


def test_assets():
    """12. Visual assets: fish-tail favicon + species pixel-art sprites."""
    from urllib.parse import quote

    static_root = os.path.join(_REPO_ROOT, "app", "static")

    # --- favicon: fish-tail SVG at /favicon.svg (root route) and /static ---
    st, body, ct = req_bin("/favicon.svg")
    check("favicon: GET /favicon.svg -> 200 image/svg+xml",
          st == 200 and "svg" in ct.lower() and b"<svg" in body[:2048],
          f"(got {st} ct={ct!r} body={body[:60]!r})")
    st2, body2, _ = req_bin("/static/favicon.svg")
    check("favicon: /static/favicon.svg -> 200 (same file via static mount)",
          st2 == 200 and body2 == body, f"(got {st2} len={len(body2)}/{len(body)})")
    st3, body3, ct3 = req_bin("/favicon.ico")
    check("favicon: GET /favicon.ico -> 200 (302-redirects to the SVG tail)",
          st3 == 200 and "svg" in ct3.lower() and body3 == body,
          f"(got {st3} ct={ct3!r})")

    # --- raster icons: PNG fallback link target + PWA icons ---
    for path in ("/icons/favicon-32.png", "/static/icons/icon-192.png"):
        st, body, ct = req_bin(path)
        check(f"icons: GET {path} -> 200 image/png (magic bytes)",
              st == 200 and "png" in ct.lower() and body.startswith(b"\x89PNG\r\n\x1a\n"),
              f"(got {st} ct={ct!r} head={body[:8]!r})")

    # --- species sprites: a couple served + fallback ---
    for fname in ("salmon.png", "rainbow-trout.png", "generic.png"):
        st, body, ct = req_bin(f"/static/img/fish/{fname}")
        check(f"sprites: GET /static/img/fish/{fname} -> 200 image/png (magic bytes)",
              st == 200 and "png" in ct.lower() and body.startswith(b"\x89PNG\r\n\x1a\n"),
              f"(got {st} ct={ct!r} head={body[:8]!r})")

    # --- full asset set present on disk (guards a half-deployed asset pack) ---
    sprites = sorted(p for p in os.listdir(os.path.join(static_root, "img", "fish"))
                     if p.endswith(".png"))
    expect_sprites = sorted({sprite for _, sprite in species_icons.SPRITE_KEYWORDS})
    expect_sprites.append(species_icons.SPRITE_FALLBACK)
    check("assets on disk: all 12 sprites present in app/static/img/fish/",
          sprites == sorted(set(expect_sprites)), f"(have {sprites})")
    icons = sorted(os.listdir(os.path.join(static_root, "icons")))
    check("assets on disk: 4 raster icons present in app/static/icons/",
          icons == ["favicon-32.png", "favicon-48.png", "icon-192.png", "icon-512.png"],
          f"(have {icons})")

    # --- species->sprite mapping via /api/species-icon/<name> ---
    mapping_cases = [
        ("rainbow trout", "rainbow-trout.png"),
        ("Steelhead", "steelhead.png"),
        ("Coho", "steelhead.png"),
        ("Chinook Salmon", "salmon.png"),
        ("King Salmon", "salmon.png"),
        ("brown trout", "brown-trout.png"),
        ("largemouth bass", "largemouth-bass.png"),
        ("smallmouth bass", "smallmouth-bass.png"),
        ("Crappie", "crappie.png"),
        ("Channel Catfish", "catfish.png"),
        ("Blue Cat", "catfish.png"),
        ("bluegill", "bluegill.png"),
        ("Sunfish", "bluegill.png"),
        ("White Sturgeon", "sturgeon.png"),
        ("Common Carp", "carp.png"),
        # Unrecognized -> generic fallback (never a broken image, never 4xx).
        ("spotted bass", "generic.png"),
        ("kokanee", "generic.png"),
    ]
    for name, want in mapping_cases:
        st, body = req("GET", f"/api/species-icon/{quote(name)}")
        body = as_dict(body)
        check(f"species-icon: {name!r} -> {want}",
              st == 200 and body.get("sprite") == want
              and body.get("src") == f"/static/{species_icons.SPRITE_DIR}/{want}",
              f"(got {st} {body!r:.120})")

    # Hermetic edges: normalization + empty/None fall back to generic.
    check("species-icon (hermetic): normalization + empty/None -> generic.png",
          species_icons.resolve_sprite("  COHO  ") == "steelhead.png"
          and species_icons.resolve_sprite("") == species_icons.SPRITE_FALLBACK
          and species_icons.resolve_sprite(None) == species_icons.SPRITE_FALLBACK)

    # --- client-side JS table mirrors the server table (drift guard) ---
    js_src = open(os.path.join(static_root, "app.js"), encoding="utf-8").read()
    missing = [f"[{kw!r}, {sprite!r}]" for kw, sprite in species_icons.SPRITE_KEYWORDS
               if f'["{kw}", "{sprite}"]' not in js_src]
    check("JS mirror: app.js SPRITE_KEYWORDS matches the server table (17 pairs)",
          not missing, f"(missing: {missing})")

    # --- review-loop regression guards (2026-11-27, task t_96f2ffb1) ---
    # (1) The tab handler calls loadPlan() on Plan-tab activation; a missing
    #     definition threw an uncaught ReferenceError on every click.
    check("JS wiring: app.js defines loadPlan() (Plan-tab loader hook)",
          "function loadPlan()" in js_src)
    # (2) Chromium does NOT bubble <details> 'toggle' (verified HeadlessChrome
    #     145): the delegated #trip-list listener never fired, leaving the
    #     per-card Plan/Briefing panels permanently empty. Binding must be
    #     per-node at render time.
    check("JS wiring: trip-card <details> toggle bound per-node (Chromium no-bubble)",
          'd.addEventListener("toggle", onTripDetailsToggle)' in js_src
          and "function onTripDetailsToggle(" in js_src)
    # (3) Post-write SW invalidation: young-cache SWR served pre-write data
    #     after mutations (spots/gear/community). App must ask the SW to drop
    #     the dirty family, and the SW must honor it.
    sw_src = open(os.path.join(static_root, "sw.js"), encoding="utf-8").read()
    check("JS wiring: SW post-write invalidation (ct:invalidate-family both sides)",
          '"ct:invalidate-family"' in js_src
          and "function invalidateApiFamily(" in js_src
          and "ct:invalidate-family" in sw_src
          and "caches.open(RUNTIME_CACHE)" in sw_src)

    # --- index.html wires the fish-tail favicon (SVG + PNG fallback) ---
    html_src = open(os.path.join(static_root, "index.html"), encoding="utf-8").read()
    check("index.html: <link rel=icon> -> /favicon.svg (svg+xml) + /icons/favicon-32.png",
          'href="/favicon.svg" type="image/svg+xml"' in html_src
          and 'href="/icons/favicon-32.png" sizes="32x32" type="image/png"' in html_src)


def run_gear_rules_hermetic():
    """Conditional gear rules: forced fixtures -> expected items + reasons.

    Direct function calls (no server, no network): a rainy + cold + windy
    fixture must produce the right items WITH reasons; calm conditions
    must produce none (no false positives); per-water rules (no-kayak
    wind no-go, NBB low pool, Sac high flow) fire only for their water.
    """
    storm = {
        "weather": {"temp_min_f": 38.0, "wind_peak_mph": 14.0,
                    "precip_prob_max_pct": 80},
        "water_level": None, "flow": None,
    }
    calm = {
        "weather": {"temp_min_f": 62.0, "wind_peak_mph": 6.0,
                    "precip_prob_max_pct": 10},
        "water_level": None, "flow": None,
    }
    items = gear_rules.derive_conditional_gear("collins-lake", storm)
    names = {i["item"] for i in items}
    check("gear-rules: storm (collins) fires rain+cold+kayak-safety",
          names == {"rain jacket / dry bags", "warm layers",
                    "kayak safety (PFD, bilge pump)"}, f"(got {sorted(names)})")
    check("gear-rules: every suggestion carries a non-empty reason",
          all(isinstance(i.get("reason"), str) and i["reason"].strip() for i in items),
          f"(got {items!r:.200})")
    check("gear-rules: reasons cite the triggering numbers",
          any("80%" in i["reason"] for i in items)
          and any("38" in i["reason"] for i in items)
          and any("14" in i["reason"] for i in items), f"(got {[i['reason'] for i in items]})")

    loon_items = gear_rules.derive_conditional_gear("loon-lake", storm)
    loon_names = {i["item"] for i in loon_items}
    check("gear-rules: no-kayak water swaps kayak-safety for no-go",
          "strong wind — consider no-go" in loon_names
          and "kayak safety (PFD, bilge pump)" not in loon_names,
          f"(got {sorted(loon_names)})")

    # NBB low-reservoir rule (task t_2da2286a): fires on drawdown RELATIVE
    # TO THE LATE-AUTUMN BASELINE (~1,875 ft; USACE 1,874.95 ft, 2026-11-23),
    # NOT on absolute level below full pool — the old rule alarmed every
    # winter day because the normal winter pool sits at ~1,875 ft.
    nbb_low = {**storm["weather"], "temp_min_f": 55.0, "wind_peak_mph": 5.0,
               "precip_prob_max_pct": 10}
    nbb_winter = {"weather": nbb_low,
                  "water_level": {"value": 1874.9, "unit": "ft", "label": "Pool stage"},
                  "flow": None}
    check("gear-rules: NBB normal winter pool (~1,875 ft) -> SUPPRESSED (no false alarm)",
          gear_rules.derive_conditional_gear("new-bullards-bar", nbb_winter) == [],
          "(expected empty — normal winter band)")
    nbb_deep = {"weather": nbb_low,
                "water_level": {"value": 1850.0, "unit": "ft", "label": "Pool stage"},
                "flow": None}
    nbb_items = gear_rules.derive_conditional_gear("new-bullards-bar", nbb_deep)
    nbb_names = {i["item"] for i in nbb_items}
    check("gear-rules: NBB >15 ft below late-autumn baseline -> waders/access caution",
          "waders / access caution" in nbb_names and len(nbb_items) == 1,
          f"(got {sorted(nbb_names)})")
    check("gear-rules: NBB reason cites the ~1,875 ft late-autumn baseline",
          any("1,875" in i["reason"] for i in nbb_items),
          f"(got {[i['reason'] for i in nbb_items]})")
    nbb_edge = {"weather": nbb_low,
                "water_level": {"value": 1860.0, "unit": "ft", "label": "Pool stage"},
                "flow": None}
    check("gear-rules: NBB exactly 15 ft below baseline -> no item (strict >)",
          gear_rules.derive_conditional_gear("new-bullards-bar", nbb_edge) == [],
          "(expected empty at the boundary)")
    nbb_delta = {"weather": nbb_low,
                 "water_level": {"value": 1870.0, "unit": "ft", "label": "Pool stage",
                                 "delta_30d_ft": -20.0},
                 "flow": None}
    nbb_d_items = gear_rules.derive_conditional_gear("new-bullards-bar", nbb_delta)
    check("gear-rules: NBB rapid 30-day drawdown (-20 ft) fires even inside the winter band",
          [i["item"] for i in nbb_d_items] == ["waders / access caution"]
          and any("30 days" in i["reason"] for i in nbb_d_items),
          f"(got {[(i['item'], i['reason']) for i in nbb_d_items]})")
    nbb_high = {"weather": nbb_low,
                "water_level": {"value": 1905.0, "unit": "ft", "label": "Pool stage"},
                "flow": None}
    check("gear-rules: NBB at/above normal pool -> no low-level item",
          gear_rules.derive_conditional_gear("new-bullards-bar", nbb_high) == [],
          "(expected empty)")

    sac_high = {"weather": calm["weather"], "water_level": None,
                "flow": {"value": 9000.0, "unit": "cfs", "label": "Discharge"}}
    sac_items = gear_rules.derive_conditional_gear("sacramento-river-westport", sac_high)
    check("gear-rules: Sac high flow -> strong-current safety item",
          [i["item"] for i in sac_items] == ["safety: strong current"],
          f"(got {[i['item'] for i in sac_items]})")
    sac_mod = {"weather": calm["weather"], "water_level": None,
               "flow": {"value": 5800.0, "unit": "cfs", "label": "Discharge"}}
    check("gear-rules: Sac moderate flow (5,800 cfs) -> no item",
          gear_rules.derive_conditional_gear("sacramento-river-westport", sac_mod) == [],
          "(expected empty)")

    check("gear-rules: calm conditions -> no false positives",
          gear_rules.derive_conditional_gear("collins-lake", calm) == [],
          "(expected empty)")
    check("gear-rules: missing conditions -> no crash, no items",
          gear_rules.derive_conditional_gear("collins-lake", None) == []
          and gear_rules.derive_conditional_gear("collins-lake", {}) == [],
          "(expected empty)")

    # Boundaries: thresholds are inclusive (<= / >=).
    b_cold = {"weather": {"temp_min_f": 45.0, "wind_peak_mph": 0.0,
                          "precip_prob_max_pct": 0}, "water_level": None, "flow": None}
    check("gear-rules: exactly 45°F low fires warm layers (inclusive)",
          [i["item"] for i in gear_rules.derive_conditional_gear("collins-lake", b_cold)]
          == ["warm layers"], "(expected warm layers only)")
    b_wind = {"weather": {"temp_min_f": 60.0, "wind_peak_mph": 10.0,
                          "precip_prob_max_pct": 0}, "water_level": None, "flow": None}
    check("gear-rules: exactly 10 mph wind fires kayak safety (inclusive)",
          [i["item"] for i in gear_rules.derive_conditional_gear("collins-lake", b_wind)]
          == ["kayak safety (PFD, bilge pump)"], "(expected kayak safety only)")
    b_rain = {"weather": {"temp_min_f": 60.0, "wind_peak_mph": 0.0,
                          "precip_prob_max_pct": 50}, "water_level": None, "flow": None}
    check("gear-rules: exactly 50% rain prob fires rain item (inclusive)",
          [i["item"] for i in gear_rules.derive_conditional_gear("collins-lake", b_rain)]
          == ["rain jacket / dry bags"], "(expected rain item only)")


def run_engine_logic_hermetic():
    """Engine logic + verified data corrections (task t_2da2286a).

    Direct imports (no server, no network): winter-focus integrity + Loon
    ranking, curve shapes, kayak-gate trip-date anchoring, the deterministic
    GO/CAUTION verdict, and the verified data corrections (regression
    guards against re-introduction).
    """
    from datetime import date, timedelta

    from app.knowledge import (REGS, SPECIES_BY_WATER_MONTH,
                               WINTER_TARGETING, WATER_SEEDS)
    from app.services import briefing as brief
    from app.services import recommend as rec

    # --- (1) every water's winter focus is a machine-readable species key
    # that matches >=1 of the water's species. Loon's former prose focus
    # ("CONDITIONAL — residual trout / kokanee") matched NOTHING — dead path.
    for slug, winter in WINTER_TARGETING.items():
        species = set(SPECIES_BY_WATER_MONTH.get(slug, {}))
        check(f"winter focus: {slug} focus '{winter.get('focus')}' matches a species",
              winter.get("focus") in species,
              f"(species={sorted(species)})")

    # Loon's ranking is no longer inverted: residual rainbow trout leads
    # kokanee in winter (the dead boost let kokanee's curve win).
    loon_plan = rec.recommend("loon-lake", "2026-12-15", None, None, None, gear={})
    sugg = loon_plan.get("suggestions", [])
    top = sugg[0] if sugg else {}
    check("Loon Dec: residual rainbow trout ranks FIRST (winter focus revived)",
          top.get("species") == "rainbow trout" and top.get("winter_focus") is True,
          f"(top={top.get('species')} winter_focus={top.get('winter_focus')})")
    check("Loon Dec: kokanee present but unboosted",
          any(s.get("species") == "kokanee" and not s.get("winter_focus") for s in sugg),
          f"(got {[(s['species'], s.get('winter_focus')) for s in sugg]})")

    # --- (2) curve shapes (verified 2026-11-28, corrections sheet) ---------
    sac = SPECIES_BY_WATER_MONTH["sacramento-river-westport"]
    check("curves: every water carries 12 monthly values per species",
          all(len(c) == 12 for w in SPECIES_BY_WATER_MONTH.values() for c in w.values()),
          "(some curve is not 12-element)")
    check("curves: steelhead Jan–Mar prime, Nov/Dec early-run (2), Aug–Oct entry (1)",
          sac["steelhead"] == [3, 3, 3, 2, 0, 0, 0, 1, 1, 1, 2, 2],
          f"(got {sac['steelhead']})")
    check("curves: chinook Aug–Oct reopened window (2), Nov–Dec prime (3)",
          sac["chinook salmon"] == [0, 0, 0, 0, 0, 0, 0, 2, 2, 2, 3, 3],
          f"(got {sac['chinook salmon']})")

    # --- (3) kayak gate anchors the wind window to the TRIP DATE -----------
    today = date.today()
    d2 = today + timedelta(days=2)
    d_past = today - timedelta(days=3)
    d_far = today + timedelta(days=5)
    times, winds, gusts = [], [], []
    for d in (today, today + timedelta(days=1), d2):
        for hh in range(24):
            times.append(f"{d.isoformat()}T{hh:02d}:00")
            winds.append(22.0 if d == d2 else 3.0)
            gusts.append(30.0 if d == d2 else 5.0)
    fx = {"hourly": {"time": times, "wind_speed_10m": winds, "wind_gusts_10m": gusts}}

    g_now = rec.kayak_gate("collins-lake", fx)
    check("kayak gate: no date -> legacy first-24h window (calm today -> ok)",
          g_now["level"] == "ok", f"(got {g_now})")
    g_trip = rec.kayak_gate("collins-lake", fx, date_str=d2.isoformat())
    check("kayak gate: trip date +2d (22 mph that day) -> caution (NOT today's calm)",
          g_trip["level"] == "caution", f"(got {g_trip})")
    g_today = rec.kayak_gate("collins-lake", fx, date_str=today.isoformat())
    check("kayak gate: trip date = today (calm) -> ok",
          g_today["level"] == "ok", f"(got {g_today})")
    g_far = rec.kayak_gate("collins-lake", fx, date_str=d_far.isoformat())
    check("kayak gate: trip beyond forecast horizon -> unknown + explicit note",
          g_far["level"] == "unknown" and g_far["allowed"] is True
          and "outside forecast window" in g_far["reason"].lower()
          and "check closer to launch" in g_far["reason"].lower(),
          f"(got {g_far})")
    g_past = rec.kayak_gate("collins-lake", fx, date_str=d_past.isoformat())
    check("kayak gate: past trip date -> last-known snapshot (legacy window, no crash)",
          g_past["level"] in ("ok", "caution", "no") and g_past["level"] != "unknown",
          f"(got {g_past})")
    # Daylight slicing: 22 mph at 20:00 (post-sunset) on the trip day must
    # NOT trip the gate when the daylight window is 07:00–17:00.
    fx_dl = {
        "hourly": {
            "time": [f"{d2.isoformat()}T{hh:02d}:00" for hh in range(24)],
            "wind_speed_10m": [22.0 if hh == 20 else 3.0 for hh in range(24)],
            "wind_gusts_10m": [30.0 if hh == 20 else 5.0 for hh in range(24)],
        },
        "daily": {
            "time": [d2.isoformat()],
            "sunrise": [f"{d2.isoformat()}T07:00"],
            "sunset": [f"{d2.isoformat()}T17:00"],
        },
    }
    g_dl = rec.kayak_gate("collins-lake", fx_dl, date_str=d2.isoformat())
    check("kayak gate: night-only gust outside daylight hours -> ok",
          g_dl["level"] == "ok", f"(got {g_dl})")

    # --- (4) deterministic GO/CAUTION verdict -------------------------------
    def mk_plan(level="ok", top="chinook salmon", slug="sacramento-river-westport"):
        return {"water_slug": slug,
                "kayak": {"level": level, "flag": "x", "reason": "x"},
                "suggestions": [{"species": top}]}
    calm = {"weather": {"wind_peak_mph": 6.0}, "flow": {"value": 5800.0}}
    v = brief.synthesize_verdict(mk_plan("ok"), calm)
    check("verdict: calm + kayak ok -> GO with kayak OK",
          v["level"] == "GO" and v["line"] == "GO — fish chinook salmon, kayak OK",
          f"(got {v})")
    v = brief.synthesize_verdict(mk_plan("no"), calm)
    check("verdict: no-kayak water -> CAUTION shore-only",
          v["level"] == "CAUTION" and "shore-only" in v["line"], f"(got {v})")
    v_loon = brief.synthesize_verdict(
        mk_plan("no", "rainbow trout", "loon-lake"), calm)
    check("verdict: Loon (road-contingent) -> CAUTION + road check",
          v_loon["level"] == "CAUTION" and "road" in v_loon["line"].lower(),
          f"(got {v_loon})")
    v_w = brief.synthesize_verdict(mk_plan("ok"),
                                   {"weather": {"wind_peak_mph": 22.0}, "flow": None})
    check("verdict: severe wind band (22 mph) -> CAUTION shore-only",
          v_w["level"] == "CAUTION" and "severe wind" in v_w["line"], f"(got {v_w})")
    v_f = brief.synthesize_verdict(mk_plan("ok"),
                                   {"weather": {"wind_peak_mph": 6.0},
                                    "flow": {"value": 9200.0}})
    check("verdict: high flow (9,200 cfs) -> CAUTION shore-only",
          v_f["level"] == "CAUTION" and "high flow" in v_f["line"], f"(got {v_f})")
    v_u = brief.synthesize_verdict(mk_plan("unknown"), calm)
    check("verdict: kayak unknown (outside forecast) -> GO with kayak TBD",
          v_u["level"] == "GO" and "kayak TBD" in v_u["line"], f"(got {v_u})")

    # --- (5) verified data corrections (regression guards) ------------------
    sac_regs = REGS["sacramento-river-westport"]
    ch = next(r for r in sac_regs["species"] if r["species"] == "chinook salmon")
    check("regs: chinook SPLIT season Aug 1–Oct 31 AND Nov 1–Dec 31 (2026 reopening)",
          "aug 1" in ch["season"].lower() and "oct 31" in ch["season"].lower()
          and "nov 1" in ch["season"].lower() and "dec 31" in ch["season"].lower()
          and ch["daily_bag"] == 2 and ch["possession"] == 4,
          f"(got {ch['season']!r})")
    stu = next(r for r in sac_regs["species"] if r["species"] == "sturgeon")
    check("regs: sturgeon season windows (Oct 1–Jun 30 downstream / Oct 1–Dec 31 upstream, tributaries closed)",
          "oct 1 – jun 30" in stu["season"].lower()
          and "oct 1 – dec 31" in stu["season"].lower()
          and "tributaries closed" in stu["season"].lower()
          and "report card" in stu["conditions"].lower()
          and stu["daily_bag"] == 0,
          f"(got {stu['season']!r})")
    hs = next(r for r in sac_regs["species"] if r["species"] == "hatchery steelhead")
    check("regs: steelhead card — 'all year' season stands (CCR §5.88 has no date window)",
          hs["season"] == "all year" and "fg 682" in hs["conditions"].lower(),
          f"(got {hs!r:.160})")
    kes_rows = [r for r in sac_regs["species"] if "keswick" in r["species"].lower()]
    check("regs: Keswick closure no longer a row of the Red Bluff→Colusa reach",
          kes_rows == [], f"(got {kes_rows!r})")
    check("regs: Keswick represented as UPSTREAM-reach note in special_regs",
          "keswick" in sac_regs["special_regs"].lower()
          and "upstream" in sac_regs["special_regs"].lower()
          and "closed" in sac_regs["special_regs"].lower()
          and "year-round" in sac_regs["special_regs"].lower(),
          f"(got {sac_regs['special_regs']!r:.200})")
    seeds_by_slug = {w["slug"]: w for w in WATER_SEEDS}
    nbb_loc = seeds_by_slug["new-bullards-bar"]["location"]
    check("data: NBB access = NE of Marysville (~27 mi), not '~12 mi S'",
          "ne of marysville" in nbb_loc.lower() and "12 mi" not in nbb_loc.lower(),
          f"(got {nbb_loc!r})")
    col_notes = seeds_by_slug["collins-lake"]["notes"]
    check("data: Collins creek = Dry Creek (alias French Dry Creek retained)",
          "dry creek" in col_notes.lower() and "french dry creek" in col_notes.lower(),
          f"(got {col_notes!r:.160})")
    check("data: no 'nonresident trout endorsement' reference anywhere in REGS",
          "endorsement" not in json.dumps(REGS).lower(),
          "(found endorsement in REGS)")


def run_conditions_hermetic():
    """Hermetic live-conditions checks (no network): IV parsing, forced-outage
    degradation, pressure trend classification, alert derivation + dedupe."""
    import asyncio
    import tempfile
    from datetime import datetime, timedelta, timezone
    from pathlib import Path

    import httpx

    import app.config as cfg
    from app.services import alerts as cond_alerts
    from app.services import usgs as usgs_svc
    from app.services import weather as wx

    # --- USGS IV payload parsing (real wire shape, verified 2026-11-26) ---
    def iv_fixture(points, code="00065", site="11389500"):
        return {"value": {"timeSeries": [{
            "sourceInfo": {"siteCode": [{"value": site}]},
            "variable": {"variableCode": [{"value": code}]},
            "values": [{
                "value": [{"value": v, "qualifiers": ["P"], "dateTime": t} for t, v in points],
                "qualifier": [{"qualifierCode": "P",
                               "qualifierDescription": "Provisional data subject to revision."}],
                "sample": [], "censorCode": [],
            }],
        }]}}

    now = datetime.now(timezone.utc)
    # Chronological: oldest (1000.0) -> newest (1030.0).
    pts = [((now - timedelta(minutes=15 * (3 - i))).strftime("%Y-%m-%dT%H:%M:%S.000-08:00"),
            str(1000.0 + i * 10.0)) for i in range(4)]
    parsed = usgs_svc.parse_iv_payload(iv_fixture(pts))
    check("usgs: IV fixture parses (4 chronological points)",
          "00065" in parsed and len(parsed["00065"]["points"]) == 4, f"(got {parsed!r:.160})")
    check("usgs: latest value wins + qualifiers kept",
          parsed["00065"]["points"][-1][1] == 1030.0 and parsed["00065"]["points"][-1][2] == ["P"],
          f"(got {parsed['00065']['points'][-1]!r})")
    check("usgs: junk payload tolerated (no raise)",
          usgs_svc.parse_iv_payload({"value": {"timeSeries": [None, {"variable": {}}]}}) == {})
    check("usgs: collins/loon have no site spec (null contract)",
          usgs_svc.SITE_SPECS.get("collins-lake") is None
          and usgs_svc.SITE_SPECS.get("loon-lake") is None)
    blk_empty = usgs_svc._assemble("11413515",
                                   {"site": "11413515", "name": "T", "label": "t", "params": ["00010"]},
                                   {}, "live", False, now)
    check("usgs: empty 7-day window -> no_recent_reading (never fabricates)",
          blk_empty["status"] == "no_recent_reading" and blk_empty["stage_ft"] is None
          and blk_empty["as_of_iso"] is None, f"(got {blk_empty!r:.160})")

    # --- Forced outage: stale cache served; no cache -> no_data (no raise) ---
    spec = {"site": "11413515", "name": "TEST SITE", "label": "test", "params": ["00010"]}
    spec2 = {"site": "99999999", "name": "EMPTY SITE", "label": "test2", "params": ["00010"]}

    class Boom(httpx.AsyncBaseTransport):
        async def handle_request(self, request):
            raise httpx.ConnectError("forced outage", request=request)

    with tempfile.TemporaryDirectory() as td:
        old_cache = cfg.CACHE_DIR
        cfg.CACHE_DIR = Path(td)
        try:
            key = "usgs_iv_11413515"
            wx._write_cache(key, iv_fixture([("2026-11-20T12:00:00.000-08:00", "1874.5")],
                                            code="00010"))
            cf = cfg.CACHE_DIR / f"{key}.json"
            data = json.loads(cf.read_text())
            data["_fetched_ts"] = time.time() - 7 * 3600  # epoch float (> STALE_AFTER_S)
            cf.write_text(json.dumps(data))

            async def fetch_boom(sp):
                async with httpx.AsyncClient(transport=Boom()) as client:
                    return await usgs_svc.fetch_site(sp, client=client)

            block = asyncio.run(fetch_boom(spec))
            check("usgs down: stale cache served (status=stale, stale=True)",
                  block["status"] == "stale" and block["stale"] is True, f"(got {block!r:.160})")
            check("usgs down: cached value intact (stage_ft=1874.5)",
                  block["stage_ft"] == 1874.5, f"(got {block!r:.160})")
            block2 = asyncio.run(fetch_boom(spec2))
            check("usgs down + no cache: status=no_data (no raise, no fabrication)",
                  block2["status"] == "no_data" and block2["stage_ft"] is None
                  and block2["as_of_iso"] is None, f"(got {block2!r:.160})")
        finally:
            cfg.CACHE_DIR = old_cache

    # --- Pressure trend classification (pure function over payloads) ---
    now_utc = datetime.now(timezone.utc).replace(minute=0, second=0, microsecond=0)
    hist_times = [(now_utc - timedelta(hours=i)).strftime("%Y-%m-%dT%H:00") for i in (4, 3, 2, 1, 0)]
    p = wx._pressure_summary({"utc_offset_seconds": 0, "hourly": {
        "time": hist_times, "pressure_msl": [1014.0, 1013.6, 1013.2, 1012.9, 1012.5]}})
    check("pressure: falling detected over ~4h window",
          p is not None and p["trend"] == "falling" and p["window_hours"] == 4, f"(got {p!r})")
    check("pressure: hPa->inHg conversion consistent",
          p is not None and abs(p["inhg"] - p["hpa"] * 0.02953) < 0.01, f"(got {p!r})")
    flat = wx._pressure_summary({"utc_offset_seconds": 0, "hourly": {
        "time": hist_times, "pressure_msl": [1013.0] * 5}})
    check("pressure: flat -> steady", flat is not None and flat["trend"] == "steady", f"(got {flat!r})")
    single = wx._pressure_summary({"utc_offset_seconds": 0, "hourly": {
        "time": hist_times[:1], "pressure_msl": [1013.0]}})
    check("pressure: single sample -> unknown (early morning)",
          single is not None and single["trend"] == "unknown", f"(got {single!r})")
    check("pressure: missing variable -> None (no crash)",
          wx._pressure_summary({"utc_offset_seconds": 0, "hourly": {"time": hist_times}}) is None)

    # --- Alert derivation (synthetic OM + USGS fixtures) ---
    times = [(now_utc + timedelta(hours=i)).strftime("%Y-%m-%dT%H:00") for i in range(30)]
    press = [1013.0 if i < 10 else 1012.7 - 0.05 * (i - 10) for i in range(30)]
    probs = [10] * 30
    probs[6] = 80
    om = {"utc_offset_seconds": 0, "hourly": {
        "time": times, "pressure_msl": press, "precipitation_probability": probs}}
    usgs_blk = {"flow_cfs": 6000.0, "flow_prev_cfs": 4000.0, "stage_ft": None, "label": "test river"}
    a = cond_alerts.derive_alerts("sacramento-river-westport", om, usgs_blk)
    keys = {x["key"] for x in a}
    check("alerts: pressure_drop fires (24h low >= 0.5 hPa below current)",
          "pressure_drop" in keys, f"(got {sorted(keys)})")
    check("alerts: rain_incoming fires (80% within 12h)", "rain_incoming" in keys,
          f"(got {sorted(keys)})")
    check("alerts: flow_rising fires (+50% and +2000 cfs vs prior reading)",
          "flow_rising" in keys, f"(got {sorted(keys)})")
    check("alerts: quiet water -> no false positives",
          cond_alerts.derive_alerts("loon-lake", None, None) == [], "(got alerts on quiet scene)")
    a_stock = cond_alerts.derive_alerts("collins-lake", None, None, today=date(2026, 11, 22))
    check("alerts: stocking_tomorrow fires (Nov 23 seeded in knowledge)",
          any(x["key"] == "stocking_tomorrow" for x in a_stock), f"(got {a_stock!r})")
    a_nostock = cond_alerts.derive_alerts("collins-lake", None, None, today=date(2026, 11, 24))
    check("alerts: no stocking alert on a non-stock day",
          not any(x["key"] == "stocking_tomorrow" for x in a_nostock), f"(got {a_nostock!r})")
    a_again = cond_alerts.derive_alerts("sacramento-river-westport", om, usgs_blk)
    check("alerts: stable signatures while the condition persists (dedupe)",
          {x["key"]: x["signature"] for x in a} == {x["key"]: x["signature"] for x in a_again},
          f"({a!r} vs {a_again!r})")


def test_briefing(base, user_id):
    """Consolidated per-trip briefing: plan + conditions + gear (task t_de445f02).

    Endpoint shape for a PLANNED trip (future date -> forecast horizon) and
    a LOGGED trip (past date -> last-known snapshot), plus 404 handling.
    Conditional gear items are pinned hermetically in run_gear_rules_hermetic
    (forced fixtures); here we verify the composed payload wires them through.
    """
    st, waters = req("GET", "/api/waters")
    by_slug = {w["slug"]: w for w in waters}
    sac, collins = by_slug["sacramento-river-westport"], by_slug["collins-lake"]
    # +1 day in the WATER'S timezone: the Open-Meteo window is fetched with
    # timezone=America/Los_Angeles (app/services/weather.py), so "tomorrow"
    # must be computed in that zone — a UTC-hosted container flips the date
    # 8 h early and would test a trip 2 days out (outside the 48 h window),
    # which the app correctly labels last_known. (task t_09ec0d2d)
    try:
        from zoneinfo import ZoneInfo
        water_today = datetime.now(ZoneInfo("America/Los_Angeles")).date()
    except Exception:
        water_today = datetime.now(timezone(timedelta(hours=-8))).date()  # PST fallback
    future = (water_today + timedelta(days=1)).isoformat()
    past = (water_today - timedelta(days=16)).isoformat()

    # --- planned trip, future date, explicit target --------------------------
    st, trip = req("POST", "/api/trips", {
        "user_id": user_id, "water_id": sac["id"], "date": future,
        "target_species": "chinook salmon", "status": "planned",
    })
    check("briefing: planned trip created", st == 201, f"(got {st})")
    tid = trip["id"]

    st, bf = req("GET", f"/api/trips/{tid}/briefing")
    check("briefing: GET /api/trips/<id>/briefing -> 200", st == 200, f"(got {st})")
    ok_shape = (isinstance(bf, dict) and bf.get("trip_id") == tid
                and bf.get("water", {}).get("slug") == "sacramento-river-westport"
                and all(k in bf for k in ("plan", "conditions", "gear")))
    check("briefing: payload shape (trip_id + water + plan/conditions/gear)", ok_shape,
          f"(keys={sorted(bf) if isinstance(bf, dict) else type(bf)!r})")

    plan = bf.get("plan") or {}
    sp = plan.get("species") or []
    check("briefing: plan.species non-empty, each {name, sprite}",
          bool(sp) and all(isinstance(s.get("name"), str) and s["name"]
                           and isinstance(s.get("sprite"), str) and s["sprite"].endswith(".png")
                           for s in sp), f"(got {sp!r:.160})")
    check("briefing: target species ranks first (chinook)",
          sp and sp[0]["name"] == "chinook salmon", f"(got {sp[:1]!r})")
    check("briefing: sprite matches canonical species-icons table",
          sp and sp[0]["sprite"] == species_icons.resolve_sprite(sp[0]["name"])
          == "salmon.png", f"(got {sp[0]['sprite'] if sp else None!r})")
    regs = plan.get("regs") or {}
    reg_names = [r.get("species", "") for r in regs.get("species") or []]
    check("briefing: plan.regs present with chinook limits",
          isinstance(regs, dict) and any(n.startswith("chinook") for n in reg_names),
          f"(got {reg_names!r})")
    check("briefing: plan.stocking present", isinstance(plan.get("stocking"), dict),
          f"(got {type(plan.get('stocking')).__name__})")
    tac = plan.get("tactics") or {}
    check("briefing: plan.tactics carries rig/lures/tips (top pick)",
          isinstance(tac, dict) and tac.get("rod") and tac.get("lures") and tac.get("tips"),
          f"(got {tac!r:.160})")

    conds = bf.get("conditions") or {}
    VALID_PHASES = {"new moon", "waxing crescent", "first quarter", "waxing gibbous",
                    "full moon", "waning gibbous", "last quarter", "waning crescent"}
    check("briefing: conditions keys (weather/water_level/flow/pressure/lunar/generated_at)",
          all(k in conds for k in ("date", "weather", "water_level", "flow",
                                   "pressure", "lunar", "generated_at")),
          f"(keys={sorted(conds) if isinstance(conds, dict) else type(conds).__name__})")
    check("briefing: conditions.date echoes the trip date",
          conds.get("date") == future, f"(got {conds.get('date')!r})")
    ln = conds.get("lunar") or {}
    check("briefing: lunar phase valid + illumination 0-100",
          ln.get("phase") in VALID_PHASES and isinstance(ln.get("illumination_pct"), int)
          and 0 <= ln["illumination_pct"] <= 100, f"(got {ln!r})")
    wxd = conds.get("weather") or {}
    check("briefing: weather block shaped (temp/wind/rain/sun/horizon keys)",
          all(k in wxd for k in ("temp_min_f", "temp_max_f", "wind_peak_mph",
                                 "precip_prob_max_pct", "sunrise", "sunset", "horizon")),
          f"(keys={sorted(wxd) if isinstance(wxd, dict) else type(wxd).__name__})")
    if wxd.get("source") == "open-meteo":
        check("briefing: future trip date inside 48h forecast window -> horizon=forecast",
              wxd.get("horizon") == "forecast", f"(got {wxd.get('horizon')!r})")
    for key in ("water_level", "flow"):
        v = conds.get(key)
        check(f"briefing: conditions.{key} is null or a proper USGS view",
              v is None or (isinstance(v, dict) and "value" in v and "status" in v
                            and "label" in v and "as_of_iso" in v),
              f"(got {v!r:.160})")
    pr = conds.get("pressure")
    check("briefing: pressure is null or {hpa,inhg,trend}",
          pr is None or (isinstance(pr, dict) and "hpa" in pr and "inhg" in pr
                         and pr.get("trend") in ("rising", "falling", "steady", "unknown")),
          f"(got {pr!r:.160})")

    gear = bf.get("gear") or {}
    base_items = gear.get("base")
    cond_items = gear.get("conditional")
    check("briefing: gear.base non-empty flat checklist",
          isinstance(base_items, list) and base_items
          and all(isinstance(x, str) and x.strip() for x in base_items),
          f"(got {base_items!r:.160})")
    check("briefing: gear.conditional is a list of {item, reason}",
          isinstance(cond_items, list)
          and all(isinstance(c, dict) and isinstance(c.get("item"), str) and c["item"]
                  and isinstance(c.get("reason"), str) and c["reason"] for c in cond_items),
          f"(got {cond_items!r:.160})")

    # Synthesized verdict (task t_2da2286a): deterministic GO/CAUTION
    # headline present in the payload and CONSISTENT with its own signals.
    vd = as_dict(bf).get("verdict")
    check("briefing: verdict present (deterministic GO/CAUTION headline)",
          isinstance(vd, dict) and vd.get("level") in ("GO", "CAUTION")
          and isinstance(vd.get("line"), str) and vd["line"].strip()
          and isinstance(vd.get("signals"), dict),
          f"(got {vd!r:.200})")
    sig = (vd or {}).get("signals") or {}
    consistent = True
    if vd and vd.get("level") == "CAUTION":
        consistent = (sig.get("kayak_level") in ("no", "caution", "unknown")
                      or sig.get("severe_wind") or sig.get("high_flow"))
    check("briefing: CAUTION verdict is consistent with its deterministic signals",
          consistent, f"(verdict={vd!r:.200})")

    # --- logged trip, past date ----------------------------------------------
    st, trip2 = req("POST", "/api/trips", {
        "user_id": user_id, "water_id": collins["id"], "date": past,
        "target_species": "rainbow trout", "status": "completed",
    })
    check("briefing: logged trip created", st == 201, f"(got {st})")
    st, bf2 = req("GET", f"/api/trips/{trip2['id']}/briefing")
    check("briefing: logged (past-date) trip -> 200", st == 200, f"(got {st})")
    conds2 = bf2.get("conditions") or {}
    check("briefing: logged trip conditions dated to the past trip date",
          conds2.get("date") == past, f"(got {conds2.get('date')!r})")
    wxd2 = conds2.get("weather") or {}
    if wxd2.get("source") == "open-meteo":
        check("briefing: past trip date -> horizon=last_known (snapshot labelled)",
              wxd2.get("horizon") == "last_known", f"(got {wxd2.get('horizon')!r})")
    sp2 = (bf2.get("plan") or {}).get("species") or []
    check("briefing: logged trip honours its target species",
          sp2 and sp2[0]["name"] == "rainbow trout"
          and sp2[0]["sprite"] == "rainbow-trout.png", f"(got {sp2[:1]!r})")
    # Collins has no USGS gauge: level/flow must be null, never fabricated.
    check("briefing: ungaged water -> water_level/flow null (never fabricated)",
          conds2.get("water_level") is None and conds2.get("flow") is None,
          f"(got level={conds2.get('water_level')!r:.80} flow={conds2.get('flow')!r:.80})")

    # --- 404 + cleanup ---------------------------------------------------------
    st, _ = req("GET", "/api/trips/99999999/briefing")
    check("briefing: unknown trip -> 404", st == 404, f"(got {st})")
    st, _ = req("DELETE", f"/api/trips/{trip2['id']}")
    check("briefing: cleanup logged trip", st == 204, f"(got {st})")
    st, _ = req("DELETE", f"/api/trips/{tid}")
    check("briefing: cleanup planned trip", st == 204, f"(got {st})")


def test_ui_wiring(base):
    """Briefing UI: the Trips tab renders the briefing (sprites, conditions,
    gear checklist) from the new endpoint — wiring markers in app.js/css."""
    js_src = open(os.path.join(_REPO_ROOT, "app", "static", "app.js"), encoding="utf-8").read()
    css_src = open(os.path.join(_REPO_ROOT, "app", "static", "style.css"), encoding="utf-8").read()
    check("UI: briefing fetch wired to /api/trips/<id>/briefing",
          "`/api/trips/${body.dataset.briefing}/briefing`" in js_src,
          "(endpoint call missing in app.js)")
    check("UI: trip card carries a lazy briefing panel",
          'class="briefing-body"' in js_src and 'data-briefing="' in js_src
          and 'class="plan briefing"' in js_src,
          "(briefing <details> missing from the trip card template)")
    check("UI: briefing renders targets with sprites + conditions + gear checklist",
          "renderBriefing" in js_src and "spriteImg(s.name)" in js_src
          and "bf-cond-item" in js_src and "bf-base" in js_src,
          "(renderer missing its three blocks)")
    check("UI: conditional items highlighted with reasons in CSS",
          ".bf-cond-item" in css_src and ".bf-cond-item .reason" in css_src
          and ".briefing-body" in css_src,
          "(briefing styles missing)")
    # Synthesized verdict (task t_2da2286a): rendered first in the briefing
    # panel; the "unknown" kayak level (outside forecast window) is styled.
    check("UI: briefing renders the synthesized verdict line",
          "bf-verdict" in js_src and "b.verdict" in js_src,
          "(verdict render missing from app.js)")
    check("UI: verdict styles (go/caution) + unknown kayak badge present in CSS",
          ".bf-verdict.go" in css_src and ".bf-verdict.caution" in css_src
          and ".kbadge.unknown" in css_src,
          "(verdict/unknown-badge styles missing)")


def test_photos(base, user_id):
    """13. Catch photos (task t_99817b0c): upload -> serve -> delete round-trip.

    Uses a THROWAWAY trip so the cascade test (trip delete sweeps photo files)
    can't disturb the suite's main trip. Multipart bodies are built by hand
    (req_multipart) — the app parses them by hand too (no python-multipart in
    the stack). Storage lands on the data volume next to the DB by default.
    """
    st, waters = req("GET", "/api/waters")
    collins = next(w for w in waters if w["slug"] == "collins-lake")

    st, trip = req("POST", "/api/trips", {
        "user_id": user_id, "water_id": collins["id"], "date": "2026-09-15",
        "notes": "photo round-trip trip", "status": "completed",
    })
    check("photos: throwaway trip created", st == 201, f"(got {st})")
    tid = trip["id"]
    up_url = f"/api/trips/{tid}/photos"

    png = make_png()
    webp = b"RIFF" + struct.pack("<I", 12) + b"WEBP" + b"VP8L" + struct.pack("<I", 0)
    gif = b"GIF89a" + b"\x01\x00\x01\x00"

    # --- PNG round-trip: upload -> served back byte-identical -> delete -----
    st, body, hdrs = req_multipart(up_url, [("file", "catch.png", png, "image/png")])
    check("photos: PNG upload -> 201", st == 201, f"(got {st} {body[:200]!r})")
    p = json.loads(body) if st == 201 else {}
    check("photos: response shape (id/url/ext/size_bytes/trip_id/created_utc)",
          all(k in p for k in ("id", "url", "ext", "size_bytes", "trip_id", "created_utc")),
          f"(keys={sorted(p)})")
    check("photos: type detected from magic bytes (png)", p.get("ext") == "png",
          f"(got {p.get('ext')!r})")
    check("photos: size_bytes matches upload", p.get("size_bytes") == len(png),
          f"({p.get('size_bytes')} vs {len(png)})")
    check("photos: serve URL consistent with id",
          p.get("url") == f"/api/photos/{p.get('id')}", f"(got {p.get('url')!r})")

    st, raw, ct = req_bin(p.get("url", "/api/photos/missing"))
    check("photos: GET /api/photos/<id> -> 200", st == 200, f"(got {st})")
    check("photos: served bytes identical to upload", raw == png,
          f"(served {len(raw)} vs {len(png)} bytes)")
    check("photos: content-type image/png", "image/png" in ct.lower(), f"(got {ct!r})")

    # --- JPEG + WebP magic paths ---------------------------------------------
    st, body, _ = req_multipart(up_url, [("file", "fish.jpg", JPEG_FIXTURE, "image/jpeg")])
    j = json.loads(body) if st == 201 else {}
    check("photos: JPEG upload -> 201 ext=jpg", st == 201 and j.get("ext") == "jpg",
          f"(got {st} ext={j.get('ext')!r})")
    st, raw, ct = req_bin(j.get("url", "/api/photos/missing"))
    check("photos: JPEG served back byte-identical (content-type image/jpeg)",
          st == 200 and raw == JPEG_FIXTURE and "image/jpeg" in ct.lower(),
          f"(got {st} ct={ct!r} len={len(raw)})")
    st, body, _ = req_multipart(up_url, [("file", "shot.webp", webp, "image/webp")])
    w = json.loads(body) if st == 201 else {}
    check("photos: WebP upload -> 201 ext=webp", st == 201 and w.get("ext") == "webp",
          f"(got {st} ext={w.get('ext')!r})")

    # --- trip photo list ------------------------------------------------------
    st, lst = req("GET", f"/api/trips/{tid}/photos")
    lst = lst if isinstance(lst, list) else []
    check("photos: trip list has all 3 uploads", st == 200 and len(lst) == 3,
          f"(got {st} n={len(lst)})")
    check("photos: list items carry serve urls",
          all(item.get("url", "").startswith("/api/photos/") for item in lst),
          f"(got {[i.get('url') for i in lst]!r})")

    # --- optional catch association -------------------------------------------
    st, catch = req("POST", "/api/catches", {"trip_id": tid, "species": "rainbow trout", "count": 1})
    cid = catch.get("id") if st == 201 else None
    st, body, _ = req_multipart(up_url, [("file", "big.png", png, "image/png")],
                                {"catch_id": str(cid)})
    cp = json.loads(body) if st == 201 else {}
    check("photos: optional catch_id association stored",
          st == 201 and cp.get("catch_id") == cid, f"(got {st} catch_id={cp.get('catch_id')!r})")
    st, _body, _ = req_multipart(up_url, [("file", "x.png", png, "image/png")],
                                 {"catch_id": "999999"})
    check("photos: bogus catch_id -> 404", st == 404, f"(got {st})")

    # --- rejections ------------------------------------------------------------
    big = b"\x89PNG\r\n\x1a\n" + b"x" * (10 * 1024 * 1024 + 1)
    st, _body, _ = req_multipart(up_url, [("file", "huge.png", big, "image/png")])
    check("photos: >10 MB upload -> 413", st == 413, f"(got {st})")
    st, _body, _ = req_multipart(up_url, [("file", "anim.gif", gif, "image/gif")])
    check("photos: GIF magic -> 400 (only jpg/png/webp)", st == 400, f"(got {st})")
    st, _body, _ = req_multipart(up_url, [("file", "fake.png", b"not-an-image-at-all", "image/png")])
    check("photos: .png filename with bad magic -> 400 (magic wins over name)", st == 400,
          f"(got {st})")
    st, _body, _ = req_multipart("/api/trips/999999/photos",
                                 [("file", "a.png", png, "image/png")])
    check("photos: unknown trip -> 404", st == 404, f"(got {st})")

    # --- delete: row + file -----------------------------------------------------
    victim = lst[0]["id"]
    st, _ = req("DELETE", f"/api/photos/{victim}")
    check("photos: DELETE -> 204", st == 204, f"(got {st})")
    st, _raw, _ct = req_bin(f"/api/photos/{victim}")
    check("photos: deleted photo -> 404", st == 404, f"(got {st})")
    st, _ = req("DELETE", "/api/photos/00000000deadbeef00000000deadbeef")
    check("photos: delete unknown id -> 404", st == 404, f"(got {st})")
    st, lst2 = req("GET", f"/api/trips/{tid}/photos")
    check("photos: list reflects the delete (3 left)",
          st == 200 and isinstance(lst2, list) and len(lst2) == 3, f"(got {st} n={len(lst2)})")

    # --- cascade: deleting the trip sweeps its photos (rows + files) -----------
    st, _ = req("DELETE", f"/api/trips/{tid}")
    check("photos: trip delete -> 204 (photo rows cascade)", st == 204, f"(got {st})")
    st, _ = req("GET", f"/api/trips/{tid}/photos")
    check("photos: photo list 404 after trip gone", st == 404, f"(got {st})")

    # --- UI wiring: upload button, downscale, grid, lightbox --------------------
    js_src = open(os.path.join(_REPO_ROOT, "app", "static", "app.js"), encoding="utf-8").read()
    css_src = open(os.path.join(_REPO_ROOT, "app", "static", "style.css"), encoding="utf-8").read()
    check("photos UI: trip card has 📷 upload button + hidden file input",
          'data-photonew="' in js_src and 'data-photoinput="' in js_src
          and 'accept="image/jpeg,image/png,image/webp"' in js_src,
          "(upload wiring missing from the trip card template)")
    check("photos UI: client-side canvas downscale (1600px cap) before upload",
          "PHOTO_MAX_EDGE = 1600" in js_src and "preparePhoto" in js_src
          and "createElement(\"canvas\")" in js_src and "canvas.toBlob" in js_src,
          "(downscale path missing)")
    check("photos UI: thumbnail grid + tap-for-full-size lightbox",
          'data-photos="' in js_src and "photo-thumb" in js_src
          and "openLightbox" in js_src and "renderPhotos" in js_src,
          "(grid/lightbox missing)")
    check("photos UI: CSS for grid + lightbox",
          ".photo-grid" in css_src and ".photo-thumb" in css_src and ".lightbox" in css_src,
          "(styles missing)")


def test_spots(base):
    """14. Productive-spot map (task t_99817b0c): spots CRUD + Leaflet wiring.

    CRUD mirrors the gear/catches style (unknown water -> 404, out-of-range
    coords -> 422). The map itself is Leaflet via CDN + OSM tiles (frontend
    only — no container change); offline it degrades to a note + text list.
    """
    # --- create ----------------------------------------------------------------
    st, spot = req("POST", "/api/spots", {
        "name": "North Cove", "water_slug": "collins-lake",
        "lat": 39.5681, "lon": -121.5369, "notes": "early morning bite",
    })
    check("spots: create -> 201", st == 201, f"(got {st} {str(spot)[:160]!r})")
    spot = as_dict(spot)
    check("spots: response shape (id/name/water_slug/lat/lon/notes/created_utc)",
          all(k in spot for k in ("id", "name", "water_slug", "lat", "lon", "notes", "created_utc")),
          f"(keys={sorted(spot)})")
    sid = spot.get("id")

    # --- list + water filter ------------------------------------------------------
    st, all_spots = req("GET", "/api/spots")
    all_spots = all_spots if isinstance(all_spots, list) else []
    check("spots: in global list", st == 200 and any(s["id"] == sid for s in all_spots),
          f"(n={len(all_spots)})")
    st, cl = req("GET", "/api/spots?water_slug=collins-lake")
    cl = cl if isinstance(cl, list) else []
    check("spots: water filter includes it", st == 200 and any(s["id"] == sid for s in cl),
          f"(n={len(cl)})")
    st, ln = req("GET", "/api/spots?water_slug=loon-lake")
    ln = ln if isinstance(ln, list) else []
    check("spots: water filter excludes other waters",
          st == 200 and all(s["id"] != sid for s in ln), f"(n={len(ln)})")
    st, _ = req("GET", "/api/spots?water_slug=atlantic-ocean")
    check("spots: unknown water_slug filter -> 404", st == 404, f"(got {st})")

    # --- get by id -----------------------------------------------------------------
    st, one = req("GET", f"/api/spots/{sid}")
    check("spots: get by id -> 200 with name", st == 200 and as_dict(one).get("name") == "North Cove",
          f"(got {st})")

    # --- update ---------------------------------------------------------------------
    st, upd = req("PUT", f"/api/spots/{sid}", {"name": "North Cove Point", "notes": "structure + dawn"})
    upd = as_dict(upd)
    check("spots: PUT updates name+notes", st == 200 and upd.get("name") == "North Cove Point"
          and upd.get("notes") == "structure + dawn", f"(got {st} {upd!r:.160})")
    check("spots: PUT preserves untouched lat/lon/water",
          upd.get("lat") == 39.5681 and upd.get("lon") == -121.5369
          and upd.get("water_slug") == "collins-lake", f"(got {upd!r:.160})")
    st, _ = req("PUT", f"/api/spots/{sid}", {"lat": 999.0})
    check("spots: out-of-range lat -> 422", st == 422, f"(got {st})")
    st, _ = req("PUT", f"/api/spots/{sid}", {"lon": -999.0})
    check("spots: out-of-range lon -> 422", st == 422, f"(got {st})")
    st, _ = req("PUT", f"/api/spots/{sid}", {"water_slug": "atlantic-ocean"})
    check("spots: PUT to unknown water -> 404", st == 404, f"(got {st})")

    # --- create-edge rejections --------------------------------------------------------
    st, _ = req("POST", "/api/spots", {"name": "X", "water_slug": "atlantic-ocean",
                                       "lat": 10.0, "lon": 10.0})
    check("spots: create with unknown water -> 404", st == 404, f"(got {st})")
    st, _ = req("POST", "/api/spots", {"name": "X", "water_slug": "collins-lake",
                                       "lat": 10.0, "lon": 999.0})
    check("spots: create with out-of-range lon -> 422", st == 422, f"(got {st})")

    # --- delete -------------------------------------------------------------------------
    st, _ = req("DELETE", f"/api/spots/{sid}")
    check("spots: delete -> 204", st == 204, f"(got {st})")
    st, _ = req("GET", f"/api/spots/{sid}")
    check("spots: deleted spot -> 404", st == 404, f"(got {st})")
    st, _ = req("DELETE", "/api/spots/999999")
    check("spots: delete unknown -> 404", st == 404, f"(got {st})")

    # --- map assets + offline-degradation wiring ------------------------------------------
    html_src = open(os.path.join(_REPO_ROOT, "app", "static", "index.html"), encoding="utf-8").read()
    js_src = open(os.path.join(_REPO_ROOT, "app", "static", "app.js"), encoding="utf-8").read()
    check("map: Leaflet CSS linked from CDN",
          "https://cdnjs.cloudflare.com/ajax/libs/leaflet/1.9.4/leaflet.min.css" in html_src,
          "(leaflet stylesheet link missing)")
    check("map: Leaflet JS loaded from CDN (before app.js)",
          "https://cdnjs.cloudflare.com/ajax/libs/leaflet/1.9.4/leaflet.min.js" in html_src
          and html_src.index("leaflet.min.js") < html_src.index("/static/app.js"),
          "(leaflet script missing or loads after app.js)")
    check("map: OSM tile layer + attribution in app.js",
          "tile.openstreetmap.org/{z}/{x}/{y}.png" in js_src and "OpenStreetMap" in js_src,
          "(tile layer missing)")
    check("map: marker icon path pinned to cdnjs via imagePath (absolute iconUrls would be double-prefixed by IconDefault._getIconUrl)",
          "LEAFLET_IMG_BASE = \"https://cdnjs.cloudflare.com/ajax/libs/leaflet/1.9.4/images/\"" in js_src
          and "imagePath: LEAFLET_IMG_BASE" in js_src,
          "(marker icon path pinning missing)")
    check("map: offline fallback — 'Map needs a connection' note + text spot list",
          "Map needs a connection" in js_src and "typeof L" in js_src
          and 'id="mp-list"' in html_src,
          "(offline degradation path missing)")
    check("map: tile-failure chip + watchdog (tiles unavailable note)",
          "mp-tilechip" in js_src and "tileerror" in js_src and "watchdog" in js_src,
          "(tile degradation path missing)")
    check("map: click-to-add spot (prompts -> POST /api/spots)",
          'id="mp-add"' in html_src and "onMapClick" in js_src
          and 'data-tab="map"' in html_src,
          "(add-spot wiring missing)")
    check("map: spot list rows with edit/delete + popup content",
          "data-editspot" in js_src and "data-delspot" in js_src and "bindPopup" in js_src,
          "(spot list/popup wiring missing)")
    check("map: trip card jumps to the water's map view",
          'data-openmap="' in js_src and "openMapForWater" in js_src,
          "(trip-card map button missing)")
    # Regression guards (t_3e3437bb): the river-reach footprint must be the
    # synthesized ellipsePolygon — Leaflet core has NO ellipse factory
    # (only circle/polygon/rectangle), and L.LatLng's to-bounds helper takes
    # a PIXEL size, not a second LatLng (both traps broke the river render
    # in the first pass).
    check("map: river footprint via sampled ellipsePolygon (no L.ellipse/toBounds traps)",
          "ellipsePolygon" in js_src and "L.ellipse" not in js_src and "toBounds(" not in js_src,
          "(expected ellipsePolygon; forbidden: L.ellipse factory, toBounds( call)")


def test_shell_hardening(BASE):
    """16. shell hardening (task t_d4814b4e): PWA (manifest + SW) + regs staleness."""
    # --- manifest ------------------------------------------------------------
    st, body = req("GET", "/manifest.webmanifest")
    man = as_dict(body)
    check("manifest: GET /manifest.webmanifest -> 200 (parseable JSON)",
          st == 200 and man.get("name"), f"(got {st} {body!r:.120})")
    check("manifest: name/short_name/display=standalone/theme+background",
          man.get("name") == "Chasing Tail(s)" and man.get("short_name")
          and man.get("display") == "standalone"
          and man.get("theme_color") and man.get("background_color"),
          f"(got {man!r:.200})")
    icons = man.get("icons") or []
    sizes = {(i.get("sizes"), i.get("type")) for i in icons}
    check("manifest: 192x192 + 512x512 PNG icons declared",
          ("192x192", "image/png") in sizes and ("512x512", "image/png") in sizes,
          f"(icons={icons!r})")
    for ic in icons:
        st_i, blob, ct_i = req_bin(ic.get("src", "/"))
        check(f"manifest icon {ic.get('src')}: served as PNG (magic bytes)",
              st_i == 200 and blob[:8] == b"\x89PNG\r\n\x1a\n" and "png" in ct_i,
              f"(got {st_i} {ct_i} {blob[:8]!r})")
    st, _ = req("GET", "/static/manifest.webmanifest")
    check("manifest: /static/manifest.webmanifest also served (static mount)",
          st == 200, f"(got {st})")
    st, html, _ = req_bin("/")
    check("index.html: <link rel=manifest> + theme-color wired",
          st == 200 and b'rel="manifest"' in html and b"theme-color" in html
          and b"net-banner" in html, f"(got {st})")

    # --- service worker --------------------------------------------------------
    st, sw, ct_sw = req_bin("/sw.js")
    swtxt = sw.decode("utf-8", "replace")
    check("sw.js: GET /sw.js -> 200 application/javascript",
          st == 200 and "javascript" in ct_sw, f"(got {st} {ct_sw})")
    check("sw.js: versioned caches (ct-shell-/ct-runtime-) + activate purge",
          "ct-shell-" in swtxt and "ct-runtime-" in swtxt
          and 'addEventListener("activate"' in swtxt and "caches.keys()" in swtxt,
          f"(len={len(swtxt)})")
    check("sw.js: PATTERN-based caching (all /static/*, all /api/* GETs, Leaflet CDN)",
          'startsWith("/static/")' in swtxt and 'startsWith("/api/")' in swtxt
          and "cdnjs.cloudflare.com" in swtxt and "ignoreSearch: false" in swtxt,
          "(expected pattern guards, not a hardcoded asset list)")
    check("sw.js: SWR for API GETs + offline fallback + stale announcement",
          "SWR_MAX_AGE_MS" in swtxt and "offline" in swtxt.lower()
          and '"ct:stale"' in swtxt, "")
    st, _, _ = req_bin("/static/sw.js")
    check("sw.js: /static/sw.js also served (static mount)", st == 200, f"(got {st})")
    st, aj, _ = req_bin("/static/app.js")
    ajtxt = aj.decode("utf-8", "replace")
    check("app.js: registers /sw.js (non-fatal) + offline indicator wiring",
          'serviceWorker.register("/sw.js")' in ajtxt and "navigator.onLine" in ajtxt
          and 'addEventListener("offline"' in ajtxt and '"ct:stale"' in ajtxt
          and "net-banner" in ajtxt, "")

    # --- regs meta endpoint ----------------------------------------------------
    st, rm = req("GET", "/api/regs/meta")
    rm = as_dict(rm)
    check("regs meta: GET /api/regs/meta -> 200 with ISO as-of date",
          st == 200 and isinstance(rm.get("regs_as_of"), str)
          and len(rm.get("regs_as_of", "")) == 10 and rm.get("regs_as_of", "")[4] == "-",
          f"(got {st} {rm!r:.160})")
    from app import knowledge
    check("regs meta: as-of matches the knowledge.REGS_AS_OF seed",
          rm.get("regs_as_of") == knowledge.REGS_AS_OF,
          f"(endpoint={rm.get('regs_as_of')!r} seed={knowledge.REGS_AS_OF!r})")
    check("regs meta: current seed is NOT stale (within 12 months)",
          rm.get("regs_stale") is False and rm.get("regs_warning") is None
          and isinstance(rm.get("regs_age_days"), int) and rm["regs_age_days"] >= 0
          and rm.get("regs_stale_after"),
          f"(got {rm!r:.200})")
    st, plan = req("GET", "/api/recommend?water_slug=collins-lake"
                   "&date=2026-12-15&live_weather=false")
    pm = as_dict(plan).get("regs_meta") or {}
    check("regs meta: recommend plan carries regs_meta (UI stamp source)",
          st == 200 and pm.get("regs_as_of") == knowledge.REGS_AS_OF
          and pm.get("regs_stale") is False, f"(got {pm!r:.160})")

    # --- staleness logic (hermetic; backdated fixture) --------------------------
    from app.services import regs_meta as rmeta
    orig = knowledge.REGS_AS_OF
    try:
        # Seed 2026-07-10: exactly 12 months -> NOT stale (strictly-older rule).
        s_eq = rmeta.regs_stamp(today=date(2027, 7, 10))
        check("staleness: exactly 12 months -> not stale (strict boundary)",
              s_eq["regs_stale"] is False and s_eq["regs_warning"] is None,
              f"(got {s_eq!r})")
        s_past = rmeta.regs_stamp(today=date(2027, 7, 11))
        check("staleness: 12 months + 1 day -> stale with CDFW/July warning",
              s_past["regs_stale"] is True and "CDFW" in (s_past["regs_warning"] or "")
              and "July" in (s_past["regs_warning"] or "")
              and s_past["regs_stale_after"] == "2027-07-10",
              f"(got {s_past!r})")
        # Backdated fixture: seed >12 months old vs a fixed "today" -> stale.
        knowledge.REGS_AS_OF = "2025-01-15"
        s_back = rmeta.regs_stamp(today=date(2026, 11, 26))
        check("staleness: backdated seed 2025-01-15 -> stale (banner would show)",
              s_back["regs_stale"] is True and s_back["regs_age_days"] > 365
              and s_back["regs_warning"], f"(got {s_back!r})")
        # Refreshing the seeds clears the banner (same clock, fresh date).
        knowledge.REGS_AS_OF = "2026-11-01"
        s_fresh = rmeta.regs_stamp(today=date(2026, 11, 26))
        check("staleness: refreshed seed clears the banner automatically",
              s_fresh["regs_stale"] is False and s_fresh["regs_warning"] is None,
              f"(got {s_fresh!r})")
        # Corrupt seed date: no raise, no false alarm, raw value surfaced.
        knowledge.REGS_AS_OF = "not-a-date"
        s_bad = rmeta.regs_stamp(today=date(2026, 11, 26))
        check("staleness: corrupt as-of -> no raise, not stale, raw surfaced",
              s_bad["regs_stale"] is False and s_bad["regs_as_of"] == "not-a-date"
              and s_bad["regs_age_days"] is None, f"(got {s_bad!r})")
    finally:
        knowledge.REGS_AS_OF = orig
    check("staleness: fixture restored (seed untouched)",
          knowledge.REGS_AS_OF == orig, f"(got {knowledge.REGS_AS_OF!r})")

    # --- UI wiring for the stamp + banner ---------------------------------------
    check("app.js: 'Regs as of' stamp + staleness banner rendering wired",
          "Regs as of" in ajtxt and "regs_meta" in ajtxt and "regs-warn" in ajtxt
          and "regsMetaLocallyStale" in ajtxt, "")


def test_trim_tier1_quickwins(BASE):
    """17. Trim + tier-1 + quick wins (task t_ecd42a85).

    Approved cuts:
      - Community tab removed from the nav (the FishBrain import is
        relocated to a quiet collapsed card under the Trips tab; import
        machinery + batch undo preserved — API coverage lives in the
        catch-import section above)
      - wx-fit COMPOSITE score no longer exposed in the UI (individual
        factors stay as display-only notes; the score remains in the API
        for tie-breaking)
      - trip cards collapsed to primary actions + a "…" overflow menu,
        with human-readable dates (not raw ISO)
      - Chat tab hidden (dead phase-2 placeholder; the /api/chat stub
        stays for a later phase)
    Tier-1: per-water map framing with a MIN-ZOOM FLOOR + a visible
    permanent water-name label; "Focus water" reframes via the framer.
    Quick wins: proper page title (no horse emoji); forecast chips render
    the unit from the API's tempUnit field (FE/BE contract).
    """
    html_src = open(os.path.join(_REPO_ROOT, "app", "static", "index.html"), encoding="utf-8").read()
    js_src = open(os.path.join(_REPO_ROOT, "app", "static", "app.js"), encoding="utf-8").read()
    css_src = open(os.path.join(_REPO_ROOT, "app", "static", "style.css"), encoding="utf-8").read()

    # --- cut 1: Community tab gone, import relocated under Trips -----------
    check("trim: nav has no Community tab", 'data-tab="community"' not in html_src)
    check("trim: no Community section in the page", 'id="tab-community"' not in html_src)
    check("trim: relocated import card lives INSIDE the Trips section",
          'id="fb-import-details"' in html_src
          and html_src.index('id="tab-trips"') < html_src.index('id="fb-import-details"')
          and html_src.index('id="fb-import-details"') < html_src.index('id="tab-plan"'),
          "(import card missing or not inside the Trips section)")
    check("trim: import card is quiet (collapsed <details>)",
          '<details class="card fb-import" id="fb-import-details">' in html_src)
    check("trim: import machinery wired (import + batch undo)",
          '"#fb-import-btn"' in js_src and '"#fb-text"' in js_src
          and "data-undobat" in js_src and "loadFbImports" in js_src
          and "/api/community/fishbrain/import" in js_src,
          "(import/undo wiring missing from app.js)")
    check("trim: community feed UI gone (no cm-* widgets, no Reddit pane)",
          'id="cm-' not in html_src and "cm-rd-posts" not in js_src
          and "CM_WATER_NAMES" not in js_src and "loadCommunity" not in js_src)

    # --- cut 2: no composite wx-fit score in the UI -------------------------
    check("trim: no composite score rendered in the plan panel",
          "score ${s.score}" not in js_src)
    check("trim: no composite score rendered in the briefing",
          'score ${s.score ?? "?"}' not in js_src)
    check("trim: honest activity labels still shown (display-only factors)",
          "(${esc(s.activity)})" in js_src and '(${esc(s.activity || "?")})' in js_src)

    # --- cut 3: trip-card collapse ------------------------------------------
    check("trim: trip card has a '…' overflow menu",
          'data-more="' in js_src and 'class="trip-menu"' in js_src
          and ".trip-menu" in css_src and "closeTripMenus" in js_src)
    check("trim: overflow still exposes photos/map/edit/delete",
          all(k in js_src for k in ('data-photonew="', 'data-openmap="',
                                    'data-edittrip="', 'data-deltrip="')))
    check("trim: trip card renders human dates (fmtDate, not raw ISO)",
          "function fmtDate(" in js_src and "${esc(fmtDate(t.date))}" in js_src)

    # --- cut 4: Chat tab — restored as a FUNCTIONAL grounded assistant --------
    # (task t_38d49bbc): the trim removed the DEAD placeholder pane; the
    # Phase 1 MVP puts the tab BACK, wired to POST /api/assistant/query
    # (grounded in the app's own data, fail-soft). The old dead-pane
    # markers stay gone.
    check("chat: nav carries the Chat tab (restored, functional)",
          'data-tab="chat"' in html_src)
    check("chat: Chat section present with water/date scoping + message pane",
          'id="tab-chat"' in html_src and 'id="chat-water"' in html_src
          and 'id="chat-date"' in html_src and 'id="chat-log"' in html_src
          and 'id="chat-input"' in html_src)
    check("chat: JS posts to /api/assistant/query (grounded assistant)",
          '/api/assistant/query' in js_src and 'function sendChat(' in js_src)
    check("chat: old dead-placeholder markers stay gone",
          "loadChatBadge" not in js_src and '#chat-form' not in js_src)

    # --- tier-1: map framing -------------------------------------------------
    check("map: min-zoom floor + per-water framing helpers present",
          "function zoomForBounds(" in js_src and "function waterFloorZoom(" in js_src
          and "function waterFrameZoom(" in js_src and "function frameOnWater(" in js_src)
    check("map: initial framing uses the floor-aware framer",
          "frameOnWater(w, { includeSpots: true })" in js_src)
    check("map: Focus water reframes via the floor-aware framer",
          "frameOnWater(w, { animate: true })" in js_src)
    check("map: visible permanent water-name label",
          'className: "water-label", permanent: true' in js_src
          and ".leaflet-tooltip.water-label" in css_src)

    # --- quick win: tempUnit FE/BE contract ----------------------------------
    check("chips: UI reads the API's tempUnit field (contract fix)",
          "p.tempUnit" in js_src and "p.temperatureUnit" not in js_src)
    st, wx = req("GET", "/api/weather/collins-lake")
    nws = as_dict(wx).get("nws", {}) if st == 200 else {}
    periods = nws.get("periods", [])
    check("chips: API periods carry tempUnit (FE/BE contract)",
          st == 200 and len(periods) > 0 and all("tempUnit" in p for p in periods),
          f"(st={st} n_periods={len(periods)})")

    # --- quick win: proper page title ----------------------------------------
    m = re.search(r"<title>(.*?)</title>", html_src, re.S)
    title = m.group(1).strip() if m else ""
    check("title: proper title, no horse emoji",
          "Chasing Tail(s)" in title and "\U0001F434" not in title,
          f"(title={title!r})")


def test_frontend_polish(BASE):
    """19. Frontend polish (task t_30aaeeba): mobile adaptation, inline
    errors, gear-brand consistency, structured Plan output.

    Mostly static checks against the DEPLOYED shell (fetched over HTTP so
    we verify what the container actually ships) plus one live recommend
    call for the gear brand and a hermetic knowledge-module check.
    """
    def _get_text(path):
        # req() JSON-decodes every body; static assets are plain text.
        r = urllib.request.Request(BASE + path)
        try:
            with urllib.request.urlopen(r, timeout=60) as resp:
                return resp.status, resp.read().decode("utf-8", "replace")
        except urllib.error.HTTPError as e:
            return e.code, e.read().decode("utf-8", "replace")

    st_js, js_src = _get_text("/static/app.js")
    st_css, css_src = _get_text("/static/style.css")
    st_html, html_src = _get_text("/")
    st_sw, sw_src = _get_text("/sw.js")
    check("polish: shell assets served (app.js / style.css / index / sw)",
          st_js == 200 and st_css == 200 and st_html == 200 and st_sw == 200
          and isinstance(js_src, str) and isinstance(css_src, str)
          and isinstance(html_src, str) and isinstance(sw_src, str),
          f"(sts={st_js},{st_css},{st_html},{st_sw})")
    js_src = js_src or ""
    css_src = css_src or ""
    html_src = html_src or ""
    sw_src = sw_src or ""

    # --- trip-card "…" overflow menu: the hidden attr must actually hide ----
    # Regression (t_b248c0c3): .trip-menu { display: flex } is author CSS,
    # which beats the UA stylesheet's [hidden] { display: none } (origin
    # outranks specificity), so every card's menu rendered OPEN on load and
    # the outside-click/Escape handlers — which only set hidden=true — could
    # never dismiss it. The author [hidden] rule (0,2,0) restores it. Assert
    # on the SERVED stylesheet so a container shipping the old bytes fails.
    m_menu_hidden = re.search(r"\.trip-menu\[hidden\]\s*\{([^}]*)\}", css_src)
    check("menu: served style.css has .trip-menu[hidden] { display: none } "
          "(overflow menu hidden on load)",
          m_menu_hidden is not None and "display: none" in m_menu_hidden.group(1),
          "(rule missing or lacks display:none — menus stuck open on load)")

    # --- inline errors (11 blocking native dialogs replaced) -----------------
    m_alert = re.search(r"(?<![A-Za-z_$])alert\s*\(", js_src)
    check("errors: zero native alert() calls left in app.js",
          m_alert is None,
          f"(found at offset {m_alert.start() if m_alert else '?'})")
    check("errors: inlineError helper renders .err[role=alert] inline",
          "function inlineError(" in js_src
          and 'el.className = "err inline-err"' in js_src
          and 'el.setAttribute("role", "alert")' in js_src)
    for frag in (
        '"Failed to log catch: "',
        '"Failed to delete catch: "',
        '"Failed to delete trip: "',
        '"Failed to save trip: "',
        '"Failed to add trip: "',
        'Photo "${file.name}" failed: ',
        '"Failed to delete photo: "',
        '"Failed to add spot: "',
        '"Failed to update spot: "',
        '"Failed to delete spot: "',
        '"Batch removal failed: "',
    ):
        label = frag.strip('"').split(":")[0][:30]
        check(f"errors: former alert site now inline ({label!r})", frag in js_src)
    check("errors: Plan tab keeps its inline 'Planning failed:' pattern",
          "Planning failed:" in js_src)

    # --- mobile: bottom tab bar + 44px touch targets --------------------------
    m_mob = re.search(r'<nav id="tabs-mobile"[^>]*>(.*?)</nav>', html_src, re.S)
    mob_btns = re.findall(r'data-tab="(\w+)"', m_mob.group(1)) if m_mob else []
    check("mobile: bottom tab bar carries all 6 tabs",
          m_mob is not None and mob_btns == ["trips", "plan", "map", "weather", "gear", "chat"],
          f"(buttons={mob_btns})")
    check("mobile: header nav + bottom bar share .tabs (one handler, synced)",
          '<nav id="tabs" class="tabs"' in html_src and '$$(".tabs button")' in js_src)
    check("mobile: 44px touch-target rules in the <=720px media query",
          "@media (max-width: 720px)" in css_src and "min-height: 44px" in css_src)

    # --- contrast: secondary text raised for outdoor glare --------------------
    def _wcag_lum(hexc):
        hexc = hexc.lstrip("#")
        rgb = [int(hexc[i:i + 2], 16) / 255 for i in (0, 2, 4)]
        lin = [c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4
               for c in rgb]
        return 0.2126 * lin[0] + 0.7152 * lin[1] + 0.0722 * lin[2]

    def _ratio(a, b):
        la, lb = sorted((_wcag_lum(a), _wcag_lum(b)), reverse=True)
        return (la + 0.05) / (lb + 0.05)

    m_dim = re.search(r"--dim:\s*(#[0-9a-fA-F]{6})", css_src)
    m_panel = re.search(r"--panel:\s*(#[0-9a-fA-F]{6})", css_src)
    check("contrast: --dim/--panel parse from the stylesheet",
          bool(m_dim and m_panel),
          f"(dim={m_dim.group(1) if m_dim else None} "
          f"panel={m_panel.group(1) if m_panel else None})")
    if m_dim and m_panel:
        r_new = _ratio(m_dim.group(1), m_panel.group(1))
        r_old = _ratio("#8fa398", m_panel.group(1))
        check("contrast: secondary text raised above the old 6.2:1 baseline",
              r_new > 7.0 and r_new > r_old,
              f"(new={r_new:.2f}:1 old={r_old:.2f}:1)")

    # --- gear brand: the Sahara 2500J is a PENN reel --------------------------
    from app import knowledge  # pure data module (stdlib only)
    shimano_hits = [sp for sp, t in knowledge.TACTICS.items()
                    if "shimano" in (t.get("rod") or "").lower()]
    check("gear-brand: no Shimano in any TACTICS rod",
          not shimano_hits, f"(offenders={shimano_hits})")
    rods = [t.get("rod") or "" for t in knowledge.TACTICS.values()]
    sahara_rods = [r for r in rods if "sahara" in r.lower()]
    check("gear-brand: every TACTICS rod citing the Sahara says 'Penn Sahara 2500J'",
          bool(sahara_rods) and all("Penn Sahara 2500J" in r for r in sahara_rods),
          f"(sahara rods={sahara_rods!r:.200})")
    check("gear-brand: gear-library reel is 'Penn Sahara 2500J'",
          any(r.get("name") == "Penn Sahara 2500J"
              for r in knowledge.GEAR["reels"]))
    st, rec = req("GET", "/api/recommend?water_slug=collins-lake"
                  "&date=2026-12-19&live_weather=false")
    rec_body = as_dict(rec)
    rec_txt = json.dumps(rec_body)
    sug_rods = [s.get("rod") or "" for s in rec_body.get("suggestions", [])]
    check("gear-brand: live plan output says 'Penn Sahara 2500J' (no Shimano)",
          st == 200 and any("Penn Sahara 2500J" in r for r in sug_rods)
          and "Shimano" not in rec_txt,
          f"(st={st} rods={sug_rods!r:.160})")

    # --- Plan tab: structured sections targets->conditions->gear->limits ------
    i_start = js_src.find('#plan-form").addEventListener("submit"')
    i_end = js_src.find("// ---------- plan: dossier-sourced context blocks")
    window = js_src[i_start:i_end] if 0 <= i_start < i_end else ""
    heads = {
        "targets": re.search(r"<h3>\U0001F3AF Targets</h3>", window),
        "conditions": re.search(r"<h3>\U0001F326(?:\uFE0F)? Conditions</h3>", window),
        "gear": re.search(r"<h3>\U0001F392 Gear</h3>", window),
        "limits": re.search(r"<h3>\u2696(?:\uFE0F)? Limits</h3>", window),
    }
    pos = [m.start() if m else -1 for m in heads.values()]
    check("plan: all four section headings present in the Plan renderer",
          all(p >= 0 for p in pos), f"(positions={pos})")
    check("plan: sections ordered targets -> conditions -> gear -> limits",
          all(p >= 0 for p in pos) and pos == sorted(pos), f"(positions={pos})")
    check("plan: old flat data-dump markup is gone (card.sugg)",
          'class="card sugg"' not in js_src)
    check("plan: hard data labelled (plan-label) + narrative separated (plan-tip)",
          'class="plan-label"' in js_src and 'class="plan-tip"' in js_src)

    # --- SW: shell version bumped so stale clients revalidate -----------------
    check("sw: CT_VERSION bumped to 10 for the shell change (was 9; t_38d49bbc chat tab)",
          'const CT_VERSION = "10";' in sw_src)


# ===========================================================================
# 20. Hardening (task t_fc2254e4): concurrency, security, robustness, SW
# ===========================================================================

def _fetch_text(path, timeout=90):
    """GET a text asset; returns (status, text)."""
    r = urllib.request.Request(BASE + path, method="GET")
    try:
        with urllib.request.urlopen(r, timeout=timeout) as resp:
            return resp.status, resp.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode("utf-8", "replace")


def _has_underscore_key(obj):
    """True if any dict key anywhere in this JSON value starts with '_'."""
    if isinstance(obj, dict):
        for k, v in obj.items():
            if isinstance(k, str) and k.startswith("_"):
                return True
            if _has_underscore_key(v):
                return True
    elif isinstance(obj, list):
        return any(_has_underscore_key(v) for v in obj)
    return False


def run_hardening_hermetic():
    """In-process hardening checks against a TEMP database.

    Points config.DATABASE_PATH/PHOTO_DIR at a scratch dir and drives the
    real FastAPI app through starlette's TestClient (httpx is already an
    app dependency), so we can:
      - read the busy_timeout pragma on a real app connection,
      - hold the SQLite write lock from a thread and watch a concurrent
        POST behave (wait-then-succeed; friendly 503 past the timeout),
      - orphan a user row and prove the trips join degrades to null,
      - exercise the startup photo reconciliation on a scratch photo dir.
    Config is restored before return; the temp dir is removed.
    """
    import shutil
    import tempfile
    import threading
    import sqlite3 as sq
    from pathlib import Path

    import app.config as cfg
    import app.db as dbmod

    try:
        from app.main import app
        from fastapi.testclient import TestClient
    except ImportError as e:
        check("hermetic: fastapi TestClient importable (httpx present)",
              False, f"(import failed: {e})")
        return

    tmp = tempfile.mkdtemp(prefix="ct-hardening-")
    orig_db, orig_photo = cfg.DATABASE_PATH, cfg.PHOTO_DIR
    cfg.DATABASE_PATH = os.path.join(tmp, "hardening.db")
    cfg.PHOTO_DIR = Path(tmp) / "photos"  # the app expects a Path (calls .mkdir)

    def call(client, method, path, **kw):
        """TestClient -> (status, body) like the suite's req() helper.

        starlette's TestClient returns a Response object; normalize it so
        the checks below read identically to the live-HTTP checks.
        """
        resp = getattr(client, method)(path, **kw)
        try:
            body = resp.json()
        except Exception:
            body = resp.text
        return resp.status_code, body

    try:
        dbmod.init_db()
        with TestClient(app) as client:
            # --- busy_timeout is set on every app connection ---------------
            c = dbmod.connect()
            bt = c.execute("PRAGMA busy_timeout").fetchone()[0]
            c.close()
            check("hermetic: db.connect() sets PRAGMA busy_timeout >= 10000ms",
                  bt >= 10000, f"(got {bt})")

            # Setup: user + trip + water
            st, u = call(client, "post", "/api/users", json={"name": "Hardener"})
            uid = u["id"]
            st, ws = call(client, "get", "/api/waters")
            wid = ws[0]["id"]
            st, t = call(client, "post", "/api/trips", json={
                "user_id": uid, "water_id": wid, "date": "2026-12-20"})
            tid = t["id"]

            def hold_lock(seconds):
                hc = sq.connect(cfg.DATABASE_PATH)
                hc.execute("BEGIN IMMEDIATE")
                time.sleep(seconds)
                hc.commit()
                hc.close()

            # --- concurrent write held >5s: waits, then succeeds (no 500) --
            th = threading.Thread(target=hold_lock, args=(7,))
            th.start()
            t0 = time.monotonic()
            st, body = call(client, "post", "/api/catches", json={
                "trip_id": tid, "species": "Concurrency Bass", "count": 1},
                timeout=120)
            elapsed = time.monotonic() - t0
            th.join()
            check("hermetic: POST /api/catches during a 7s write-lock hold -> 201 (waits, no 500)",
                  st == 201 and body.get("species") == "Concurrency Bass",
                  f"(got {st} {str(body)[:120]})")
            check("hermetic: the write actually WAITED for the lock (elapsed >= 5s)",
                  elapsed >= 5.0, f"(elapsed {elapsed:.1f}s)")

            # --- lock held PAST busy_timeout: friendly 503, not bare 500 ---
            th = threading.Thread(target=hold_lock, args=(17,))
            th.start()
            t0 = time.monotonic()
            st, body = call(client, "post", "/api/catches", json={
                "trip_id": tid, "species": "Busy Bass", "count": 1},
                timeout=120)
            elapsed = time.monotonic() - t0
            th.join()
            detail = body.get("detail") if isinstance(body, dict) else str(body)
            check("hermetic: lock held past busy_timeout -> 503 'database busy' (not 500)",
                  st == 503 and "busy" in str(detail).lower(),
                  f"(got {st} {str(body)[:120]})")
            check("hermetic: the 503 came after waiting ~busy_timeout (10s <= elapsed <= 20s)",
                  10.0 <= elapsed <= 20.0, f"(elapsed {elapsed:.1f}s)")

            # --- orphaned user: trips degrade to null, not 500 -------------
            oc = sq.connect(cfg.DATABASE_PATH)
            oc.execute("PRAGMA foreign_keys=OFF")
            oc.execute("DELETE FROM users WHERE id=?", (uid,))
            oc.commit()
            oc.close()
            st, trips = call(client, "get", "/api/trips")
            mine = ([x for x in trips if x["id"] == tid]
                    if isinstance(trips, list) else [])
            check("hermetic: GET /api/trips with an ORPHANED user -> 200, user_name null (not 500)",
                  st == 200 and mine and mine[0]["user_name"] is None,
                  f"(got {st} {str(mine)[:120]})")
            st, one = call(client, "get", f"/api/trips/{tid}")
            check("hermetic: GET /api/trips/<id> with orphaned user -> 200, user_name null",
                  st == 200 and one.get("user_name") is None,
                  f"(got {st} {str(one)[:120]})")

            # --- startup photo reconciliation -------------------------------
            from app.services import photo_store
            pdir = os.path.join(cfg.PHOTO_DIR, str(tid))  # tid exists (API-made)
            os.makedirs(pdir, exist_ok=True)
            legit = os.path.join(pdir, "aaa111bbb222ccc333ddd444eee555.jpg")
            with open(legit, "wb") as f:
                f.write(b"\xff\xd8\xff\xe0fake")
            orphan = os.path.join(pdir, "fff999aaa888bbb777ccc666ddd555.png")
            with open(orphan, "wb") as f:
                f.write(b"\x89PNG\r\n\x1a\nfake")
            tmpfile = os.path.join(pdir, ".tmp-crashleftover")
            with open(tmpfile, "wb") as f:
                f.write(b"junk")
            stranger = os.path.join(pdir, "notaphoto.txt")
            with open(stranger, "wb") as f:
                f.write(b"leave me")
            rc = dbmod.connect()
            rc.execute(
                "INSERT INTO photos (id, trip_id, catch_id, ext, size_bytes, created_utc) "
                "VALUES (?,?,?,?,?,?)",
                ("aaa111bbb222ccc333ddd444eee555", tid, None, "jpg", 14,
                 "2026-11-28T00:00:00Z"))
            rc.commit()
            removed = photo_store.reconcile_orphan_photos(rc)
            rc.close()
            check("hermetic: startup reconciliation removes orphan + .tmp, keeps legit + strangers",
                  removed == 2 and not os.path.exists(orphan)
                  and not os.path.exists(tmpfile)
                  and os.path.exists(legit) and os.path.exists(stranger),
                  f"(removed={removed} orphan_kept={os.path.exists(orphan)} "
                  f"tmp_kept={os.path.exists(tmpfile)} legit_kept={os.path.exists(legit)} "
                  f"stranger_kept={os.path.exists(stranger)})")
    finally:
        cfg.DATABASE_PATH, cfg.PHOTO_DIR = orig_db, orig_photo
        shutil.rmtree(tmp, ignore_errors=True)


def test_hardening(base, user_id):
    print("\n[20] hardening (task t_fc2254e4)")

    js_st, js = _fetch_text("/static/app.js")
    sw_st, sw = _fetch_text("/sw.js")
    repo = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    db_src = open(os.path.join(repo, "app", "db.py")).read()
    main_src = open(os.path.join(repo, "app", "main.py")).read()
    comm_src = open(os.path.join(repo, "app", "routers", "community.py")).read()

    # --- concurrency ---------------------------------------------------------
    check("concurrency: db.connect() sets PRAGMA busy_timeout (source)",
          "PRAGMA busy_timeout" in db_src)
    check("concurrency: community import commits in chunks (IMPORT_COMMIT_CHUNK)",
          "IMPORT_COMMIT_CHUNK = 200" in comm_src
          and "% IMPORT_COMMIT_CHUNK == 0" in comm_src)

    # --- security: CORS dropped ----------------------------------------------
    r = urllib.request.Request(base + "/api/waters", method="GET",
                               headers={"Origin": "http://attacker.example"})
    try:
        with urllib.request.urlopen(r, timeout=30) as resp:
            cors_hdr, st = resp.headers.get("Access-Control-Allow-Origin"), resp.status
    except urllib.error.HTTPError as e:
        cors_hdr, st = e.headers.get("Access-Control-Allow-Origin"), e.code
    check("security: cross-origin request gets NO Access-Control-Allow-Origin (CORS dropped)",
          st == 200 and cors_hdr is None, f"(status {st}, ACAO={cors_hdr!r})")
    check("security: no CORSMiddleware registered in main.py (source)",
          "CORSMiddleware" not in main_src)

    # --- security: photo_url scheme guard (XSS) -------------------------------
    check("xss: app.js defines the http(s)-only link guard",
          js_st == 200 and "const SAFE_LINK_RE = /^https?:\\/\\//i;" in js)
    check("xss: FishBrain photo <a> is emitted only when the guard passes",
          "SAFE_LINK_RE.test(String(r.photo_url))" in js
          and 'href="${esc(r.photo_url)}"' in js)
    st, ws = req("GET", "/api/waters")
    wid = ws[0]["id"]
    st, tr = req("POST", "/api/trips",
                 {"user_id": user_id, "water_id": wid, "date": "2026-12-21"})
    tid = tr["id"]
    evil_csv = ("species,date,weight,length,location,notes,photo\n"
                "Bass,2026-11-01,2.5,14,Collins Lake,xss probe,javascript:alert(1)\n"
                "Trout,2026-11-02,1.2,11,Loon Lake,ok photo,https://example.com/t.jpg\n")
    st, imp = req_raw("POST", "/api/community/fishbrain/import", evil_csv,
                      ctype="text/csv")
    batch_x = as_dict(imp).get("batch_id") if st == 200 else None
    check("xss: crafted export imports (server stores raw data; UI guard is client-side)",
          st == 200 and as_dict(imp).get("imported") == 2, f"(got {st} {str(imp)[:120]})")
    st, com = req("GET", "/api/community?days=30")
    rows = as_dict(com).get("fishbrain", {}).get("rows", [])
    evil = [x for x in rows if x.get("photo_url") == "javascript:alert(1)"]
    ok_photo = [x for x in rows if x.get("photo_url") == "https://example.com/t.jpg"]
    check("xss: malicious photo_url round-trips through the API unchanged (guard is in the UI)",
          st == 200 and len(evil) == 1 and len(ok_photo) == 1,
          f"(got {st} n_evil={len(evil)} n_ok={len(ok_photo)})")
    if batch_x:
        req("DELETE", f"/api/community/fishbrain/import/{batch_x}")

    # --- frontend robustness ---------------------------------------------------
    m = re.search(r"async function renderCatches\(tripId\) \{.*?\n\}", js, re.S)
    rc_fn = m.group(0) if m else ""
    check("robustness: renderCatches has a try/catch error path with retry (mirror renderPhotos)",
          "try {" in rc_fn and "catch" in rc_fn
          and "Couldn't load catches" in rc_fn and "data-retrycatches" in rc_fn,
          f"(fn_len={len(rc_fn)})")
    check("ux: edit-trip is a full-field modal (water <select> + date/species/notes/status)",
          "function editTripDialog" in js and '<select id="dlg-water">' in js
          and 'id="dlg-date"' in js and 'id="dlg-species"' in js
          and 'id="dlg-notes"' in js and 'id="dlg-status"' in js
          and 'function pickWaterDialog' not in js)
    check("ux: spot add/edit is a name+notes modal (dialog, not free-text prompts)",
          "function spotDialog" in js and 'id="dlg-spot-name"' in js
          and 'id="dlg-spot-notes"' in js)
    check("ux: NO blocking prompt() anywhere in app.js (wave contract: inline errors + modals)",
          "prompt(" not in js,
          f"(found {js.count('prompt(')} occurrence(s))")
    m = re.search(r"function waterFootprint\(w\) \{.*?\n\}", js, re.S)
    wf_fn = m.group(0) if m else ""
    check("map: water footprint is non-interactive (clicks fall through for click-to-add spot)",
          wf_fn.count("interactive: false") >= 2,
          f"(found {wf_fn.count('interactive: false')} in waterFootprint)")
    check("map: water-drop marker passes clicks through in add-mode (applyAddingModeToMarker wired)",
          "function applyAddingModeToMarker" in js
          and js.count("applyAddingModeToMarker()") >= 2
          and "MAP.waterMarker" in js)
    m = re.search(r"function frameOnWater\(.*?\n\}", js, re.S)
    fo_fn = m.group(0) if m else ""
    check("map: frameOnWater zoom is mutable (includeSpots reassigns it — const would throw and stall the spot list)",
          "let zoom" in fo_fn and "const zoom" not in fo_fn)
    # --- no native blocking dialogs ANYWHERE (wave contract) --------------------
    native_dialog_calls = len(re.findall(r"\b(?:alert|confirm|prompt)\s*\(", js))
    check("ui: zero native blocking dialogs (alert/confirm/prompt) in app.js",
          native_dialog_calls == 0, f"(found {native_dialog_calls} call(s))")
    check("ui: two-step armConfirm backs every destructive action",
          "function armConfirm" in js and js.count("armConfirm(") >= 6)

    # --- backend robustness ----------------------------------------------------
    check("robustness: trips user join is guarded (null, not crash) — source",
          'd["user_name"] = u["name"] if u else None' in open(
              os.path.join(repo, "app", "routers", "trips.py")).read())

    # --- security: _fetched_ts stripped from the public weather bundle --------
    st, wb = req("GET", "/api/weather/collins-lake", timeout=120)
    wb = as_dict(wb)
    check("security: /api/weather bundle carries NO underscore-prefixed internals",
          st in (200, 502) and not _has_underscore_key(wb),
          f"(got {st} {str(wb)[:160]})")

    # --- service worker ----------------------------------------------------------
    check("sw: per-family cache cap present (API_FAMILY_CAP + X-Ct-Ts stamping + eviction)",
          sw_st == 200 and "API_FAMILY_CAP = 32" in sw and '"X-Ct-Ts"' in sw
          and "enforceApiCap" in sw and "stamped(" in sw,
          f"(got {sw_st})")
    check("sw: tiles intentionally not cached — documented in the SW header",
          "INTENTIONALLY NOT CACHED" in sw)
    check("map: offline tile limitation documented in the UI chip copy",
          "map tiles need a connection (not cached offline)" in js)

    # --- lunar demotion -------------------------------------------------------------
    check("lunar: demoted to a collapsible 'extra' in BOTH Plan and Weather (still displayed)",
          js.count('<details class="lunar-extra">') >= 2
          and "lunar (extra)" in js and "display-only" in js)

    # --- oversized bodies: drain, then a CLEAN 413 (no broken pipe) ---------------
    st, tr2 = req("POST", "/api/trips",
                  {"user_id": user_id, "water_id": wid, "date": "2026-12-22"})
    tid2 = tr2["id"]
    big = b"\xff\xd8\xff\xe0" + b"x" * (25 * 1024 * 1024)  # 25MB > 2x the 10MB cap
    st, raw, _hdrs = req_multipart(
        f"/api/trips/{tid2}/photos",
        [("file", "huge.jpg", big, "image/jpeg")], timeout=300)
    check("robustness: 25MB photo (>2x cap) -> clean 413 after full drain (no broken pipe)",
          st == 413, f"(got {st} {str(raw)[:120]})")
    req("DELETE", f"/api/trips/{tid2}")

    big_txt = ("species,date,weight,length,location\n"
               + "Bass,2026-11-01,1.0,10,Pond\n" * 80000)  # ~2.2MB > 2MB cap
    st, body = req_raw("POST", "/api/community/fishbrain/import", big_txt,
                       ctype="text/csv", timeout=300)
    check("robustness: ~2.2MB export (>2MB cap) -> 413 (pre-checked, drained, not buffered)",
          st == 413, f"(got {st} {str(body)[:120]})")

    big_ok = ("species,date,weight,length,location\n"
              + "Trout,2026-11-03,0.5,8,Loon Lake\n" * 2500)  # ~67KB, 13 chunks
    st, imp2 = req_raw("POST", "/api/community/fishbrain/import", big_ok,
                       ctype="text/csv", timeout=300)
    check("robustness: 2500-row import (multi-chunk commits) -> 200 with all rows",
          st == 200 and as_dict(imp2).get("imported") == 2500,
          f"(got {st} {str(imp2)[:120]})")
    if st == 200:
        req("DELETE", f"/api/community/fishbrain/import/{as_dict(imp2)['batch_id']}")

    req("DELETE", f"/api/trips/{tid}")

    # --- hermetic (in-process, temp DB): locks, orphans, reconciliation ---------
    run_hardening_hermetic()

    # --- hermetic (in-process): grounded assistant prompt + fail-soft -----------
    run_assistant_hermetic()


def test_assistant(BASE):
    """Grounded assistant (Phase 1 MVP, task t_38d49bbc).

    The smoke instance runs WITHOUT the LLM env (LLM_BASE_URL unset), so
    the HTTP path here exercises the GRACEFUL OFFLINE CONTRACT: 200 +
    status "disabled" + an offline message pointing at the deterministic
    briefing — never a 500, never a hang. The in-process fail-soft paths
    (unreachable endpoint) and the prompt-grounding contract are pinned
    hermetically in run_assistant_hermetic()."""
    # Endpoint present + fail-soft (LLM env unset in the smoke instance)
    st, b = req("POST", "/api/assistant/query", {
        "water_slug": "collins-lake", "date": "2026-12-15",
        "question": "What's the daily bag limit for rainbow trout?"})
    check("assistant: POST /api/assistant/query -> 200 (fail-soft, no 500)",
          st == 200, f"(got {st}: {b!r:.200})")
    if st == 200 and isinstance(b, dict):
        status = b.get("status")
        ans = b.get("answer")
        check("assistant: status is a known state",
              status in ("answered", "disabled", "unavailable"), f"(got {status!r})")
        check("assistant: answer is non-empty text",
              isinstance(ans, str) and ans.strip(), f"(got {ans!r:.120})")
        check("assistant: echoes resolved water_slug",
              b.get("water_slug") == "collins-lake", f"(got {b.get('water_slug')!r})")
        check("assistant: echoes the date", b.get("date") == "2026-12-15",
              f"(got {b.get('date')!r})")
        if status == "disabled":
            check("assistant: disabled message points at the deterministic briefing",
                  "briefing" in ans.lower(), f"(got {ans!r:.200})")
        if status == "answered":
            # Suite run with the LLM env set: grounded prose, sane length.
            check("assistant: answered text is sane length",
                  20 <= len(ans) <= 4000, f"(len {len(ans)})")
    # trip_id context: inherit water + date from the stored trip
    _, waters = req("GET", "/api/waters")
    wid = next((w["id"] for w in (waters or []) if w["slug"] == "collins-lake"), None)
    _, uout = req("POST", "/api/users",
                  {"name": "Asst " + uuid.uuid4().hex[:6]})
    uid = as_dict(uout)["id"]
    _, tout = req("POST", "/api/trips",
                  {"user_id": uid, "water_id": wid, "date": "2026-12-15"})
    tid = as_dict(tout)["id"]
    st2, b2 = req("POST", "/api/assistant/query", {"trip_id": tid, "question": "Is it a GO?"})
    check("assistant: trip_id context -> 200", st2 == 200, f"(got {st2}: {b2!r:.200})")
    if st2 == 200 and isinstance(b2, dict):
        check("assistant: trip context resolves the trip's water",
              b2.get("water_slug") == "collins-lake", f"(got {b2.get('water_slug')!r})")
        check("assistant: trip context inherits the trip's date",
              b2.get("date") == "2026-12-15", f"(got {b2.get('date')!r})")
    req("DELETE", f"/api/trips/{tid}")
    req("DELETE", f"/api/users/{uid}")
    # validation
    st3, _ = req("POST", "/api/assistant/query", {"question": "hi"})
    check("assistant: neither water_slug nor trip_id -> 422", st3 == 422, f"(got {st3})")
    st4, _ = req("POST", "/api/assistant/query",
                 {"water_slug": "no-such-water", "question": "hi"})
    check("assistant: unknown water_slug -> 404", st4 == 404, f"(got {st4})")
    st5, _ = req("POST", "/api/assistant/query",
                 {"water_slug": "collins-lake", "date": "2026-13-45", "question": "hi"})
    check("assistant: impossible date -> 422", st5 == 422, f"(got {st5})")
    st6, _ = req("POST", "/api/assistant/query",
                 {"water_slug": "collins-lake", "question": ""})
    check("assistant: empty question -> 422", st6 == 422, f"(got {st6})")


def run_assistant_hermetic():
    """Grounded assistant (Phase 1 MVP): prompt-grounding contract +
    fail-soft, in-process (no server; the only 'network' is a refused
    connection to 127.0.0.1:9 — instant, deterministic)."""
    import asyncio
    from app import config as cfg
    from app.services import assistant

    FIXTURE_BRIEFING = {
        "water": {"slug": "collins-lake", "name": "Collins Lake", "kind": "lake"},
        "plan": {
            "species": [{"name": "Rainbow Trout", "score": 3}],
            "regs": {"species": [{"name": "Rainbow Trout", "daily_bag": 5,
                                  "season": "year-round"}],
                     "special_regs": [],
                     "booklet": "CDFW 2026 Freshwater Sport Fishing Regulations booklet"},
            "regs_meta": {"regs_as_of": "2026-07-10", "regs_stale": False,
                          "regs_warning": None},
            "kayak": {"allowed": True, "level": "ok", "reason": "calm lake"},
            "reminders": [],
        },
        "conditions": {"date": "2026-12-15",
                       "weather": {"source": "open_meteo", "horizon": "forecast"}},
        "gear": {"base": [], "conditional": []},
        "verdict": {"level": "GO", "line": "GO — good conditions", "signals": {}},
    }

    # --- prompt assembly: grounded + guardrailed (pure function) -------------
    msgs = assistant.assemble_messages(
        "What's the trout limit?",
        water_name="Collins Lake", water_slug="collins-lake",
        date_str="2026-12-15", target_species=None,
        briefing=FIXTURE_BRIEFING)
    check("assistant: prompt is a system+user pair",
          len(msgs) == 2 and msgs[0]["role"] == "system" and msgs[1]["role"] == "user",
          f"(roles {[m['role'] for m in msgs]})")
    sysp, userp = msgs[0]["content"], msgs[1]["content"]
    check("assistant: system prompt forces the anti-hallucination line",
          "I don't have that in my data" in sysp)
    check("assistant: system prompt protects the deterministic verdict",
          "verdict" in sysp.lower() and "never" in sysp.lower())
    check("assistant: system prompt labels heuristics", "heuristic" in sysp.lower())
    check("assistant: system prompt propagates staleness", "staleness" in sysp.lower())
    check("assistant: user prompt carries the question", "What's the trout limit?" in userp)
    check("assistant: user prompt carries the verdict line", "GO — good conditions" in userp)
    check("assistant: user prompt carries the regs as-of date", "2026-07-10" in userp)
    check("assistant: user prompt carries the regs value", "Rainbow Trout" in userp)

    # --- fail-soft: unconfigured -> disabled (no crash, no network) ----------
    old = (cfg.LLM_BASE_URL, cfg.LLM_MODEL, cfg.LLM_TIMEOUT)
    try:
        cfg.LLM_BASE_URL = ""
        cfg.LLM_MODEL = ""
        r = asyncio.run(assistant.answer(
            water_row={"slug": "collins-lake", "name": "Collins Lake"},
            date_str="2026-12-15", question="hi",
            briefing_override=FIXTURE_BRIEFING))
        check("assistant: unconfigured -> status 'disabled', no crash",
              r["status"] == "disabled", f"(got {r!r})")
        check("assistant: disabled answer points at the deterministic briefing",
              "briefing" in r["answer"].lower(), f"(got {r['answer']!r})")

        # --- fail-soft: unreachable endpoint -> unavailable ------------------
        cfg.LLM_BASE_URL = "http://127.0.0.1:9"  # discard port: instant refuse
        cfg.LLM_MODEL = "probe"
        cfg.LLM_TIMEOUT = 5
        r2 = asyncio.run(assistant.answer(
            water_row={"slug": "collins-lake", "name": "Collins Lake"},
            date_str="2026-12-15", question="hi",
            briefing_override=FIXTURE_BRIEFING))
        check("assistant: unreachable LLM -> status 'unavailable', no crash",
              r2["status"] == "unavailable", f"(got {r2!r})")
        check("assistant: unavailable answer is honest, not silent",
              isinstance(r2["answer"], str) and r2["answer"].strip()
              and "offline" in r2["answer"].lower(), f"(got {r2['answer']!r})")
    finally:
        cfg.LLM_BASE_URL, cfg.LLM_MODEL, cfg.LLM_TIMEOUT = old

    # --- zero new Python deps (hard constraint 1) -----------------------------
    req_txt = open(os.path.join(_REPO_ROOT, "requirements.txt"),
                   encoding="utf-8").read()
    pkgs = {ln.split(">")[0].split("<")[0].split("=")[0].split(";")[0].strip().lower()
            for ln in req_txt.splitlines()
            if ln.strip() and not ln.strip().startswith("#")}
    check("assistant: no new Python deps (requirements.txt set unchanged)",
          pkgs == {"fastapi", "uvicorn", "httpx"}, f"(got {sorted(pkgs)})")


def test_gate_review_r1(base, user_id):
    """FINAL GATE REVIEW R1 — regression checks for the fixed defects.

    One check per finding in /home/ksutton/.hermes/ct-assets/
    extensive-review-findings.md (R1-H*/R1-MED). All must stay green.
    """
    # --- H1: deeply nested JSON import -> typed 400, never 500 ------------
    deep = "[" * 2000 + "]" * 2000  # exceeds the interpreter recursion limit
    st, body = req_raw("POST", "/api/community/fishbrain/import", deep,
                       ctype="application/json")
    check("R1-H1: deeply nested JSON import -> 400 (not 500)", st == 400,
          f"(got {st} {str(body)[:120]!r})")

    # --- H2: out-of-64-bit catch_id -> typed 400/404, never 500 -----------
    st, waters = req("GET", "/api/waters")
    collins = next(w for w in waters if w["slug"] == "collins-lake")
    st, trip = req("POST", "/api/trips", {
        "user_id": user_id, "water_id": collins["id"], "date": "2026-09-15",
        "notes": "R1-H2 throwaway trip", "status": "completed"})
    tid = trip["id"]
    st, raw, _ = req_multipart(
        f"/api/trips/{tid}/photos",
        [("file", "x.png", make_png(), "image/png")],
        fields={"catch_id": str(10 ** 30)})
    check("R1-H2: catch_id=10**30 -> 400/404 (not 500)", st in (400, 404),
          f"(got {st} {raw[:120]!r})")

    # --- H3: USGS units sane on the live Sacramento reading ---------------
    st, cond = req("GET", "/api/conditions/sacramento-river-westport")
    u = as_dict(cond).get("usgs") or {}
    if u.get("status") in ("live", "stale"):
        fc, sf = u.get("flow_cfs"), u.get("stage_ft")
        check("R1-H3: flow_cfs is real discharge magnitude (100..200000 cfs)",
              fc is None or 100 <= fc <= 200000, f"(got {fc!r})")
        check("R1-H3: stage_ft is gage-height magnitude (1..1000 ft)",
              sf is None or 1 <= sf <= 1000, f"(got {sf!r})")

    # --- H5: sw.js shell cache restricted to the SPA root -----------------
    st, sw, _ = req_bin("/static/sw.js")
    check("R1-H5: sw.js gates shell caching on pathname '/'",
          st == 200 and b'pathname === "/"' in sw, f"(got {st})")

    # --- H6: escAttr exists and is used in attribute positions ------------
    st, appjs, _ = req_bin("/static/app.js")
    js = appjs.decode(errors="replace")
    check("R1-H6: escAttr() defined in served app.js",
          st == 200 and "function escAttr(" in js, f"(got {st})")
    check("R1-H6: gear rows interpolate value= via escAttr",
          'value="${escAttr(r.name)}"' in js and 'value="${esc(r.name)}"' not in js)

    # --- MED regressions (served-asset contract checks) --------------------
    check("R1-MED(A1): weather water select reloads on change",
          '#wf-water").addEventListener("change"' in js)
    check("R1-MED(A2): chat has AbortController + Retry",
          "AbortController" in js and "chat-retry" in js)
    check("R1-MED(B2): zoom formulas use cos(lat) in the numerator",
          "(156543.03 * Math.cos(cy)) / mppMin" in js
          and "(156543.03 * 0.5 * minPx * Math.cos(phi)) / dM" in js)
    check("R1-MED(B3): tabs set aria-current", 'setAttribute("aria-current"' in js)
    check("R1-MED(B4): trapFocus defined and wired",
          "function trapFocus(" in js and "const releaseTrap = trapFocus(dlg);" in js)
    check("R1-MED(B5): keyboard spot placement (Enter at view center)",
          "dropSpotAt" in js and "tabIndex = on ? 0 : -1" in js)
    ow = js[js.index("function openMapForWater"):][:600]
    check("R1-MED(B1): openMapForWater populates the lazy select first",
          "fillSelect(\"#mp-water\"" in ow)

    st, html, _ = req_bin("/")
    page = html.decode(errors="replace")
    check("R1-MED(A3): chat input has an aria-label",
          'aria-label="Ask the assistant' in page)
    check("R1-LOW: apple-mobile-web-app-capable meta present",
          'name="apple-mobile-web-app-capable"' in page)
    check("R1-LOW: net-banner announces via role=status",
          'id="net-banner" class="net-banner" role="status"' in page)

    # --- MED-C1: trip string fields are bounded ----------------------------
    st, body = req("POST", "/api/trips", {
        "user_id": user_id, "water_id": collins["id"], "date": "2026-12-01",
        "notes": "x" * 3000})
    check("R1-MED(C1): trip notes > 2000 chars -> 422", st == 422,
          f"(got {st} {str(body)[:120]!r})")

    # --- MED-D1: FishBrain species variants + species_missing --------------
    st, body = req_raw("POST", "/api/community/fishbrain/import",
                       "species,date\nTrout,2026-01-01\n")
    b = as_dict(body)
    check("R1-MED(D1): import response carries species_missing",
          st == 200 and b.get("species_missing") == 0, f"(got {st} {str(body)[:160]!r})")
    st, body = req_raw("POST", "/api/community/fishbrain/import",
                       "caught,date\nBass,2026-01-02\n")
    b = as_dict(body)
    rows = b.get("rows") if isinstance(b.get("rows"), list) else []
    check("R1-MED(D1): 'caught' column recognized as species",
          st == 200 and rows and rows[0].get("species") == "Bass",
          f"(got {st} {str(body)[:160]!r})")

    # --- MED-E1: stage-role gauges never surface storage volumes -----------
    st, wx = req("GET", "/api/weather/new-bullards-bar")
    gauges = (as_dict(wx).get("usgs") or {}).get("gauges") or []
    bad = [g for g in gauges if g.get("role") == "stage" and g.get("unit") == "acre-ft"]
    check("R1-MED(E1): no stage-role gauge reports acre-ft units",
          st == 200 and not bad, f"(bad={bad!r:.160})")


def main():
    print(f"Chasing Tail(s) smoke test -> {BASE}")

    # 0. lunar: almanac vectors via direct import (no server needed).
    # Published UTC instants (timeanddate.com, nightskytoday.com, earthsky.org,
    # 13cal.net all agree):
    #   new moon  2026-11-09 07:02 UTC
    #   full moon 2026-11-24 14:53 UTC  (Beaver Moon)
    #   new moon  2026-12-09 00:52 UTC
    # The mean-lunation model must land each within +/-1 day; checked via
    # phase name + illumination at noon UTC of the almanac date.
    v_nm = moon_phase(date(2026, 11, 9))
    check("lunar: almanac new moon 2026-11-09 07:02 UTC -> 'new moon', illum <= 10%",
          v_nm["phase"] == "new moon" and v_nm["illumination_pct"] <= 10, f"(got {v_nm})")
    v_fm = moon_phase(date(2026, 11, 24))
    check("lunar: almanac full moon 2026-11-24 14:53 UTC -> 'full moon', illum >= 90%",
          v_fm["phase"] == "full moon" and v_fm["illumination_pct"] >= 90, f"(got {v_fm})")
    v_nm2 = moon_phase(date(2026, 12, 9))
    check("lunar: almanac new moon 2026-12-09 00:52 UTC -> 'new moon', illum <= 10%",
          v_nm2["phase"] == "new moon" and v_nm2["illumination_pct"] <= 10, f"(got {v_nm2})")

    # 0b. live conditions: hermetic (no network) — IV parsing, forced-outage
    # degradation, pressure trend, alert derivation + dedupe signatures.
    run_conditions_hermetic()
    run_gear_rules_hermetic()
    run_engine_logic_hermetic()

    # 1. healthz
    st, body = req("GET", "/healthz")
    check("GET /healthz -> 200", st == 200 and isinstance(body, dict) and body.get("ok") is True,
          f"(got {st} {body!r:.120})")

    # 2. second user
    uname = f"smoke-{int(time.time())}"
    st, body = req("POST", "/api/users", {"name": uname, "email": None})
    check("create second user -> 201", st == 201 and body.get("name") == uname, f"(got {st} {body!r:.120})")
    user_id = body.get("id")

    # 3. waters seeded
    st, waters = req("GET", "/api/waters")
    slugs = {w["slug"] for w in waters} if st == 200 else set()
    check("four waters seeded", st == 200 and {"collins-lake", "new-bullards-bar", "loon-lake",
                                               "sacramento-river-westport"} <= slugs, f"(slugs={sorted(slugs)})")
    collins = next(w for w in waters if w["slug"] == "collins-lake")

    # 4. trip CRUD
    st, trip = req("POST", "/api/trips", {
        "user_id": user_id, "water_id": collins["id"], "date": "2026-12-19",
        "target_species": "rainbow trout", "notes": "smoke test trip", "status": "planned",
    })
    check("create trip -> 201", st == 201 and trip.get("water_name", "").startswith("Collins Lake"), f"(got {st} {trip!r:.120})")
    trip_id = trip.get("id")
    check("create trip response includes water_slug",
          st == 201 and as_dict(trip).get("water_slug") == "collins-lake", f"(got {as_dict(trip).get('water_slug')!r})")

    st, trips = req("GET", f"/api/trips?user_id={user_id}")
    trip_rows = trips if isinstance(trips, list) else []
    listed = next((t for t in trip_rows if t["id"] == trip_id), {})
    check("list trips contains new trip", st == 200 and any(t["id"] == trip_id for t in trip_rows))
    check("list trip response includes water_slug",
          st == 200 and listed.get("water_slug") == "collins-lake", f"(got {listed.get('water_slug')!r})")

    st, trip = req("PATCH", f"/api/trips/{trip_id}", {"status": "completed", "notes": "edited"})
    check("update trip -> 200", st == 200 and trip.get("status") == "completed" and trip.get("notes") == "edited",
          f"(got {st} {trip!r:.120})")
    check("updated trip response still carries water_slug",
          st == 200 and as_dict(trip).get("water_slug") == "collins-lake", f"(got {as_dict(trip).get('water_slug')!r})")

    # inline plan panel data source: recommend with the trip's own water_slug+date
    st, plan_inline = req("GET", f"/api/recommend?water_slug={as_dict(trip).get('water_slug')}&date={as_dict(trip).get('date')}&live_weather=false")
    sugg_inline = as_dict(plan_inline).get("suggestions", []) if st == 200 else []
    check("inline plan: recommend with trip water_slug+date -> 200 with suggestions",
          st == 200 and len(sugg_inline) >= 1
          and sugg_inline[0].get("species") and sugg_inline[0].get("score") is not None,
          f"(got {st} top={sugg_inline[0].get('species') if sugg_inline else None})")

    # 5. catch CRUD
    st, catch = req("POST", "/api/catches", {
        "trip_id": trip_id, "species": "rainbow trout", "count": 3,
        "lure_or_method": "Panther Martin #3", "spot": "north bay",
    })
    check("create catch -> 201", st == 201 and catch.get("species") == "rainbow trout", f"(got {st} {catch!r:.120})")
    catch_id = catch.get("id")

    st, catches = req("GET", f"/api/catches?trip_id={trip_id}")
    check("list catches contains new catch", st == 200 and any(c["id"] == catch_id for c in catches))

    st, catch = req("PATCH", f"/api/catches/{catch_id}", {"count": 5, "notes": "big one!"})
    check("update catch -> 200", st == 200 and catch.get("count") == 5, f"(got {st} {catch!r:.120})")

    # 6. live NWS weather for Collins Lake
    st, wx = req("GET", "/api/weather/collins-lake")
    nws = as_dict(wx).get("nws", {}) if st == 200 else {}
    periods = nws.get("periods", [])
    check("weather: live NWS data for Collins Lake",
          st == 200 and nws.get("office") and len(periods) > 4
          and periods[0].get("shortForecast") and not nws.get("stale"),
          f"(st={st} office={nws.get('office')} periods={len(periods)} stale={nws.get('stale')} err={nws.get('error')})")
    if periods:
        print(f"      NWS sample: {periods[0]['name']} {periods[0]['temperature']}{periods[0].get('tempUnit', '')} {periods[0]['shortForecast']}")
    om = as_dict(wx).get("open_meteo", {})
    check("weather: Open-Meteo hourly present", st == 200 and len(om.get("hourly", {}).get("time", [])) >= 24)

    # Imperial units at the source + sunrise/sunset exposure (regression:
    # °C values cluster 0–25, °F for CA winter sits roughly 30–75).
    om_daily = om.get("daily", {}) if isinstance(om, dict) else {}
    sr, ss = om_daily.get("sunrise"), om_daily.get("sunset")
    iso_like = lambda v: isinstance(v, str) and len(v) >= 16 and v[4] == "-" and "T" in v
    check("weather: Open-Meteo daily.sunrise/sunset present (ISO local)",
          st == 200 and isinstance(sr, list) and len(sr) >= 1 and iso_like(sr[0])
          and isinstance(ss, list) and len(ss) >= 1 and iso_like(ss[0]),
          f"(sunrise={sr!r:.60} sunset={ss!r:.60})")
    om_temps = [t for t in (om.get("hourly", {}).get("temperature_2m") or [])
                if isinstance(t, (int, float))]
    check("weather: Open-Meteo hourly temps in °F plausibility range (0–120, CA winter)",
          st == 200 and len(om_temps) >= 24
          and all(0 <= t <= 120 for t in om_temps),
          f"(n={len(om_temps)} min={min(om_temps) if om_temps else None} "
          f"max={max(om_temps) if om_temps else None})")
    # Lunar: computed locally (no external API) — same date basis as the
    # rest of the bundle; renders on the Weather tab for every water.
    VALID_PHASES = {"new moon", "waxing crescent", "first quarter", "waxing gibbous",
                    "full moon", "waning gibbous", "last quarter", "waning crescent"}
    lu = as_dict(wx).get("lunar")
    check("weather: lunar object present (valid phase, illumination 0–100, day countdowns)",
          st == 200 and isinstance(lu, dict) and lu.get("phase") in VALID_PHASES
          and isinstance(lu.get("illumination_pct"), (int, float))
          and 0 <= lu["illumination_pct"] <= 100
          and isinstance(lu.get("next_new_moon_in_days"), int) and lu["next_new_moon_in_days"] >= 0
          and isinstance(lu.get("next_full_moon_in_days"), int) and lu["next_full_moon_in_days"] >= 0,
          f"(lunar={lu!r})")
    if isinstance(lu, dict):
        print(f"      lunar (Collins Lake): {lu}")
    usgs = as_dict(wx).get("usgs")
    print(f"      USGS (Collins Lake): {usgs!r:.160}")

    # NBB gauges (best-effort: USGS has been flaky; the bundle must always
    # contain the correct station IDs, whatever their live status is)
    st, wx2 = req("GET", "/api/weather/new-bullards-bar")
    usgs2 = as_dict(wx2).get("usgs") if st == 200 else None
    sites2 = {g.get("site") for g in (usgs2 or {}).get("gauges", [])} if isinstance(usgs2, dict) else set()
    check("weather: NBB USGS bundle has correct station IDs (11413515 stage, 11413520 outflow)",
          st == 200 and {"11413515", "11413520"} <= sites2,
          f"(sites={sorted(sites2)})")
    for g in (usgs2 or {}).get("gauges", []):
        print(f"      NBB gauge {g.get('site')}: value={g.get('value')} {g.get('unit')} status={g.get('status')} as_of={g.get('as_of')}")

    # Sacramento River gauges (Red Bluff primary + Yolo Bypass pair)
    st, wx3 = req("GET", "/api/weather/sacramento-river-westport")
    usgs3 = as_dict(wx3).get("usgs") if st == 200 else None
    sites3 = {g.get("site") for g in (usgs3 or {}).get("gauges", [])} if isinstance(usgs3, dict) else set()
    check("weather: Sacramento USGS bundle has correct station IDs (11377100, 11453000, 11453120)",
          st == 200 and {"11377100", "11453000", "11453120"} <= sites3,
          f"(sites={sorted(sites3)})")
    for g in (usgs3 or {}).get("gauges", []):
        print(f"      Sac gauge {g.get('site')}: value={g.get('value')} {g.get('unit')} status={g.get('status')} as_of={g.get('as_of')}")

    # Collins Lake: no gauge on the lake — nearest regional indicator 11413520
    usgs_c = as_dict(wx).get("usgs")
    gc = (usgs_c or {}).get("gauges", []) if isinstance(usgs_c, dict) else []
    check("weather: Collins USGS bundle uses regional-indicator gauge 11413520 (labeled)",
          st == 200 and {g.get("site") for g in gc} == {"11413520"}
          and any("regional indicator" in (g.get("label") or g.get("spec_note") or "").lower() for g in gc),
          f"(gauges={[(g.get('site'), g.get('label')) for g in gc]})")

    # Loon Lake: no public gauge — bundle explains why
    st, wx4 = req("GET", "/api/weather/loon-lake")
    usgs4 = as_dict(wx4).get("usgs") if st == 200 else None
    check("weather: Loon USGS layer explains no public gauge",
          st == 200 and isinstance(usgs4, dict) and not usgs4.get("gauges")
          and "no public" in (usgs4.get("note") or "").lower(),
          f"(got {usgs4!r:.160})")
    lu4 = as_dict(wx4).get("lunar")
    check("weather: lunar present for a second water (Loon Lake)",
          st == 200 and isinstance(lu4, dict) and lu4.get("phase") in VALID_PHASES
          and isinstance(lu4.get("illumination_pct"), (int, float)) and 0 <= lu4["illumination_pct"] <= 100,
          f"(lunar={lu4!r})")

    # ---- dossier integration: regs seeds vs dossier §4 ----
    def reg_entry(plan, species_prefix):
        regs = (plan.get("regs") or {}) if isinstance(plan, dict) else {}
        for r in regs.get("species", []):
            if r["species"].lower().startswith(species_prefix):
                return r
        return None

    st, pc = req("GET", "/api/recommend?water_slug=collins-lake&date=2026-12-15&live_weather=false")
    tr = reg_entry(pc, "inland trout") if st == 200 else None
    bb = reg_entry(pc, "black bass") if st == 200 else None
    check("regs: Collins trout 5/day, 10 possession, no size limit, all year",
          st == 200 and tr and tr["daily_bag"] == 5 and tr["possession"] == 10
          and tr["size_limit"] == "none" and tr["season"] == "all year",
          f"(got {tr})")
    check("regs: Collins bass 12-in min, 5/day, all year",
          st == 200 and bb and bb["daily_bag"] == 5 and "12 in" in (bb["size_limit"] or ""),
          f"(got {bb})")
    check("regs: Collins no special regs",
          st == 200 and "none for collins lake" in ((pc.get("regs") or {}).get("special_regs") or "").lower())
    stk = as_dict(pc).get("stocking") or {}
    check("stocking: Collins private weekly 1,000–2,000 lb + 'near a stocking weekend' advice",
          any("1,000–2,000 lb" in p["detail"] for p in stk.get("programs", []))
          and "stocking weekend" in (stk.get("advice") or "").lower(),
          f"(got {stk!r:.200})")

    st, pn = req("GET", "/api/recommend?water_slug=new-bullards-bar&date=2026-12-15&live_weather=false")
    kk = reg_entry(pn, "kokanee") if st == 200 else None
    sp = reg_entry(pn, "black bass") if st == 200 else None
    check("regs: NBB kokanee EXCEPTION 10/day, 20 possession, all year (§5.41)",
          st == 200 and kk and kk["daily_bag"] == 10 and kk["possession"] == 20
          and kk["season"] == "all year" and "exception" in (kk["authority"] or "").lower(),
          f"(got {kk})")
    check("regs: NBB spotted bass 12-in min, 5/day, all year",
          st == 200 and sp and sp["daily_bag"] == 5 and "12 in" in (sp["size_limit"] or ""),
          f"(got {sp})")
    wt = as_dict(pn).get("winter_targeting") or {}
    check("targeting: NBB winter focus = trophy spotted bass (world records Jan/Feb)",
          st == 200 and "spotted bass" in wt.get("focus", "").lower() and "record" in wt.get("why", "").lower(),
          f"(got {wt!r:.200})")

    st, pl = req("GET", "/api/recommend?water_slug=loon-lake&date=2026-12-15&live_weather=false")
    lt = reg_entry(pl, "inland trout") if st == 200 else None
    lb = reg_entry(pl, "black bass") if st == 200 else None
    check("regs: Loon trout 5/day, 10 possession, no size limit + bass 12-in min, 5/day",
          st == 200 and lt and lt["daily_bag"] == 5 and lt["possession"] == 10
          and lb and lb["daily_bag"] == 5 and "12 in" in (lb["size_limit"] or ""),
          f"(trout={lt} bass={lb})")
    lstk = as_dict(pl).get("stocking") or {}
    check("stocking: Loon — NO CDFW plants in past 13 months (no biweekly claim)",
          st == 200 and "13 months" in (lstk.get("advice") or "")
          and not any("bi-weekly" in p["detail"] for p in lstk.get("programs", [])),
          f"(got {lstk!r:.200})")
    kay = as_dict(pl).get("kayak") or {}
    reminds = as_dict(pl).get("reminders") or []
    check("loon: NO KAYAK flag + road-status reminder (fs.usda.gov/r05/eldorado/alerts)",
          st == 200 and kay.get("flag") == "NO KAYAK" and kay.get("level") == "no"
          and any("fs.usda.gov/r05/eldorado/alerts" in r for r in reminds)
          and "ice house rd" in kay.get("reason", "").lower(),
          f"(kayak={kay} reminders={reminds!r:.200})")
    # Winter-focus fix (task t_2da2286a): Loon's ranking is no longer
    # inverted — residual rainbow trout leads kokanee in December.
    lsugg = as_dict(pl).get("suggestions", []) if st == 200 else []
    check("Loon Dec: residual rainbow trout ranks FIRST (winter focus no longer dead)",
          st == 200 and lsugg and lsugg[0].get("species") == "rainbow trout"
          and lsugg[0].get("winter_focus") is True,
          f"(top={lsugg[0] if lsugg else None!r:.160})")

    # ---- mid-December Sacramento: chinook must be the top recommendation ----
    st, ps = req("GET", "/api/recommend?water_slug=sacramento-river-westport&date=2026-12-15&live_weather=false")
    sugg = as_dict(ps).get("suggestions", []) if st == 200 else []
    top = sugg[0] if sugg else {}
    check("mid-Dec Sacramento: top suggestion = chinook salmon with 2/day, 4 possession",
          st == 200 and top.get("species") == "chinook salmon"
          and "2/day" in (top.get("limits") or "") and "4 possession" in (top.get("limits") or ""),
          f"(top={top.get('species')} limits={top.get('limits')})")
    ch = reg_entry(ps, "chinook salmon") if st == 200 else None
    check("regs: Sac chinook SPLIT season Aug 1–Oct 31 AND Nov 1–Dec 31, 2/day, 4 possession",
          st == 200 and ch and ch["daily_bag"] == 2 and ch["possession"] == 4
          and "aug 1" in (ch["season"] or "").lower()
          and "oct 31" in (ch["season"] or "").lower()
          and "nov 1" in (ch["season"] or "").lower() and "dec 31" in (ch["season"] or "").lower(),
          f"(got {ch})")
    hs = reg_entry(ps, "hatchery steelhead") if st == 200 else None
    check("regs: Sac hatchery steelhead all year, clipped-fin only + FG 682 card",
          st == 200 and hs and "clipped" in (hs.get("conditions") or "").lower()
          and "FG 682" in (hs.get("conditions") or "")
          and (hs.get("season") or "") == "all year",
          f"(got {hs})")
    # Keswick closure (task t_2da2286a): REAL but UPSTREAM of the reach —
    # no longer a species row of the Red Bluff→Colusa reach; represented as
    # an upstream-reach note in special_regs.
    sac_regs_block = as_dict(as_dict(ps).get("regs"))
    kes_rows = [r for r in (sac_regs_block.get("species") or [])
                if "keswick" in (r.get("species") or "").lower()]
    check("regs: Keswick closure no longer a row of the reach's species list",
          st == 200 and kes_rows == [], f"(got {kes_rows!r})")
    check("regs: Keswick→650 ft CLOSED all year appears as upstream-reach note",
          st == 200 and "keswick" in (sac_regs_block.get("special_regs") or "").lower()
          and "upstream" in (sac_regs_block.get("special_regs") or "").lower()
          and "closed" in (sac_regs_block.get("special_regs") or "").lower(),
          f"(got {sac_regs_block.get('special_regs')!r:.200})")
    stu = reg_entry(ps, "sturgeon") if st == 200 else None
    check("regs: Sac sturgeon season windows (Oct 1–Jun 30 downstream / Oct 1–Dec 31 upstream) + C&R + report card",
          st == 200 and stu
          and "oct 1 – jun 30" in (stu.get("season") or "").lower()
          and "oct 1 – dec 31" in (stu.get("season") or "").lower()
          and "tributaries closed" in (stu.get("season") or "").lower()
          and "catch & release" in (stu.get("conditions") or "").lower()
          and "report card" in (stu.get("conditions") or "").lower()
          and stu["daily_bag"] == 0,
          f"(got {stu})")

    # ---- input validation: bad date -> 422 ----
    st, _bad = req("GET", "/api/recommend?water_slug=collins-lake&date=2026-13-45&live_weather=false")
    check("validation: ?date=2026-13-45 -> 422", st == 422, f"(got {st})")
    st, _bad = req("GET", "/api/recommend?water_slug=collins-lake&date=bogus&live_weather=false")
    check("validation: ?date=bogus -> 422", st == 422, f"(got {st})")

    # ---- waters endpoint exposes gauge configs ----
    st, waters2 = req("GET", "/api/waters")
    by_slug = {w["slug"]: w for w in (waters2 or [])} if st == 200 else {}

    def gauge_sites(w):
        out = []
        for g in (w or {}).get("gauges") or []:
            out.append(g.get("site") if isinstance(g, dict) else str(g))
        return out

    gauge_summary = ", ".join(f"{k}: {gauge_sites(v)}" for k, v in by_slug.items())
    check("waters: gauge configs exposed (nbb=2, sac=3, collins=1 indicator, loon=0)",
          st == 200
          and sorted(gauge_sites(by_slug.get("new-bullards-bar"))) == ["11413515", "11413520"]
          and sorted(gauge_sites(by_slug.get("sacramento-river-westport"))) == ["11377100", "11453000", "11453120"]
          and gauge_sites(by_slug.get("collins-lake")) == ["11413520"]
          and gauge_sites(by_slug.get("loon-lake")) == [],
          f"(got {{{gauge_summary}}}")
    # Data correction (task t_2da2286a): NBB access = NE of Marysville
    # (~27 mi straight-line), not the old "~12 mi S".
    nbb_api = as_dict(by_slug.get("new-bullards-bar"))
    check("data: NBB location = NE of Marysville (~27 mi) per verified sheet",
          st == 200 and "ne of marysville" in (nbb_api.get("location") or "").lower()
          and "12 mi" not in (nbb_api.get("location") or "").lower(),
          f"(got {nbb_api.get('location')!r})")
    col_api = as_dict(by_slug.get("collins-lake"))
    check("data: Collins notes cite Dry Creek (alias French Dry Creek retained)",
          st == 200 and "dry creek" in (col_api.get("notes") or "").lower()
          and "french dry creek" in (col_api.get("notes") or "").lower(),
          f"(got {(col_api.get('notes') or '')!r:.160})")

    # ---- waters endpoint exposes map footprint (task t_3e3437bb) ----
    # Lakes carry radius_km (positive float); the river reach carries an
    # extent {a, b endpoints + width_km} instead. The frontend draws a
    # translucent footprint from these — assert the fields are present and
    # shaped so the Map tab can't silently regress to a point-only view.
    def _num(v):
        try:
            return float(v)
        except (TypeError, ValueError):
            return None

    radii = {k: _num(v.get("radius_km")) for k, v in by_slug.items()}
    check("waters: radius_km present + positive for the three lakes",
          st == 200
          and all(radii.get(s) and radii[s] > 0 for s in ("collins-lake", "new-bullards-bar", "loon-lake")),
          f"(radii={radii})")
    sac_ext = by_slug.get("sacramento-river-westport", {}).get("extent")
    ok_extent = (
        isinstance(sac_ext, dict)
        and isinstance(sac_ext.get("a"), list) and len(sac_ext["a"]) == 2
        and isinstance(sac_ext.get("b"), list) and len(sac_ext["b"]) == 2
        and _num(sac_ext.get("width_km")) is not None and _num(sac_ext.get("width_km")) > 0
    )
    check("waters: river reach exposes extent {a, b, width_km}",
          st == 200 and ok_extent, f"(extent={sac_ext!r})")
    # The river reach also carries extent.path — the OSM river line between
    # the two legal endpoints (task t_3e3437bb). The frontend renders it as a
    # ribbon that hugs the water; assert it's a sane list of [lat, lon] pairs
    # so the Map tab can't regress to a point-only view.
    sac_path = (sac_ext or {}).get("path") if isinstance(sac_ext, dict) else None
    ok_path = (
        isinstance(sac_path, list)
        and len(sac_path) >= 10
        and all(isinstance(p, list) and len(p) == 2
                and all(isinstance(v, (int, float)) for v in p) for p in sac_path)
    )
    check("waters: river reach exposes extent.path (OSM river line, >=10 pts)",
          st == 200 and ok_path, f"(path len={len(sac_path) if isinstance(sac_path, list) else sac_ext!r})")

    # ---- map-fix (task t_07820315): markers land on the ACTUAL water bodies ----
    # Collins on Virginia Ranch Reservoir (Yuba Co. — old seed sat ~25 km NW in
    # Sierra Co.); Loon on Loon Lake (old seed sat on Union Valley Reservoir,
    # ~13 km SW); Sacramento ribbon spans the FULL Red Bluff→Colusa named
    # reach (old extent stopped ~75 km short of Colusa).
    def _in_range(v, lo, hi):
        v = _num(v)
        return v is not None and lo <= v <= hi

    c = by_slug.get("collins-lake", {})
    check("map-fix: Collins on Virginia Ranch Reservoir (Yuba Co.)",
          st == 200 and _in_range(c.get("lat"), 39.30, 39.40)
          and _in_range(c.get("lon"), -121.40, -121.25),
          f"(lat={c.get('lat')} lon={c.get('lon')})")
    ln = by_slug.get("loon-lake", {})
    check("map-fix: Loon on Loon Lake (NOT Union Valley Reservoir)",
          st == 200 and _in_range(ln.get("lat"), 38.9898, 39.0098)
          and _in_range(ln.get("lon"), -120.3162, -120.2962),
          f"(lat={ln.get('lat')} lon={ln.get('lon')})")
    check("map-fix: Sacramento ribbon spans Red Bluff→Colusa",
          st == 200 and ok_extent
          and _in_range(sac_ext["a"][0], 40.10, 40.30)
          and _in_range(sac_ext["b"][0], 39.10, 39.30)
          and _num(sac_ext["a"][0]) > _num(sac_ext["b"][0]),
          f"(a={sac_ext.get('a') if isinstance(sac_ext, dict) else None} "
          f"b={sac_ext.get('b') if isinstance(sac_ext, dict) else None})")

    # 8. chat stub disabled

    # 7. kayak gate
    st, plan = req("GET", "/api/recommend?water_slug=loon-lake&live_weather=false")
    check("kayak gate: Loon Lake = NO KAYAK",
          st == 200 and plan.get("kayak", {}).get("level") == "no"
          and plan.get("kayak", {}).get("flag") == "NO KAYAK",
          f"(got {st} {plan.get('kayak') if st == 200 else '!'}!)")

    st, plan = req("GET", "/api/recommend?water_slug=collins-lake&live_weather=false&species=rainbow%20trout")
    sugg = plan.get("suggestions", []) if st == 200 else []
    check("recommend: target species ranked first",
          st == 200 and sugg and sugg[0]["species"] == "rainbow trout" and sugg[0]["lures"],
          f"(got {st} top={sugg[0]['species'] if sugg else None})")

    # 8. chat stub disabled
    st, chat = req("POST", "/api/chat", {"message": "hello"})
    check("chat stub: disabled notice when endpoint unset",
          st == 200 and chat.get("enabled") is False and "disabled" in chat.get("reply", "").lower(),
          f"(got {st} {chat!r:.120})")

    # ---- gear: DB-backed, editable (state restored before cleanup) ----
    st, orig_gear = req("GET", "/api/gear")
    check("gear: GET returns default shape (rods/reels/lures/extras)",
          st == 200 and isinstance(orig_gear, dict)
          and all(isinstance(orig_gear.get(k), list) for k in ("rods", "reels", "lures", "extras")),
          f"(got {st} {orig_gear!r:.120})")

    mod = json.loads(json.dumps(orig_gear))  # deep copy
    mod["rods"][0]["name"] = "Smoke Rod X"
    st, saved = req("PUT", "/api/gear", mod)
    check("gear: PUT modified payload -> 200 (echoes saved)",
          st == 200 and isinstance(saved, dict) and saved.get("rods", [{}])[0].get("name") == "Smoke Rod X",
          f"(got {st} {saved!r:.120})")
    st, g2 = req("GET", "/api/gear")
    check("gear: GET reflects the change", st == 200 and g2.get("rods", [{}])[0].get("name") == "Smoke Rod X",
          f"(got {st} {g2!r:.120})")

    bad = json.loads(json.dumps(mod))
    bad["rods"][0]["name"] = "x" * 101  # over the 100-char limit
    st, _ = req("PUT", "/api/gear", bad)
    check("gear: PUT oversize rod name -> 422", st == 422, f"(got {st})")
    st, _ = req("PUT", "/api/gear", {"rods": "not-a-list", "reels": [], "lures": [], "extras": []})
    check("gear: PUT bad shape -> 422", st == 422, f"(got {st})")
    st, _ = req("PUT", "/api/gear", {**mod, "bogus_top_level_key": 1})
    check("gear: PUT unknown top-level key -> 422", st == 422, f"(got {st})")
    st, g3 = req("GET", "/api/gear")
    check("gear: rejected PUTs leave state intact", st == 200 and g3.get("rods", [{}])[0].get("name") == "Smoke Rod X",
          f"(got {st} {g3!r:.120})")

    st, pe = req("GET", "/api/recommend?water_slug=collins-lake&date=2026-12-15&live_weather=false")
    check("gear: recommend 200 with edited gear (plan echoes it)",
          st == 200 and pe.get("gear", {}).get("rods", [{}])[0].get("name") == "Smoke Rod X",
          f"(got {st} gear_rods={(as_dict(pe).get('gear') or {}).get('rods')!r:.120})")

    st, _ = req("DELETE", "/api/gear")
    check("gear: DELETE -> 204", st == 204, f"(got {st})")
    st, g4 = req("GET", "/api/gear")
    check("gear: GET after DELETE back to defaults (edit gone)",
          st == 200 and all(r.get("name") != "Smoke Rod X" for r in g4.get("rods", []))
          and all(isinstance(g4.get(k), list) for k in ("rods", "reels", "lures", "extras")),
          f"(got {st} {g4!r:.120})")

    # Restore whatever was there before the suite ran (defaults on a fresh DB).
    st, _ = req("PUT", "/api/gear", orig_gear)
    st, g5 = req("GET", "/api/gear")
    check("gear: original payload restored (suite leaves DB as found)",
          st == 200 and g5 == orig_gear, f"(got {st})")

    # ---- community: FishBrain import + Reddit (disabled) ----
    # Snapshot so the suite can prove it leaves the DB as found.
    st, _snap = req("GET", "/api/community?days=3650")
    snap_fb = as_dict(_snap).get("fishbrain", {})
    prior_rows = len(snap_fb.get("rows", []))
    prior_batches = len(snap_fb.get("batches", []))

    # Hermetic water-matching checks (fixtures only — no live Reddit calls).
    # Disambiguation: Loon/Collins need CA context or a second alias; the
    # "Lake" inside the water's own name must not count as Lake County.
    check("match: 'Loon Lake, Crystal Basin' -> loon-lake (second alias)",
          match_water("Loon Lake, Crystal Basin", disambiguate=True) == "loon-lake")
    check("match: 'Loon Lake, Minnesota' -> other (no CA context)",
          match_water("Loon Lake, Minnesota", disambiguate=True) is None)
    check("match: 'Collins Lake, California' -> collins-lake (explicit CA)",
          match_water("Collins Lake, California", disambiguate=True) == "collins-lake")
    check("match: 'Collins Lake' alone (no CA context) -> other",
          match_water("Collins Lake", disambiguate=True) is None)
    check("match: 'New Bullards Bar kokanee' -> new-bullards-bar",
          match_water("New Bullards Bar kokanee", disambiguate=True) == "new-bullards-bar")
    check("match: 'Westport bridge' -> sacramento-river-westport",
          match_water("Westport bridge", disambiguate=True) == "sacramento-river-westport")
    check("match: 'random pond in Ohio' -> other",
          match_water("random pond in Ohio", disambiguate=True) is None)
    check("match: loose mode (FishBrain) 'Loon Lake' alone -> loon-lake",
          match_water("Loon Lake") == "loon-lake")

    # Hermetic Reddit parser checks against a FIXTURE (no network).
    _rd_fixture = [
        {"kind": "t3", "data": {
            "id": "fix1", "subreddit": "californiafishing",
            "title": "Morning bite at Loon Lake, Crystal Basin",
            "author": "fixture_angler", "created_utc": 1764000000,
            "permalink": "/r/californiafishing/comments/fix1/x/",
            "selftext": "Stocked browns were on."}},
        {"kind": "t3", "data": {
            "id": "fix2", "subreddit": "fishing",
            "title": "Anyone know Loon Lake in Minnesota?",
            "author": "fixture_two", "created_utc": 1764000100,
            "permalink": "/r/fishing/comments/fix2/x/", "selftext": ""}},
        {"kind": "t3", "data": {"id": ""}},  # unusable child
    ]
    _n1 = normalize_reddit_child(_rd_fixture[0])
    _n2 = normalize_reddit_child(_rd_fixture[1])
    _n3 = normalize_reddit_child(_rd_fixture[2])
    check("reddit fixture: Crystal Basin post -> loon-lake",
          _n1 is not None and _n1["matched_water"] == "loon-lake")
    check("reddit fixture: Minnesota post -> other (disambiguated)",
          _n2 is not None and _n2["matched_water"] is None)
    check("reddit fixture: empty child -> None (skipped)", _n3 is None)
    check("reddit fixture: permalink absolutized + excerpt capped",
          _n1 is not None and _n1["permalink"].startswith("https://www.reddit.com/")
          and _n1["sub"] == "californiafishing" and _n1["author"] == "fixture_angler")

    # Hermetic FishBrain parser checks (tolerant dates, fuzzy columns).
    _rows, _skipped = parse_fishbrain_export(
        "Fish Species,Date Caught,WT,LBS,Spot,Comments\n"
        "Rainbow,2026-11-20,4.5,North Bay,dawn bite\n"
        "Kokanee,11/22/2026,1.2,Bullards Bar,\n"
        "Salmon,Nov 23 2026,18.0,Westport,pm\n"
    )
    check("FB parser: fuzzy headers (Fish Species/Date Caught/WT/Spot) detected",
          len(_rows) == 3 and _skipped == 0
          and _rows[0]["species"] == "Rainbow" and _rows[0]["weight_lb"] == 4.5
          and _rows[1]["date"] == "2026-11-22" and _rows[2]["date"] == "2026-11-23",
          f"(rows={_rows!r:.200} skipped={_skipped})")
    _rows2, _skipped2 = parse_fishbrain_export("species,date\nTrout,gibberish\n")
    check("FB parser: unparseable date -> row skipped, counted",
          len(_rows2) == 0 and _skipped2 == 1, f"(rows={_rows2!r} skipped={_skipped2})")
    try:
        parse_fishbrain_export("foo,bar\n1,2\n")
        _bad_err = None
    except ValueError as e:
        _bad_err = str(e)
    check("FB parser: unrecognized columns -> ValueError",
          _bad_err is not None and "recognizable" in _bad_err, f"(got {_bad_err!r})")

    # Synthetic CSV fixture: 5 rows — 1 deliberately bad date (skipped),
    # 2 matching different waters, 1 more water, 1 unmatched ("Other").
    # Dates are generated relative to today so the recency window holds
    # whenever the suite runs; all three date FORMS are exercised.
    _t0 = date.today()
    _d_iso = (_t0 - timedelta(days=1)).isoformat()
    _d_us = (_t0 - timedelta(days=2)).strftime("%m/%d/%Y")
    _d_named = (_t0 - timedelta(days=3)).strftime("%b %d %Y")
    fb_csv = "\n".join([
        "species,date,weight,location,notes",
        f'Rainbow Trout,{_d_iso},4.5,Collins Lake north bay,"good bite at dawn"',
        f"Kokanee,{_d_us},1.2,New Bullards Bar,",
        f"Chinook Salmon,{_d_named},18.0,Sacramento River near Westport,late afternoon",
        "Largemouth Bass,not-a-real-date,2.1,Loon Lake,",
        f"Trout,{(_t0 - timedelta(days=4)).isoformat()},,Some Random Pond,",
    ]) + "\n"
    st, imp = req_raw("POST", "/api/community/fishbrain/import", fb_csv)
    imp = as_dict(imp)
    check("FB import: CSV 5 rows -> 200 imported=4 skipped=1",
          st == 200 and imp.get("imported") == 4 and imp.get("skipped") == 1,
          f"(got {st} {imp!r:.160})")
    csv_batch = imp.get("batch_id")
    _by_sp = {r.get("species"): r for r in imp.get("rows", [])}
    _rt = _by_sp.get("Rainbow Trout", {})
    check("FB import: ISO/US/named dates normalized to ISO + weight parsed",
          _rt.get("date") == _d_iso and _rt.get("weight_lb") == 4.5
          and _by_sp.get("Kokanee", {}).get("date") == (_t0 - timedelta(days=2)).isoformat()
          and _by_sp.get("Chinook Salmon", {}).get("date") == (_t0 - timedelta(days=3)).isoformat(),
          f"(got {_rt!r:.160})")
    check("FB import: water matching (collins / nbb / sacramento / other)",
          _rt.get("water") == "collins-lake"
          and _by_sp.get("Kokanee", {}).get("water") == "new-bullards-bar"
          and _by_sp.get("Chinook Salmon", {}).get("water") == "sacramento-river-westport"
          and _by_sp.get("Trout", {}).get("water") is None,
          f"(waters={[r.get('water') for r in imp.get('rows', [])]!r})")
    check("FB import: bad-date row skipped (not in rows)", "Largemouth Bass" not in _by_sp)

    # JSON-format variant with fuzzy (camelCase) keys.
    fb_json = json.dumps([
        {"speciesName": "Kokanee",
         "createdAt": f"{(_t0 - timedelta(days=1)).isoformat()}T09:30:00Z",
         "weightLbs": "2.4", "spot": "Bullards Bar marina", "comments": "json variant"},
        {"species": "Brown Trout", "date": "garbage-date", "notes": "should be skipped"},
    ])
    st, impj = req_raw("POST", "/api/community/fishbrain/import", fb_json, ctype="application/json")
    impj = as_dict(impj)
    check("FB import: JSON variant -> 200 imported=1 skipped=1",
          st == 200 and impj.get("imported") == 1 and impj.get("skipped") == 1,
          f"(got {st} {impj!r:.160})")
    json_batch = impj.get("batch_id")
    _jr = (impj.get("rows") or [{}])[0]
    check("FB import: JSON fuzzy keys mapped (speciesName/createdAt/weightLbs/spot)",
          _jr.get("species") == "Kokanee"
          and _jr.get("date") == (_t0 - timedelta(days=1)).isoformat()
          and _jr.get("weight_lb") == 2.4
          and _jr.get("location") == "Bullards Bar marina"
          and _jr.get("water") == "new-bullards-bar",
          f"(got {_jr!r:.160})")

    # Unified GET: both sections, recency + water filters, reddit disabled.
    st, com = req("GET", "/api/community?days=30")
    com = as_dict(com)
    fb = com.get("fishbrain", {})
    rd = com.get("reddit", {})
    check("community GET: 200 with fishbrain{batches,rows} + reddit{enabled,...}",
          st == 200 and "batches" in fb and "rows" in fb
          and "enabled" in rd and "stale" in rd and "fetched_at" in rd and "posts" in rd,
          f"(got {st} {com!r:.160})")

    def _has_row(rows, species, loc_frag):
        return any(r.get("species") == species and loc_frag in (r.get("location") or "")
                   for r in rows)

    _rows30 = fb.get("rows", [])
    check("community GET: all 5 imported rows visible in 30d window",
          _has_row(_rows30, "Rainbow Trout", "Collins Lake")
          and _has_row(_rows30, "Kokanee", "New Bullards Bar")
          and _has_row(_rows30, "Chinook Salmon", "Sacramento River")
          and _has_row(_rows30, "Trout", "Some Random Pond")
          and _has_row(_rows30, "Kokanee", "Bullards Bar marina"),
          f"(n={len(_rows30)})")
    _batch_ids = [b.get("batch_id") for b in fb.get("batches", [])]
    check("community GET: both import batches listed",
          csv_batch in _batch_ids and json_batch in _batch_ids, f"(batches={_batch_ids!r})")
    check("community GET: reddit disabled (env unset) -> enabled=false, posts=[]",
          rd.get("enabled") is False and rd.get("posts") == [] and rd.get("stale") is False,
          f"(got {rd!r:.160})")

    st, com_w = req("GET", "/api/community?water_slug=collins-lake&days=30")
    rows_w = as_dict(com_w).get("fishbrain", {}).get("rows", []) if st == 200 else []
    check("community GET: water filter -> only the Collins row",
          st == 200 and len(rows_w) == 1 and rows_w[0]["species"] == "Rainbow Trout"
          and rows_w[0]["water"] == "collins-lake",
          f"(got {st} n={len(rows_w)})")
    st, _ = req("GET", "/api/community?water_slug=nope&days=7")
    check("community GET: unknown water_slug -> 404", st == 404, f"(got {st})")

    # Batch undo: delete removes exactly that batch.
    st, delr = req("DELETE", f"/api/community/fishbrain/import/{csv_batch}")
    check("FB delete: CSV batch removed -> 200 (4 rows)",
          st == 200 and as_dict(delr).get("deleted_rows") == 4, f"(got {st} {delr!r:.120})")
    st, com2 = req("GET", "/api/community?days=30")
    rows2 = as_dict(com2).get("fishbrain", {}).get("rows", [])
    check("FB delete: CSV rows gone, JSON row remains",
          st == 200 and not _has_row(rows2, "Rainbow Trout", "Collins Lake")
          and not _has_row(rows2, "Chinook Salmon", "Sacramento River")
          and _has_row(rows2, "Kokanee", "Bullards Bar marina"),
          f"(n={len(rows2)})")
    st, _ = req("DELETE", f"/api/community/fishbrain/import/{json_batch}")
    check("FB delete: JSON batch removed -> 200", st == 200, f"(got {st})")
    st, com3 = req("GET", "/api/community?days=3650")
    fb3 = as_dict(com3).get("fishbrain", {})
    check("FB delete: DB back to as-found (row/batch counts restored)",
          st == 200 and len(fb3.get("rows", [])) == prior_rows
          and len(fb3.get("batches", [])) == prior_batches,
          f"(rows={len(fb3.get('rows', []))}/{prior_rows} batches={len(fb3.get('batches', []))}/{prior_batches})")
    st, _ = req("DELETE", "/api/community/fishbrain/import/nope123")
    check("FB delete: unknown batch -> 404", st == 404, f"(got {st})")
    st, _bad = req_raw("POST", "/api/community/fishbrain/import", "foo,bar\n1,2\n")
    check("FB import: unrecognized columns -> 400", st == 400, f"(got {st})")
    st, _bad = req_raw("POST", "/api/community/fishbrain/import", "   ")
    check("FB import: empty body -> 400", st == 400, f"(got {st})")

    # 11. live conditions (USGS IV + barometer + alerts).
    test_conditions(BASE)

    # 12. visual assets (fish-tail favicon + species pixel-art sprites).
    test_assets()

    # 13. trip briefing (task t_de445f02): consolidated plan + conditions + gear.
    test_briefing(BASE, user_id)
    test_ui_wiring(BASE)

    # 14. catch photos (task t_99817b0c): upload/serve/delete round-trip.
    test_photos(BASE, user_id)

    # 15. productive-spot map (task t_99817b0c): spots CRUD + Leaflet wiring.
    test_spots(BASE)

    # 16. shell hardening (task t_d4814b4e): PWA (manifest + SW) + regs staleness.
    test_shell_hardening(BASE)

    # 17. trim + tier-1 + quick wins (task t_ecd42a85).
    test_trim_tier1_quickwins(BASE)

    # 19. frontend polish (task t_30aaeeba): mobile + inline errors + brand + plan.
    test_frontend_polish(BASE)

    # 20. hardening (task t_fc2254e4): concurrency, security, robustness, SW.
    test_hardening(BASE, user_id)

    # 21. grounded assistant (task t_38d49bbc): endpoint + fail-soft + grounding.
    test_assistant(BASE)

    # 22. FINAL GATE REVIEW R1: regression checks for the fixed defects.
    test_gate_review_r1(BASE, user_id)

    # 10. cleanup: delete catch + trip
    st, _ = req("DELETE", f"/api/catches/{catch_id}")
    check("delete catch -> 204", st == 204, f"(got {st})")
    st, _ = req("DELETE", f"/api/trips/{trip_id}")
    check("delete trip -> 204", st == 204, f"(got {st})")
    st, trips = req("GET", f"/api/trips?user_id={user_id}")
    check("deleted trip gone from list", st == 200 and all(t["id"] != trip_id for t in trips))

    print(f"\n{PASS} passed, {FAIL} failed")
    sys.exit(1 if FAIL else 0)


if __name__ == "__main__":
    main()
