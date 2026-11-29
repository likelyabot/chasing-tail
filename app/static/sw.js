/* Chasing Tail(s) service worker — shell hardening (task t_d4814b4e).
 *
 * Goal: the app must work OFF THE LAN (on the water) from cached data.
 *
 * Strategy — cache BY PATTERN, not by hardcoded asset list, so the assets
 * and endpoints added by later tasks (live conditions, photos, spot map)
 * are covered without touching this file:
 *
 *   PRECACHE  the app shell under a versioned cache (ct-shell-<ver>):
 *             index.html + app.js + styles + manifest + favicon + icons.
 *   RUNTIME   everything else, in a second versioned cache (ct-runtime-<ver>):
 *             - /api/* GETs .......... stale-while-revalidate, so last-known
 *                                      weather/conditions/trips/spots/photos
 *                                      are served offline (young cache wins
 *                                      instantly, background revalidation;
 *                                      stale cache only when the network
 *                                      fails -> clients are notified).
 *                                      BOUNDED (task t_fc2254e4): each API
 *                                      family keeps at most API_FAMILY_CAP
 *                                      entries — overflow evicts the oldest
 *                                      by store-time timestamp (X-Ct-Ts).
 *                                      Previously every distinct query
 *                                      string was cached forever.
 *             - /static/*, /icons/* .. NETWORK-FIRST with cache fallback:
 *                                      deploys ship new bytes without a
 *                                      version bump, and offline visits fall
 *                                      back to the last-seen (or precached)
 *                                      copy
 *             - Leaflet CDN css/js ... stale-while-revalidate (pinned 1.9.4)
 *             - OSM map tiles ........ INTENTIONALLY NOT CACHED (task
 *                                      t_fc2254e4): tile URLs are
 *                                      high-cardinality (zoom × pan) and
 *                                      would balloon the cache; the UI chip
 *                                      documents that tiles need a
 *                                      connection while spots still work.
 *   NON-GET   requests are NEVER intercepted (mutations must reach the
 *             server; a silent cache hit on a POST would lie to the UI).
 *             After a successful mutation the app posts
 *             {type:"ct:invalidate-family", prefix} and the matching
 *             runtime-cache entries are dropped, so the immediate re-fetch
 *             goes to the network (young-cache SWR must not serve
 *             pre-write data).
 *
 * Updates: bump CT_VERSION on any deploy that changes the shell. The SW
 * script itself is served no-cache, so the browser notices the new script,
 * installs it (precaching the new shell), and activate() purges every cache
 * that is not one of the current two.
 */
"use strict";

// Bump whenever the shell changes (index.html / app.js / style.css /
// sw.js): stale clients keep serving the OLD shell until this changes.
const CT_VERSION = "10";
const SHELL_CACHE = `ct-shell-${CT_VERSION}`;
const RUNTIME_CACHE = `ct-runtime-${CT_VERSION}`;
const CURRENT_CACHES = [SHELL_CACHE, RUNTIME_CACHE];

// Young API responses are served from cache instantly (fast tab switches,
// zero-latency offline); older ones go network-first and fall back to the
// cached copy only when the network fails.
const SWR_MAX_AGE_MS = 5 * 60 * 1000;

// The app shell — deliberately small; everything else is runtime-cached
// by pattern on first sight.
const APP_SHELL = [
  "/",
  "/static/app.js",
  "/static/style.css",
  "/manifest.webmanifest",
  "/sw.js",
  "/favicon.svg",
  "/icons/icon-192.png",
  "/icons/icon-512.png",
];

self.addEventListener("install", (event) => {
  event.waitUntil(
    caches.open(SHELL_CACHE).then((cache) => cache.addAll(APP_SHELL))
  );
});

self.addEventListener("activate", (event) => {
  event.waitUntil(
    (async () => {
      // Purge every cache version we no longer own (previous deploys).
      const keys = await caches.keys();
      await Promise.all(
        keys.filter((k) => !CURRENT_CACHES.includes(k)).map((k) => caches.delete(k))
      );
      await self.clients.claim();
    })()
  );
});

// Post-write invalidation: after a successful mutation the app tells us
// which API family went dirty. Two mechanisms, because the app's
// re-fetch can arrive BEFORE this handler's async delete completes:
//   1. DIRTY_FAMILIES — while a family is dirty, its GETs go network-first
//      regardless of cache age (cache fallback only if the network fails).
//      Cleared once a fresh response for the family is stored.
//   2. the cached entries are dropped outright (belt and suspenders).
// Scoped to the family (first path segment after /api) — other families'
// offline data (weather, conditions, other waters) is untouched.
const DIRTY_FAMILIES = new Set();

self.addEventListener("message", (event) => {
  const msg = event.data || {};
  if (msg.type !== "ct:invalidate-family" || typeof msg.prefix !== "string") return;
  DIRTY_FAMILIES.add(msg.prefix);
  event.waitUntil(
    (async () => {
      const cache = await caches.open(RUNTIME_CACHE);
      const keys = await cache.keys();
      await Promise.all(
        keys
          .filter((k) => {
            try {
              const p = new URL(k.url).pathname;
              return p === msg.prefix || p.startsWith(msg.prefix + "/");
            } catch (_) {
              return false;
            }
          })
          .map((k) => cache.delete(k, REQ_OPTS))
      );
    })()
  );
});

/* ---------- helpers ------------------------------------------------------ */

function isApiGet(req) {
  return req.method === "GET" && new URL(req.url).pathname.startsWith("/api/");
}

function isSameOriginStatic(req) {
  if (req.method !== "GET") return false;
  const u = new URL(req.url);
  if (u.origin !== self.location.origin) return false;
  return (
    u.pathname.startsWith("/static/") ||
    u.pathname.startsWith("/icons/") ||
    u.pathname === "/favicon.svg" ||
    u.pathname === "/manifest.webmanifest" ||
    u.pathname === "/sw.js"
  );
}

// Only the pinned Leaflet CDN assets are allowed cross-origin — never
// cache arbitrary third parties.
function isLeafletCdn(req) {
  const u = new URL(req.url);
  return (
    u.protocol === "https:" &&
    u.hostname === "cdnjs.cloudflare.com" &&
    u.pathname.startsWith("/ajax/libs/leaflet/")
  );
}

// GETs: the query string is part of identity (/api/recommend?water_slug=..
// must not collide with another water's plan), so match/put with
// ignoreSearch:false.
const REQ_OPTS = { ignoreSearch: false };

function cacheAgeMs(res) {
  const d = res.headers.get("Date");
  if (!d) return Infinity;
  const t = Date.parse(d);
  if (Number.isNaN(t)) return Infinity;
  return Math.max(0, Date.now() - t);
}

function storeable(res) {
  return !!res && (res.ok || res.type === "opaque");
}

// Runtime API cache BOUND (task t_fc2254e4): the runtime cache used to be
// unbounded — every distinct query string (water × date × species combos,
// photo ids, day windows) was cached forever. Now each API family keeps at
// most API_FAMILY_CAP entries; overflow evicts the OLDEST by stored
// timestamp. The timestamp is a header stamped at store time (X-Ct-Ts),
// because the Date header is unreliable for ordering (proxy reuse, skew).
const API_FAMILY_CAP = 32;
const TS_HEADER = "X-Ct-Ts";

// Stamp a COPY of the response with a store-time epoch for eviction
// ordering. Opaque responses cannot be reconstructed, so they are stored
// as-is (they sort as oldest-first and evict first — acceptable: they are
// cross-origin noise, never app data).
function stamped(res) {
  if (res.type === "opaque") return res;
  const r = new Response(res.body, res);
  r.headers.set(TS_HEADER, String(Date.now()));
  return r;
}

// After storing an API entry, evict the oldest same-family entries beyond
// the cap. Best-effort: a cache hiccup must never break the response.
async function enforceApiCap(cache, req) {
  try {
    const fam = apiFamily(req);
    if (!fam) return;
    const keys = await cache.keys();
    const famKeys = keys.filter((k) => apiFamily(k) === fam);
    if (famKeys.length <= API_FAMILY_CAP) return;
    const dated = [];
    for (const k of famKeys) {
      const r = await cache.match(k, REQ_OPTS);
      const ts = r && r.headers.get(TS_HEADER);
      dated.push([ts ? Number(ts) : 0, k]);
    }
    dated.sort((a, b) => a[0] - b[0]);
    const excess = famKeys.length - API_FAMILY_CAP;
    for (let i = 0; i < excess; i++) await cache.delete(dated[i][1], REQ_OPTS);
  } catch (_) {
    /* eviction is best-effort */
  }
}

function revalidate(cache, req) {
  // Fire-and-forget background refresh; failures are invisible by design.
  fetch(req)
    .then(async (res) => {
      if (!storeable(res)) return;
      const isApi = isApiGet(req);
      await cache.put(req, isApi ? stamped(res.clone()) : res.clone(), REQ_OPTS);
      if (isApi) enforceApiCap(cache, req);
    })
    .catch(() => {});
}

function offlineJson(url) {
  return new Response(
    JSON.stringify({ detail: "offline — no cached copy of this data yet" }),
    { status: 503, headers: { "Content-Type": "application/json" } }
  );
}

// Tell every controlled client that a cached API response was served
// (network blip while the page believed it was online) so the UI can
// flash its "showing cached data" indicator.
function announceStale(url) {
  try {
    self.clients
      .matchAll({ includeUncontrolled: true })
      .forEach((client) => {
        try {
          client.postMessage({ type: "ct:stale", url });
        } catch (_) {
          /* closed client — ignore */
        }
      });
  } catch (_) {
    /* no clients — ignore */
  }
}

/* ---------- strategies --------------------------------------------------- */

// The API family for a request (first path segment after /api) — mirrors
// the app-side family computation (app.js invalidateApiFamily).
function apiFamily(req) {
  try {
    const seg = new URL(req.url).pathname.split("/");
    return seg[2] ? "/api/" + seg[2] : null;
  } catch (_) {
    return null;
  }
}

// /api/* GETs: young cache wins (instant), else network-first with a
// cached fallback (this is the offline path — it announces).
// DIRTY families (mutated recently, see DIRTY_FAMILIES) skip the
// young-cache shortcut: the immediate post-write re-fetch must see
// post-write state, never a pre-write entry.
async function apiStrategy(req) {
  const cache = await caches.open(RUNTIME_CACHE);
  const fam = apiFamily(req);
  const dirty = fam && DIRTY_FAMILIES.has(fam);
  const cached = await cache.match(req, REQ_OPTS);
  if (!dirty && cached && cacheAgeMs(cached) <= SWR_MAX_AGE_MS) {
    revalidate(cache, req);
    return cached;
  }
  try {
    const fresh = await fetch(req);
    if (storeable(fresh)) {
      cache.put(req, stamped(fresh.clone()), REQ_OPTS);
      if (fam) DIRTY_FAMILIES.delete(fam); // fresh data stored — clean again
      enforceApiCap(cache, req); // keep the family under API_FAMILY_CAP
    }
    return fresh;
  } catch (_) {
    if (cached) {
      announceStale(req.url);
      return cached;
    }
    return offlineJson(req.url);
  }
}

// Static assets: NETWORK-FIRST (a deploy ships new bytes without bumping
// CT_VERSION — cache-first would pin users to the old shell), with a cache
// fallback for offline (runtime cache first, then the precached shell).
async function staticStrategy(req) {
  const cache = await caches.open(RUNTIME_CACHE);
  try {
    const fresh = await fetch(req);
    if (storeable(fresh)) cache.put(req, fresh.clone(), REQ_OPTS);
    return fresh;
  } catch (_) {
    const cached = await cache.match(req, REQ_OPTS);
    if (cached) return cached;
    const shell = await caches.open(SHELL_CACHE);
    const shellCached = await shell.match(req, REQ_OPTS);
    if (shellCached) return shellCached;
    return new Response("offline", { status: 503, statusText: "Offline" });
  }
}

// Leaflet CDN (pinned 1.9.4): cache-first with background revalidation —
// the map tab must work offline after the first connected visit, and the
// pinned version never changes under us.
async function cdnStrategy(req) {
  const cache = await caches.open(RUNTIME_CACHE);
  const cached = await cache.match(req, REQ_OPTS);
  if (cached) {
    revalidate(cache, req);
    return cached;
  }
  try {
    const fresh = await fetch(req);
    if (storeable(fresh)) cache.put(req, fresh.clone(), REQ_OPTS);
    return fresh;
  } catch (_) {
    return new Response("offline", { status: 503, statusText: "Offline" });
  }
}

// Top-level navigations: network-first, fall back to the precached shell.
async function navigationStrategy(req) {
  // Only the SPA ROOT belongs in the shell cache. Storing ANY 2xx
  // navigation under the "/" key meant visiting /docs poisoned the offline
  // app shell (gate review R1-H5). Non-root navigations still get the
  // network response (online) or the shell fallback (offline).
  const isSpaRoot = new URL(req.url).pathname === "/";
  try {
    const fresh = await fetch(req);
    if (fresh && fresh.ok && isSpaRoot) {
      // Store under the canonical "/" key so ANY landing URL (/?x=1) can
      // fall back to it offline.
      const cache = await caches.open(SHELL_CACHE);
      cache.put(new Request("/"), fresh.clone()).catch(() => {});
    }
    return fresh;
  } catch (_) {
    const cache = await caches.open(SHELL_CACHE);
    const cached = await cache.match(req); // default: ignore search
    if (cached) return cached;
    const idx = await cache.match("/");
    if (idx) return idx;
    return new Response(
      "offline — app shell not cached yet (open the app once while connected)",
      { status: 503, headers: { "Content-Type": "text/plain" } }
    );
  }
}

/* ---------- fetch handler ------------------------------------------------ */

self.addEventListener("fetch", (event) => {
  const req = event.request;
  if (req.method !== "GET") return; // never intercept mutations

  const url = new URL(req.url);
  const sameOrigin = url.origin === self.location.origin;
  if (!sameOrigin && !isLeafletCdn(req)) return; // foreign: browser handles it

  if (req.mode === "navigate") {
    event.respondWith(navigationStrategy(req));
    return;
  }
  if (isApiGet(req)) {
    event.respondWith(apiStrategy(req));
    return;
  }
  if (sameOrigin && isSameOriginStatic(req)) {
    event.respondWith(staticStrategy(req));
    return;
  }
  // Cross-origin Leaflet (css/js): SWR so the map tab works offline after
  // the first connected visit. Nothing else reaches this branch anymore —
  // same-origin leftovers are handed back to the browser (gate review
  // R1-LOW: the catch-all SWR-cached arbitrary same-origin URLs).
  if (!isLeafletCdn(req)) return;
  event.respondWith(cdnStrategy(req));
});
