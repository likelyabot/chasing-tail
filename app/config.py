"""Runtime configuration from environment (see docker-compose contract)."""
import os
from pathlib import Path

# SQLite file. Compose sets /app/data/fishing.db (named volume). Local dev can
# point anywhere writable.
DATABASE_PATH = os.environ.get("DATABASE_PATH", "/app/data/fishing.db")

# Optional Hermes gateway URL for the chat pane. Empty = chat disabled.
HERMES_CHAT_ENDPOINT = os.environ.get("HERMES_CHAT_ENDPOINT", "").rstrip("/")

LOG_LEVEL = os.environ.get("LOG_LEVEL", "info").lower()

# Timezone label for display (compose sets America/Los_Angeles).
TZ = os.environ.get("TZ", "America/Los_Angeles")

# Where fetched weather/gauge responses are cached (next to the DB by default).
CACHE_DIR = Path(os.environ.get("CACHE_DIR", str(Path(DATABASE_PATH).parent / "cache")))

# Catch-photo storage. Default sits NEXT TO THE DB on the same data volume
# (compose mounts the fishing_app_data named volume at /app/data) so uploads
# survive container recreation with the same volume. Override only for local
# dev pointing DATABASE_PATH somewhere unusual.
PHOTO_DIR = Path(os.environ.get("PHOTO_DIR", str(Path(DATABASE_PATH).parent / "photos")))

# Upload policy for POST /api/trips/<id>/photos.
PHOTO_MAX_BYTES = 10 * 1024 * 1024  # ~10 MB hard cap (413 above it)

# How much of an OVERSIZED request body we are willing to consume before
# answering. Strict HTTP clients (curl, urllib, browsers) keep streaming a
# POST even after the server decided to reject it; answering mid-stream makes
# them see a broken pipe instead of our clean 413. So we drain the body —
# but only up to this ceiling, so a multi-GB lie costs us bounded time and
# zero memory (nothing past the cap is accumulated).
BODY_DRAIN_CEILING = 256 * 1024 * 1024  # 256 MB

# SQLite write-lock patience (milliseconds). Concurrent writers wait this
# long before surfacing "database is locked" — long enough for a slow
# bulk import to finish, short enough that a wedged lock fails with a
# retryable 503 instead of hanging the request forever.
BUSY_TIMEOUT_MS = 15_000

# Upstream fetch policy.
UPSTREAM_TIMEOUT_S = float(os.environ.get("UPSTREAM_TIMEOUT_S", "20"))
USER_AGENT = "chasing-tail/0.1 (LAN trip planner; contact: likelyabot@users.noreply.github.com)"

# Grounded assistant (Phase 1 MVP, task t_38d49bbc). Env-only config —
# never in the repo, never hardcoded. LLM_BASE_URL points at an
# OpenAI-compatible /v1 endpoint (the fleet's self-hosted LiteLLM proxy);
# unset = feature DISABLED — the app runs fine without it, the Chat tab
# shows an honest "not configured" state, and the deterministic briefing
# is unaffected. LLM_API_KEY is optional (send it only if the endpoint
# authenticates); LLM_MODEL is the model name the endpoint serves;
# LLM_TIMEOUT bounds ONE chat-completions call in seconds.
LLM_BASE_URL = os.environ.get("LLM_BASE_URL", "").strip().rstrip("/")
LLM_API_KEY = os.environ.get("LLM_API_KEY", "").strip()
LLM_MODEL = os.environ.get("LLM_MODEL", "").strip()
try:
    LLM_TIMEOUT = float(os.environ.get("LLM_TIMEOUT", "30"))
except ValueError:
    LLM_TIMEOUT = 30.0

# Reddit poller (OFFICIAL API, optional feature). Disabled unless BOTH
# credentials are set — the API then reports reddit.enabled=false and the UI
# shows a configure notice. Secrets only ever arrive via env vars (Portainer);
# never in code or the repo. Free personal "script"-type OAuth2 app.
REDDIT_CLIENT_ID = os.environ.get("REDDIT_CLIENT_ID", "").strip()
REDDIT_CLIENT_SECRET = os.environ.get("REDDIT_CLIENT_SECRET", "").strip()
REDDIT_SUBREDDITS = [
    s.strip() for s in os.environ.get("REDDIT_SUBREDDITS", "californiafishing,fishing").split(",")
    if s.strip()
]

# Cache TTLs (seconds).
TTL_NWS_POINTS = 7 * 24 * 3600   # lat/lon -> grid mapping rarely changes
TTL_NWS_FORECAST = 30 * 60
TTL_OPEN_METEO = 30 * 60
TTL_USGS = 15 * 60
TTL_REDDIT = 15 * 60

# Staleness threshold: older than this, cached data is labelled stale.
STALE_AFTER_S = 6 * 3600

# Reddit poller tuning.
REDDIT_LIMIT = 25            # posts per subreddit per poll (/hot?limit=)
REDDIT_MAX_SUBS = 4          # politeness: at most 4 feed requests per poll
REDDIT_RETRY_AFTER_CAP_S = 30
REDDIT_PRUNE_DAYS = 30       # drop stored posts older than this on each poll
