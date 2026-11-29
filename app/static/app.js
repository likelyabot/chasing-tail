/* Chasing Tail(s) UI — vanilla JS, no build step. Talks to /api/*. */
"use strict";

const $ = (sel) => document.querySelector(sel);
const $$ = (sel) => Array.from(document.querySelectorAll(sel));

// External-link hygiene: third-party data (FishBrain photo_url) is only
// ever rendered as a CLICKABLE link when it is an http(s) URL. Anything
// else — javascript:, data:, vbscript:, blank-relative tricks — is shown
// as inert text. A crafted export must never become executable UI.
const SAFE_LINK_RE = /^https?:\/\//i;

let USERS = [];
let WATERS = [];

// ---------- tabs ----------
// Both navs (header #tabs + mobile #tabs-mobile) carry the .tabs class, so
// ONE handler covers both and the active state is synced across every tab
// button (task t_30aaeeba).
$$(".tabs button").forEach((btn) =>
  btn.addEventListener("click", () => {
    // Toggle (not remove+add-one) so BOTH navs agree on the active tab —
    // a viewport crossing 720px swaps which nav is visible, and the newly
    // visible one must already show the right highlight.
    $$(".tabs button").forEach((b) => {
      b.classList.toggle("active", b.dataset.tab === btn.dataset.tab);
      // Gate review R1-MED: aria-current is the programmatic active-tab
      // signal (screen readers); the CSS class alone is invisible to them.
      if (b.dataset.tab === btn.dataset.tab) b.setAttribute("aria-current", "page");
      else b.removeAttribute("aria-current");
    });
    $$(".tab").forEach((t) => t.classList.add("hidden"));
    $("#tab-" + btn.dataset.tab).classList.remove("hidden");
    if (btn.dataset.tab === "plan") loadPlan();
    if (btn.dataset.tab === "map") loadMapView();
    if (btn.dataset.tab === "weather") loadWeather();
    if (btn.dataset.tab === "gear") loadGear();
    if (btn.dataset.tab === "chat") loadChat();
  })
);

// ---------- api helpers ----------
// Drop the service worker's cached copies of an API family after a
// successful mutation, so the immediate re-fetch goes to the network.
// Without this, the SW's young-cache SWR path serves pre-write data for up
// to SWR_MAX_AGE_MS (verified 2026-11-27: spots/gear/community all showed
// stale state right after a successful write).
function invalidateApiFamily(prefix) {
  if (!("serviceWorker" in navigator)) return;
  const ctl = navigator.serviceWorker.controller;
  if (ctl) ctl.postMessage({ type: "ct:invalidate-family", prefix });
}

async function api(path, opts = {}) {
  const r = await fetch(path, {
    headers: { "Content-Type": "application/json" },
    ...opts,
  });
  if (!r.ok) {
    let detail = r.statusText;
    try {
      const b = await r.json();
      if (typeof b.detail === "string") detail = b.detail;
      else if (b.nws?.error || b.open_meteo?.error) {
        // 502 weather bundle: surface per-source reasons instead of "Bad Gateway".
        detail = [b.nws?.error && "NWS: " + b.nws.error,
                  b.open_meteo?.error && "Open-Meteo: " + b.open_meteo.error]
                 .filter(Boolean).join("; ") || detail;
      }
    } catch {}
    throw new Error(detail);
  }
  if (opts.method && opts.method.toUpperCase() !== "GET") {
    // Successful mutation: invalidate the affected API family in the SW.
    // Family = /api/<collection> (first path segment after /api), which
    // covers the collection GET, item GETs, and nested reads (e.g.
    // /api/trips/<id>/photos). /api/photos writes also dirty the trip
    // photo lists, so invalidate /api/trips too.
    try {
      const seg = new URL(path, location.origin).pathname.split("/");
      const fam = "/api/" + (seg[2] || "");
      if (fam.startsWith("/api/")) {
        invalidateApiFamily(fam);
        if (fam === "/api/photos") invalidateApiFamily("/api/trips");
      }
    } catch (_) { /* opaque path — nothing to invalidate */ }
  }
  return r.status === 204 ? null : r.json();
}

// ---------- inline errors (task t_30aaeeba) ----------
// The app previously reported failures with blocking native dialogs, which
// froze the UI while the error sat on screen (worst on phones: a modal over
// a touch screen, unusable in glare). Failures now render inline where the
// action happened — the same pattern the Plan tab already used
// ("Planning failed: …"): a .err div beside the failing control. Messages
// auto-clear after a few seconds so a stale error can't be mistaken for
// current state; role=alert surfaces them to screen readers.
const INLINE_ERR_MS = 6000;
function inlineError(host, msg) {
  const el = document.createElement("div");
  el.className = "err inline-err";
  el.setAttribute("role", "alert");
  el.textContent = msg;
  const box = typeof host === "string" ? $(host) : host;
  if (!box) { console.error("[inline-error]", msg); return; }
  if (box.hidden) box.hidden = false;
  box.prepend(el);
  el.scrollIntoView({ block: "nearest", behavior: "smooth" });
  setTimeout(() => el.remove(), INLINE_ERR_MS);
}

// Two-step destructive-action guard (task t_09ec0d2d): native blocking dialogs
// (alert/prompt/confirm) are banned app-wide — they freeze the UI and are
// unusable outdoors. Destructive buttons arm on the first click (label
// swaps to a short challenge, .armed styling) and perform on the second
// click within ARM_WINDOW_MS; anything else (timeout, re-render) disarms.
// Returns true on the CONFIRMING click (caller proceeds with the action),
// false on the arming click (caller returns without acting).
const ARM_WINDOW_MS = 3000;
function armConfirm(btn, armedLabel) {
  if (!btn) return true; // no element to arm — proceed (keeps callers simple)
  if (btn.dataset.ctArmed) {
    delete btn.dataset.ctArmed;
    clearTimeout(Number(btn.dataset.ctArmTimer) || 0);
    btn.classList.remove("armed");
    return true;
  }
  btn.dataset.ctArmed = "1";
  if (!btn.dataset.ctOrigLabel) btn.dataset.ctOrigLabel = btn.textContent;
  btn.textContent = armedLabel;
  btn.classList.add("armed");
  btn.dataset.ctArmTimer = String(setTimeout(() => {
    if (!btn.isConnected) return;
    delete btn.dataset.ctArmed;
    btn.textContent = btn.dataset.ctOrigLabel || "";
    delete btn.dataset.ctOrigLabel;
    delete btn.dataset.ctArmTimer;
    btn.classList.remove("armed");
  }, ARM_WINDOW_MS));
  return false;
}

// ---------- PWA: service worker + connectivity banner ----------
// Registration is non-fatal: on insecure origins (plain-HTTP LAN) browsers
// refuse service workers, and the app still works fully online without the
// offline layer — a console warning is all the user gets.
const STALE_FLASH_MS = 5000; // auto-hide for the transient "cached data" flash
let _netTimer = null;

function setNetBanner(kind) {
  const el = $("#net-banner");
  if (!el) return;
  clearTimeout(_netTimer);
  if (kind === "offline") {
    el.textContent = "Offline — showing cached data (last synced before the connection dropped)";
    el.setAttribute("data-kind", "offline");
    el.hidden = false;
  } else if (kind === "stale") {
    el.textContent = "Showing cached data — connection unstable, refreshing in background";
    el.setAttribute("data-kind", "stale");
    el.hidden = false;
    _netTimer = setTimeout(() => { el.hidden = true; }, STALE_FLASH_MS);
  } else {
    el.removeAttribute("data-kind");
    el.hidden = true;
  }
}

function initServiceWorker() {
  if (!("serviceWorker" in navigator)) return;
  window.addEventListener("load", () => {
    navigator.serviceWorker.register("/sw.js").catch((err) => {
      console.warn("service worker registration failed:", err);
    });
  });
  // The SW announces (postMessage "ct:stale") when it had to serve a cached
  // API response because the network failed while the page believed it was
  // online -> flash the banner briefly.
  navigator.serviceWorker.ready
    .then((reg) => {
      reg.addEventListener("message", (ev) => {
        if (ev.data && ev.data.type === "ct:stale" && navigator.onLine) setNetBanner("stale");
      });
      // Warm the cache with boot data: on the FIRST visit those fetches
      // happen before the SW takes control, so they bypass the cache and an
      // immediate offline reload would render an empty app. Refetching once
      // under control guarantees users/waters/trips/conditions are cached.
      // Idempotent and cheap (LAN + server-side caches).
      return Promise.allSettled([
        api("/api/users").then((u) => { USERS = u; }),
        api("/api/waters").then((w) => { WATERS = w; }),
        loadTrips(),
        loadDashAlerts(),
      ]);
    })
    .catch(() => {});
}

window.addEventListener("online", () => setNetBanner(navigator.onLine ? "" : "offline"));
window.addEventListener("offline", () => setNetBanner("offline"));

// ---------- regs staleness stamp ----------
// Every plan carries regs_meta (stored as-of date + server-computed
// staleness). Offline, we RECOMPUTE staleness from the stored date + the
// device clock, so a cached plan still raises the warning after the
// 12-month mark even if the cached payload predates it. The banner is tied
// to the as-of date only — refreshing the seeds clears it automatically.
function regsMetaLocallyStale(meta) {
  try {
    const asOf = new Date(String(meta.regs_as_of).slice(0, 10) + "T00:00:00");
    if (isNaN(asOf.getTime())) return false;
    const cutoff = new Date(asOf);
    cutoff.setFullYear(cutoff.getFullYear() + 1); // strictly >12 months
    return new Date() > cutoff;
  } catch (_) {
    return false;
  }
}

function regsStampHtml(meta) {
  if (!meta || !meta.regs_as_of) return "";
  const stale = Boolean(meta.regs_stale) || regsMetaLocallyStale(meta);
  const warn = meta.regs_warning || "Regulations may be outdated — CDFW releases annual updates in July.";
  return (
    `<div class="regs-asof meta">Regs as of ${esc(meta.regs_as_of)}</div>` +
    (stale ? `<div class="regs-warn">⚠️ ${esc(warn)}</div>` : "")
  );
}

function esc(s) {
  const d = document.createElement("div");
  d.textContent = s ?? "";
  return d.innerHTML;
}

// Attribute-context escape (gate review R1-H6): esc() escapes & < > but NOT
// double quotes, so it must never be interpolated inside quoted HTML
// attributes — a stored gear name carrying a double quote plus an onfocus=
// payload broke out of value="..." and planted a live event handler
// (demonstrated on the scratch instance; the gear row is global and the
// API is unauthenticated). Escapes the full set for attribute positions.
function escAttr(s) {
  return String(s ?? "").replace(/[&<>"']/g, (c) => ({
    "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;",
  }[c]));
}

// Focus containment for modal overlays (gate review R1-MED): while a
// role="dialog" overlay is open, Tab must not wander into the page behind
// it, and closing returns focus to the opener. Returns a release fn.
function trapFocus(root) {
  const prev = document.activeElement;
  const SEL = 'a[href], button:not([disabled]), input:not([disabled]), select:not([disabled]), textarea:not([disabled]), [tabindex]:not([tabindex="-1"])';
  const onKey = (e) => {
    if (e.key !== "Tab") return;
    const els = [...root.querySelectorAll(SEL)].filter((el) => el.offsetParent !== null);
    if (!els.length) return;
    const first = els[0], last = els[els.length - 1];
    if (e.shiftKey && document.activeElement === first) { e.preventDefault(); last.focus(); }
    else if (!e.shiftKey && document.activeElement === last) { e.preventDefault(); first.focus(); }
  };
  document.addEventListener("keydown", onKey, true);
  return () => {
    document.removeEventListener("keydown", onKey, true);
    if (prev && prev.focus) prev.focus();
  };
}

// Clock part of a local ISO datetime ("2026-11-25T06:42" -> "06:42").
// Open-Meteo sunrise/sunset are already local (timezone param) — slicing
// avoids Date-parsing TZ assumptions. Returns "" for anything unexpected.
function fmtClockLocal(iso) {
  if (typeof iso !== "string" || !/^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}/.test(iso)) return "";
  return iso.slice(11, 16);
}

function fmtTs(iso) {
  if (!iso) return "";
  try { return new Date(iso).toLocaleString(undefined, { dateStyle: "medium", timeStyle: "short" }); }
  catch { return iso; }
}

// Human-readable date for trip cards (medium style, e.g. "Feb 6, 2027").
// ISO date strings are parsed as LOCAL calendar dates — a bare
// new Date("YYYY-MM-DD") would interpret them as UTC and shift the day
// west of GMT. Non-conforming input degrades to the raw string.
function fmtDate(iso) {
  if (!iso) return "";
  const m = /^(\d{4})-(\d{2})-(\d{2})/.exec(String(iso));
  if (!m) return String(iso);
  const d = new Date(+m[1], +m[2] - 1, +m[3]);
  try {
    return new Intl.DateTimeFormat(undefined, { dateStyle: "medium" }).format(d);
  } catch { return String(iso); }
}

// ---------- species sprites (pixel art) ----------
// Maps a species name to a pixel-art sprite under /static/img/fish/.
// Normalize (lowercase + trim), then the FIRST matching keyword wins;
// anything unrecognized falls back to generic.png so the UI never shows a
// broken image. The table is mirrored server-side in
// app/services/species_icons.py (backs /api/species-icon/<name>) — keep the
// two in sync (the smoke test enforces this).
const SPRITE_BASE = "/static/img/fish/";
const SPRITE_FALLBACK = "generic.png";
const SPRITE_KEYWORDS = [
  ["rainbow", "rainbow-trout.png"],
  ["steelhead", "steelhead.png"],
  ["coho", "steelhead.png"],
  ["chinook", "salmon.png"],
  ["king", "salmon.png"],
  ["salmon", "salmon.png"],
  ["brown trout", "brown-trout.png"],
  ["largemouth", "largemouth-bass.png"],
  ["smallmouth", "smallmouth-bass.png"],
  ["crappie", "crappie.png"],
  ["catfish", "catfish.png"],
  ["channel", "catfish.png"],
  ["blue cat", "catfish.png"],
  ["bluegill", "bluegill.png"],
  ["sunfish", "bluegill.png"],
  ["sturgeon", "sturgeon.png"],
  ["carp", "carp.png"],
];

function speciesSprite(name) {
  const n = String(name ?? "").toLowerCase().trim();
  for (const [kw, file] of SPRITE_KEYWORDS) {
    if (n.includes(kw)) return file;
  }
  return SPRITE_FALLBACK;
}

// Inline sprite next to a species name (46x26 base; CSS scales it crisply
// with image-rendering:pixelated). Alt text = the species name.
// Deliberately NOT loading="lazy": sprites are ~800 B each, laziness buys
// nothing, and dynamically-inserted lazy images can stall unscheduled in
// some engines (verified headless-Chromium 145: panel sprites stayed
// pending in-viewport until the attribute was removed).
function spriteImg(name) {
  return `<img class="fish-sprite" src="${SPRITE_BASE + speciesSprite(name)}" ` +
    `alt="${esc(name)}" width="46" height="26">`;
}

// Lunar phase glyphs (shared by the Weather tab and trip briefings).
const PHASE_EMOJI = {
  "new moon": "🌑", "waxing crescent": "🌒", "first quarter": "🌓",
  "waxing gibbous": "🌔", "full moon": "🌕", "waning gibbous": "🌖",
  "last quarter": "🌗", "waning crescent": "🌘",
};
function phasePretty(phase) {
  return String(phase || "").split(" ").map((x) => x.charAt(0).toUpperCase() + x.slice(1)).join(" ");
}

// =============================================================================
// Live conditions: USGS headline + barometer + dismissible alerts
// (GET /api/conditions/<slug>; server-side cached 15–30 min per upstream).
// =============================================================================
const condCache = {}; // slug -> {ts, data} — short client-side memo
async function getConditions(slug, ttlMs = 60000) {
  const c = condCache[slug];
  if (c && Date.now() - c.ts < ttlMs) return c.data;
  const data = await api(`/api/conditions/${encodeURIComponent(slug)}`);
  condCache[slug] = { ts: Date.now(), data };
  return data;
}

// Dismissals persist per water as "key:signature" — while a condition
// persists its signature is constant, so a dismissed alert stays dismissed;
// a materially changed condition gets a new signature and re-fires.
const DISMISS_KEY = "ct_dismissed_alerts_v1";
function loadDismissed() {
  try { return JSON.parse(localStorage.getItem(DISMISS_KEY)) || {}; } catch { return {}; }
}
function saveDismissed(d) {
  try { localStorage.setItem(DISMISS_KEY, JSON.stringify(d)); } catch { /* private mode */ }
}
function dismissAlert(water, key, signature) {
  const d = loadDismissed();
  d[water] = d[water] || [];
  const sig = `${key}:${signature}`;
  if (!d[water].includes(sig)) d[water].push(sig);
  if (d[water].length > 100) d[water] = d[water].slice(-100); // bound growth
  saveDismissed(d);
}
function alertVisible(a, water) {
  const mine = loadDismissed()[water] || [];
  return !mine.includes(`${a.key}:${a.signature}`);
}
// One delegated listener handles every dismiss button (dashboard, weather
// panel, trip plan panels) — the enclosing strip is removed on dismiss.
document.addEventListener("click", (e) => {
  const btn = e.target.closest("[data-dismissalert]");
  if (!btn) return;
  const [water, key, sig] = (btn.getAttribute("data-dismissalert") || "").split("|");
  if (water && key && sig) dismissAlert(water, key, sig);
  const strip = btn.closest(".alert-strip");
  if (strip) strip.remove();
});

function fmtNum(n) {
  return Number(n).toLocaleString(undefined, { maximumFractionDigits: 2 });
}
function fmtAge(h) {
  if (h < 1) return "updated <1h ago";
  if (h < 48) return `updated ${Math.round(h)}h ago`;
  return `updated ${Math.round(h / 24)}d ago`;
}
function usgsLine(u) {
  if (!u) return null;
  if (u.status === "no_recent_reading") return `${esc(u.label)}: no recent USGS reading`;
  if (u.status === "no_data") return `${esc(u.label)}: USGS unavailable — no live or cached data`;
  const bits = [];
  if (u.stage_ft != null) bits.push(`stage ${fmtNum(u.stage_ft)} ft`);
  if (u.flow_cfs != null) bits.push(`${fmtNum(u.flow_cfs)} cfs`);
  if (u.temp_c != null) bits.push(`${fmtNum(u.temp_c)}°C`);
  let line = esc(u.label) + (bits.length ? " " + bits.join(" · ") : " (no reading in window)");
  if (u.qualifiers) line += ` [${esc(u.qualifiers)}]`;
  if (u.age_hours != null) line += ` · ${fmtAge(u.age_hours)}`;
  if (u.stale) line += ` <span class="stale-flag">stale</span>`;
  return line;
}
function pressureLine(p) {
  if (!p) return null;
  const d = p.delta_hpa >= 0 ? `+${p.delta_hpa}` : String(p.delta_hpa);
  return `Pressure ${Number(p.inhg).toFixed(2)} inHg (${p.hpa} hPa) · ${esc(p.trend)}` +
    (p.window_hours ? ` (${d} hPa / ${p.window_hours}h)` : "");
}
function alertsChipHtml(a, water, waterLabel) {
  return `<span class="alert-chip sev-${esc(a.severity)}">` +
    (waterLabel ? `<b>${esc(waterLabel)}</b>` : "") +
    `${esc(a.message)} ` +
    `<button class="alert-x" data-dismissalert="${esc(water)}|${esc(a.key)}|${esc(a.signature)}" aria-label="dismiss alert">×</button>` +
    `</span>`;
}
function alertsStripHtml(water, alerts, waterLabel) {
  const vis = (alerts || []).filter((a) => alertVisible(a, water));
  if (!vis.length) return "";
  return `<div class="alert-strip">${waterLabel ? `<span class="alert-title">⚠ Conditions</span>` : ""}` +
    vis.map((a) => alertsChipHtml(a, water, waterLabel)).join("") + `</div>`;
}

// Dashboard strip: alerts across ALL waters (non-critical; failures ignored).
async function loadDashAlerts() {
  const el = $("#dash-alerts");
  if (!el) return;
  try {
    const settled = await Promise.all(WATERS.map(async (w) => {
      try { return [w, await getConditions(w.slug)]; } catch { return [w, null]; }
    }));
    const chips = [];
    for (const [w, d] of settled) {
      if (!d) continue;
      for (const a of d.alerts || []) {
        if (!alertVisible(a, w.slug)) continue;
        chips.push(alertsChipHtml(a, w.slug, w.name));
      }
    }
    el.innerHTML = chips.length ? `<span class="alert-title">⚠ Conditions</span>${chips.join("")}` : "";
    el.hidden = !chips.length;
  } catch { /* dashboard alerts are non-critical */ }
}

// ---------- boot ----------
async function boot() {
  initServiceWorker();                    // PWA: SW registration (non-fatal)
  if (!navigator.onLine) setNetBanner("offline");
  [USERS, WATERS] = await Promise.all([api("/api/users"), api("/api/waters")]);
  fillSelect("#tf-user", USERS.map((u) => [u.id, u.name]));
  fillSelect("#pf-water", WATERS.map((w) => [w.slug, w.name]));
  fillSelect("#tf-water", WATERS.map((w) => [w.id, w.name]));
  fillSelect("#wf-water", WATERS.map((w) => [w.slug, w.name]));
  const today = localTodayIso(); // local, not UTC (R1-LOW)
  $("#tf-date").value = today;
  $("#pf-date").value = today;
  await loadTrips();
  loadDashAlerts();                       // non-blocking: dashboard alerts strip
  setInterval(loadDashAlerts, 5 * 60 * 1000); // refresh; server caches dominate
}

function fillSelect(sel, pairs) {
  $(sel).innerHTML = pairs.map(([v, l]) => `<option value="${escAttr(String(v))}">${esc(l)}</option>`).join("");
}

// ---------- trips ----------
async function loadTrips() {
  const trips = await api("/api/trips");
  const el = $("#trip-list");
  if (!trips.length) {
    el.innerHTML = `<div class="card meta">No trips yet — plan one above.</div>`;
    return;
  }
  el.innerHTML = trips.map((t) => `
    <div class="card trip" data-trip="${t.id}">
      <h3>${esc(t.water_name)} <span class="chip ${esc(t.status)}">${esc(t.status)}</span></h3>
      <div class="when">${esc(fmtDate(t.date))} · ${esc(t.user_name)}${t.target_species ? " · targeting " + esc(t.target_species) : ""}</div>
      ${t.notes ? `<div class="meta">${esc(t.notes)}</div>` : ""}
      <div class="catches" data-catches="${t.id}"></div>
      <div class="photo-grid" data-photos="${t.id}" hidden></div>
      <div class="inline-form" hidden data-addform="${t.id}">
        <input placeholder="species" data-f="species" required>
        <input placeholder="count" data-f="count" type="number" min="1" value="1">
        <input placeholder="lure / method" data-f="lure_or_method">
        <input placeholder="spot" data-f="spot">
        <button class="ghost" data-savecatch="${t.id}">Log catch</button>
      </div>
      <details class="plan">
        <summary>Plan — in season + regs</summary>
        <div class="plan-body" data-planbody="${t.id}" data-water="${escAttr(t.water_slug || "")}" data-date="${escAttr(t.date || "")}"></div>
      </details>
      <details class="plan briefing">
        <summary>Briefing — targets + conditions + gear</summary>
        <div class="briefing-body" data-briefing="${t.id}" data-water="${escAttr(t.water_slug || "")}" data-date="${escAttr(t.date || "")}"></div>
      </details>
      <div class="row" style="margin-top:10px">
        <button class="ghost" data-togglecatch="${t.id}">+ catch</button>
        <!-- Overflow (task t_ecd42a85): secondary actions live in a "…"
             menu — the card shows 2 primary controls (+catch, …) plus the
             two disclosure panels, not five buttons. -->
        <div class="more-wrap">
          <button class="ghost trip-more" data-more="${t.id}" aria-haspopup="true" aria-expanded="false" title="More actions">…</button>
          <div class="trip-menu" data-menu="${t.id}" hidden>
            <button class="ghost" data-photonew="${t.id}" title="Add catch photos (auto-downscaled)">📷 photos</button>
            <button class="ghost" data-openmap="${esc(t.water_slug || "")}" title="Open the spot map for this water">📍 map</button>
            <button class="ghost" data-edittrip="${t.id}">edit</button>
            <button class="danger" data-deltrip="${t.id}">delete</button>
          </div>
        </div>
      </div>
      <input type="file" accept="image/jpeg,image/png,image/webp" multiple hidden data-photoinput="${t.id}">
    </div>`).join("");
  for (const t of trips) renderCatches(t.id);
  for (const t of trips) renderPhotos(t.id);
  // <details> toggle does not bubble in Chromium — bind per node (the old
  // delegated listener never fired there; see onTripDetailsToggle).
  for (const d of el.querySelectorAll("details")) {
    d.addEventListener("toggle", onTripDetailsToggle);
  }
}

async function renderCatches(tripId) {
  const box = $(`[data-catches="${tripId}"]`);
  if (!box) return;
  let catches;
  try {
    catches = await api(`/api/catches?trip_id=${tripId}`);
  } catch (err) {
    // Mirror renderPhotos: a transient failure must not leave STALE catches
    // with no feedback — surface the error inline with a retry affordance.
    box.innerHTML = `<div class="err" style="margin-top:8px">Couldn't load catches: ${esc(err.message)}
      <button class="ghost" data-retrycatches="${tripId}" style="margin-left:8px;padding:2px 8px">retry</button></div>`;
    return;
  }
  box.innerHTML = catches.length
    ? catches.map((c) => `
      <div class="catch-row" data-catch="${c.id}">
        <span class="cnt">${c.count}×</span>
        <span><strong>${esc(c.species)}</strong>${c.lure_or_method ? " · " + esc(c.lure_or_method) : ""}${c.spot ? " · " + esc(c.spot) : ""}</span>
        <span class="meta" style="flex:1"></span>
        <button class="danger" data-delcatch="${c.id}" style="padding:2px 8px">✕</button>
      </div>`).join("")
    : `<div class="meta" style="margin-top:8px">No catches logged yet.</div>`;
}

// Full edit-trip dialog (task t_09ec0d2d): ONE modal for every editable
// field — water (<select> over the known waters, so a choice is always a
// real water), date, target species, notes, status. Replaces the old
// sequence of native blocking dialogs (banned by the wave contract: inline
// errors + modals instead). Cancel / Escape / backdrop-click resolves null
// and aborts the WHOLE edit; an empty date shows an inline error inside the
// dialog (no save, no blocking dialog).
function editTripDialog(trip) {
  return new Promise((resolve) => {
    const waterOpts = WATERS.map((w) =>
      `<option value="${escAttr(w.name)}"${String(w.id) === String(trip.water_id) ? " selected" : ""}>${esc(w.name)}</option>`
    ).join("");
    const statusOpts = ["planned", "completed", "cancelled"].map((s) =>
      `<option value="${escAttr(s)}"${s === trip.status ? " selected" : ""}>${s}</option>`
    ).join("");
    const dlg = document.createElement("div");
    dlg.className = "dlg-backdrop";
    dlg.innerHTML = `<div class="dlg" role="dialog" aria-modal="true" aria-label="Edit trip">
      <h3 style="margin-top:0">Edit trip</h3>
      <form data-dlg-form>
        <label class="meta" for="dlg-water">Water</label>
        <select id="dlg-water">${waterOpts}</select>
        <label class="meta" for="dlg-date">Date</label>
        <input id="dlg-date" type="date" value="${escAttr(trip.date || "")}">
        <label class="meta" for="dlg-species">Target species</label>
        <input id="dlg-species" type="text" value="${escAttr(trip.target_species || "")}" placeholder="(optional)">
        <label class="meta" for="dlg-notes">Notes</label>
        <textarea id="dlg-notes" rows="2" placeholder="(optional)">${esc(trip.notes || "")}</textarea>
        <label class="meta" for="dlg-status">Status</label>
        <select id="dlg-status">${statusOpts}</select>
        <div class="err" data-dlg-error role="alert" hidden></div>
        <div class="dlg-actions">
          <button type="button" class="ghost" data-dlg-cancel>Cancel</button>
          <button type="submit" class="btn">Save</button>
        </div>
      </form>
    </div>`;
    document.body.appendChild(dlg);
    $("#dlg-date").focus();
    const releaseTrap = trapFocus(dlg);
    let done = false;
    const close = (v) => {
      if (done) return;
      done = true;
      document.removeEventListener("keydown", onKey, true);
      releaseTrap();
      dlg.remove();
      resolve(v);
    };
    const onKey = (e) => { if (e.key === "Escape") close(null); };
    document.addEventListener("keydown", onKey, true);
    dlg.querySelector("[data-dlg-cancel]").addEventListener("click", () => close(null));
    dlg.addEventListener("click", (e) => { if (e.target === dlg) close(null); });
    dlg.querySelector("[data-dlg-form]").addEventListener("submit", (e) => {
      e.preventDefault();
      const date = $("#dlg-date").value;
      const errEl = dlg.querySelector("[data-dlg-error]");
      if (!date) {
        errEl.textContent = "Pick a date (or Cancel to abort the edit).";
        errEl.hidden = false;
        $("#dlg-date").focus();
        return;
      }
      errEl.hidden = true;
      close({
        water_name: $("#dlg-water").value,
        date,
        species: $("#dlg-species").value.trim(),
        notes: $("#dlg-notes").value.trim(),
        status: $("#dlg-status").value,
      });
    });
  });
}

$("#trip-list").addEventListener("click", async (e) => {
  const thumb = e.target.closest("[data-phoview]");
  if (thumb) {
    openLightbox(thumb.dataset.phoview, thumb.dataset.photoid, thumb.dataset.tripid);
    return;
  }
  const t = e.target.closest("button");
  if (!t) return;
  // "…" overflow toggle (task t_ecd42a85): open this card's menu, close the
  // others. Menu items fall through to the normal branches below.
  if (t.dataset.more) {
    const menu = $(`[data-menu="${t.dataset.more}"]`);
    if (!menu) return;
    const wasHidden = menu.hidden;
    closeTripMenus();
    if (wasHidden) {
      menu.hidden = false;
      t.setAttribute("aria-expanded", "true");
    }
    return;
  }
  if (t.closest(".trip-menu")) closeTripMenus(); // acting from the menu: close it
  if (t.dataset.retrycatches) {
    renderCatches(t.dataset.retrycatches);
  } else if (t.dataset.togglecatch) {
    $(`[data-addform="${t.dataset.togglecatch}"]`).toggleAttribute("hidden");
  } else if (t.dataset.savecatch) {
    const form = $(`[data-addform="${t.dataset.savecatch}"]`);
    const body = {};
    form.querySelectorAll("[data-f]").forEach((i) => (body[i.dataset.f] = i.value));
    body.count = parseInt(body.count || "1", 10);
    body.trip_id = parseInt(t.dataset.savecatch, 10);
    try {
      await api("/api/catches", { method: "POST", body: JSON.stringify(body) });
      form.setAttribute("hidden", "");
      form.querySelectorAll("input").forEach((i) => (i.value = i.type === "number" ? "1" : ""));
      await renderCatches(body.trip_id);
    } catch (err) { inlineError(form, "Failed to log catch: " + err.message); }
  } else if (t.dataset.delcatch) {
    try {
      const id = t.dataset.delcatch;
      const tripId = t.closest(".trip").dataset.trip;
      await api(`/api/catches/${id}`, { method: "DELETE" });
      await renderCatches(tripId);
    } catch (err) { inlineError(t.closest(".trip"), "Failed to delete catch: " + err.message); }
  } else if (t.dataset.deltrip) {
    if (!armConfirm(t, "really delete?")) {
      // Arming click: the menu closed above — reopen it so the armed item
      // stays reachable for the confirming click.
      const menu = t.closest(".trip-menu");
      if (menu) menu.hidden = false;
      return;
    }
    try {
      await api(`/api/trips/${t.dataset.deltrip}`, { method: "DELETE" });
      await loadTrips();
    } catch (err) { inlineError(t.closest(".trip"), "Failed to delete trip: " + err.message); }
  } else if (t.dataset.photonew) {
    const inp = $(`[data-photoinput="${t.dataset.photonew}"]`);
    if (inp) inp.click();
  } else if (t.dataset.openmap) {
    openMapForWater(t.dataset.openmap);
  } else if (t.dataset.edittrip) {
    try {
      const trip = (await api(`/api/trips/${t.dataset.edittrip}`));
      // One modal for the whole edit (task t_09ec0d2d): water + date +
      // species + notes + status; Cancel/Escape aborts, no blocking dialogs.
      const r = await editTripDialog(trip);
      if (r === null) return;
      await api(`/api/trips/${trip.id}`, {
        method: "PATCH",
        body: JSON.stringify({
          water_id: WATERS.find((w) => w.name === r.water_name)?.id ?? trip.water_id,
          date: r.date, target_species: r.species || null, notes: r.notes || null,
          status: ["planned", "completed", "cancelled"].includes(r.status) ? r.status : trip.status,
        }),
      });
      purgePlanCache(trip.id);  // water/date may have changed — stale plan is useless
      purgeBriefCache(trip.id); // …and a stale briefing is worse
      await loadTrips();
    } catch (err) { inlineError(t.closest(".trip"), "Failed to save trip: " + err.message); }
  } else if (t.dataset.planretry) {
    const body = t.closest("details:not(.briefing)")?.querySelector(".plan-body");
    if (body) loadPlanFor(body);
  } else if (t.dataset.briefretry) {
    const body = t.closest("details.briefing")?.querySelector(".briefing-body");
    if (body) loadBriefingFor(body);
  }
});

// Close every open trip-card overflow menu (outside-click + Escape).
function closeTripMenus() {
  for (const m of $$(".trip-menu")) m.hidden = true;
  for (const b of $$("[data-more]")) b.setAttribute("aria-expanded", "false");
}
document.addEventListener("click", (e) => {
  if (!e.target.closest(".more-wrap")) closeTripMenus();
});
document.addEventListener("keydown", (e) => {
  if (e.key === "Escape") closeTripMenus();
});

// ---------- trip plan panel (lazy "in season + regs" per card) ----------
// Offline-by-design: live_weather=false (future-dated trips have no forecast;
// the Plan tab remains the live-snapshot surface). Plans are fetched only on
// first expand of a card, never in bulk on page load. The cache key includes
// water_slug + date, so an edited trip misses the cache and refetches; the
// edit handler also purges the trip's entries explicitly.
const PLAN_CACHE = new Map();

function planKey(tripId, waterSlug, dateStr) {
  return `${tripId}|${waterSlug}|${dateStr}`;
}

function purgePlanCache(tripId) {
  for (const k of PLAN_CACHE.keys()) {
    if (k.startsWith(tripId + "|")) PLAN_CACHE.delete(k);
  }
}

function renderPlanBody(body, p) {
  const top3 = (p.suggestions || []).slice(0, 3);
  const top = top3[0];
  let html = "";
  if (top3.length) {
    html += `<div class="plan-picks">${top3.map((s, i) =>
      `${i + 1}. ${spriteImg(s.species)}<strong>${esc(s.species)}</strong> <span class="meta">(${esc(s.activity)})</span>`
    ).join("<br>")}</div>`;
  }
  if (top && top.limits) {
    html += `<div class="plan-reg"><strong>Regs — ${esc(top.species)}:</strong> ${esc(top.limits)}${
      top.limits_authority ? ` <span class="meta">(${esc(top.limits_authority)})</span>` : ""}</div>`;
  }
  const special = (p.regs || {}).special_regs;
  if (special) html += `<div class="plan-reg"><strong>Special:</strong> ${esc(special)}</div>`;
  html += regsStampHtml(p.regs_meta);
  if (p.winter_targeting) {
    const wt = p.winter_targeting;
    const qual = wt.focus_note ? ` <span class="meta">(${esc(wt.focus_note)})</span>` : "";
    html += `<div class="plan-winter">❄ <strong>Winter focus:</strong> ${esc(wt.focus)}${qual} ` +
      `<span class="meta">— ${esc(wt.why)}</span></div>`;
  }
  if (p.stocking) {
    const prog = (p.stocking.programs || [])[0];
    const bits = [];
    if (prog) bits.push(`<strong>${esc(prog.program)}:</strong> ${esc(prog.detail)}`);
    if (p.stocking.advice) bits.push(esc(p.stocking.advice));
    if (bits.length) html += `<div class="plan-stock">🐟 <strong>Stocking:</strong> ${bits.join(" ")}</div>`;
  }
  if (p.kayak) {
    html += `<div class="plan-kayak"><span class="kbadge ${esc(p.kayak.level)}" ` +
      `title="${escAttr(p.kayak.reason)}">${esc(p.kayak.flag)}</span></div>`;
  }
  if (!html) html = `<div class="meta">No plan data for this water.</div>`;
  body.innerHTML = html;
  body.dataset.state = "done";
}

async function loadPlanFor(body) {
  const key = planKey(body.dataset.planbody, body.dataset.water, body.dataset.date);
  const cached = PLAN_CACHE.get(key);
  if (cached) { renderPlanBody(body, cached); return; }
  body.dataset.state = "loading";
  body.innerHTML = `<div class="meta">Building plan…</div>`;
  try {
    const q = new URLSearchParams({
      water_slug: body.dataset.water,
      date: body.dataset.date,
      live_weather: "false",
    });
    const p = await api("/api/recommend?" + q.toString());
    PLAN_CACHE.set(key, p);
    renderPlanBody(body, p);
    // Lazy live-conditions alerts strip (best-effort; server-cached).
    try {
      const cd = await getConditions(body.dataset.water);
      const strip = alertsStripHtml(body.dataset.water, cd && cd.alerts, null);
      if (strip) body.insertAdjacentHTML("afterbegin", strip);
    } catch { /* non-critical */ }
  } catch (err) {
    body.dataset.state = "error";
    body.innerHTML = `<div class="err">Plan failed: ${esc(err.message)} ` +
      `<button class="ghost" data-planretry="${body.dataset.planbody}" style="margin-left:8px">Retry</button></div>`;
  }
}

// ---------- trip briefing (lazy consolidated plan + conditions + gear) ------
// One GET /api/trips/<id>/briefing per card, fetched on first expand and
// cached (key = trip|water|date, so an edited trip refetches; the edit
// handler also purges the trip's entries explicitly).
const BRIEF_CACHE = new Map();

function briefKey(tripId, waterSlug, dateStr) {
  return `brief|${tripId}|${waterSlug}|${dateStr}`;
}

function purgeBriefCache(tripId) {
  for (const k of BRIEF_CACHE.keys()) {
    if (k.startsWith(`brief|${tripId}|`)) BRIEF_CACHE.delete(k);
  }
}

function renderBriefing(body, b) {
  const plan = b.plan || {}, conds = b.conditions || {}, gear = b.gear || {};
  let html = "";

  // --- Synthesized verdict (task t_2da2286a): deterministic GO/CAUTION
  // headline, computed server-side from the existing signals (kayak level +
  // severe-wind band + high flow + road contingency). Rendered first.
  const vd = b.verdict || {};
  if (vd.line) {
    html += `<div class="bf-verdict ${esc(String(vd.level || "go").toLowerCase())}">` +
      `<strong>${esc(vd.line)}</strong></div>`;
  }

  // --- Target: species (with sprites) + regs summary + tactics/windows ---
  html += `<div class="bf-block"><h4>🎯 Target</h4>`;
  const sp = plan.species || [];
  html += sp.length
    ? `<div class="plan-picks">${sp.map((s, i) =>
      `${i + 1}. ${spriteImg(s.name)}<strong>${esc(s.name)}</strong> <span class="meta">(${esc(s.activity || "?")})</span>`
    ).join("<br>")}</div>`
    : `<div class="meta">No target suggestions.</div>`;
  const regsRows = (plan.regs && plan.regs.species) || [];
  if (regsRows.length) {
    html += `<div class="bf-reg">${regsRows.slice(0, 3).map((r) => {
      const lim = [];
      if (r.daily_bag != null) lim.push(`${r.daily_bag}/day`);
      if (r.possession != null) lim.push(`${r.possession} possess`);
      if (r.size_limit && r.size_limit !== "none") lim.push(r.size_limit);
      return `<span class="chip">${esc(r.species)}${lim.length ? " — " + esc(lim.join(", ")) : ""}</span>`;
    }).join("")}</div>`;
    if (plan.regs.special_regs) html += `<div class="meta">Special: ${esc(plan.regs.special_regs)}</div>`;
  }
  html += regsStampHtml(plan.regs_meta);
  const tac = plan.tactics;
  if (tac) {
    html += `<div class="bf-tac">`;
    if (tac.rod) html += `<div><strong>Rig:</strong> ${esc(tac.rod)}</div>`;
    if ((tac.lures || []).length) html += `<div><strong>Lures:</strong> ${esc(tac.lures.join("; "))}</div>`;
    if (tac.lines) html += `<div><strong>Line:</strong> ${esc(tac.lines)}</div>`;
    if ((tac.tips || []).length) html += `<div class="meta">${tac.tips.slice(0, 3).map(esc).join(" ")}</div>`;
    html += `</div>`;
  }
  if (plan.kayak && plan.kayak.flag) {
    html += `<div class="plan-kayak"><span class="kbadge ${esc(plan.kayak.level)}" ` +
      `title="${escAttr(plan.kayak.reason || "")}">${esc(plan.kayak.flag)}</span></div>`;
  }
  html += `</div>`;

  // --- Conditions: weather + water level/flow + pressure + lunar ---
  const wxd = conds.weather || {};
  const lines = [];
  if (wxd.temp_min_f != null && wxd.temp_max_f != null) {
    lines.push(`Temp ${Math.round(wxd.temp_min_f)}–${Math.round(wxd.temp_max_f)}°F`);
  }
  if (wxd.wind_peak_mph != null) lines.push(`wind peak ${Math.round(wxd.wind_peak_mph)} mph`);
  if (wxd.precip_prob_max_pct != null) lines.push(`rain up to ${Math.round(wxd.precip_prob_max_pct)}%`);
  const sunUp = fmtClockLocal(wxd.sunrise), sunDown = fmtClockLocal(wxd.sunset);
  if (sunUp || sunDown) {
    lines.push([sunUp ? `☀️ ${sunUp}` : "", sunDown ? `🌇 ${sunDown}` : ""].filter(Boolean).join(" · "));
  }
  const pr = conds.pressure;
  if (pr && pr.inhg != null) {
    lines.push(`Pressure ${Number(pr.inhg).toFixed(2)} inHg (${pr.hpa} hPa) · ${esc(pr.trend)}`);
  }
  // Lunar: demoted to a COLLAPSIBLE "extra" (task t_fc2254e4). Display-only,
  // less prominent — full prominence lent it false scientific weight. Kept
  // (folded, at the end of the conditions) because the user wants lunar shown.
  const ln = conds.lunar;
  let lunarDetail = "";
  if (ln && ln.phase) {
    const pctTxt = ln.illumination_pct != null ? `${Math.round(ln.illumination_pct)}% lit` : "";
    lunarDetail =
      `<details class="lunar-extra">` +
      `<summary>${PHASE_EMOJI[ln.phase] || "🌙"} ${phasePretty(ln.phase)} <span class="meta">· extra</span></summary>` +
      `<div class="meta">${pctTxt ? pctTxt + " · " : ""}display-only — not a forecast input</div>` +
      `</details>`;
  }
  for (const [view, fallback] of [[conds.water_level, "Water level"], [conds.flow, "Flow"]]) {
    if (!view) continue;
    if (view.value != null) {
      lines.push(`${esc(view.label || fallback)}: ${fmtNum(view.value)} ${esc(view.unit || "")}` +
        (view.stale ? " <span class=\"stale\">(stale)</span>" : ""));
    } else if (view.status === "no_recent_reading" || view.status === "no_data") {
      lines.push(`${esc(view.label || fallback)}: no recent USGS reading`);
    }
  }
  if (wxd.horizon === "last_known") {
    lines.push(`<span class="stale">past date — latest snapshot (${esc(conds.date || "")})</span>`);
  }
  html += `<div class="bf-block"><h4>🌦 Conditions${wxd.horizon ? ` <span class="meta">· ${esc(wxd.horizon)}</span>` : ""}</h4>`;
  html += lines.length
    ? lines.map((l) => `<div class="bf-cond-line">${l}</div>`).join("")
    : `<div class="meta">No condition data (upstreams unavailable).</div>`;
  html += lunarDetail;
  html += `</div>`;

  // --- Bring: base gear checklist + conditional items highlighted ---
  const base = gear.base || [], cond = gear.conditional || [];
  html += `<div class="bf-block"><h4>🎒 Bring</h4>`;
  html += `<div class="bf-base">${base.length
    ? base.map((i) => `<span class="chip">${esc(i)}</span>`).join("")
    : `<span class="meta">No gear on file.</span>`}</div>`;
  html += cond.length
    ? `<div class="bf-cond-list">${cond.map((c) =>
      `<div class="bf-cond-item"><strong>${esc(c.item)}</strong><span class="reason">${esc(c.reason)}</span></div>`
    ).join("")}</div>`
    : `<div class="meta">No condition-triggered additions.</div>`;
  html += `</div>`;

  body.innerHTML = html;
  body.dataset.state = "done";
}

async function loadBriefingFor(body) {
  const key = briefKey(body.dataset.briefing, body.dataset.water, body.dataset.date);
  const cached = BRIEF_CACHE.get(key);
  if (cached) { renderBriefing(body, cached); return; }
  body.dataset.state = "loading";
  body.innerHTML = `<div class="meta">Building briefing…</div>`;
  try {
    const b = await api(`/api/trips/${body.dataset.briefing}/briefing`);
    BRIEF_CACHE.set(key, b);
    renderBriefing(body, b);
  } catch (err) {
    body.dataset.state = "error";
    body.innerHTML = `<div class="err">Briefing failed: ${esc(err.message)} ` +
      `<button class="ghost" data-briefretry="${body.dataset.briefing}" style="margin-left:8px">Retry</button></div>`;
  }
}

// <details> toggle handler for trip cards. Bound PER-NODE at render time
// (see loadTrips): Chromium does NOT bubble the 'toggle' event (verified
// 2026-11-27 on HeadlessChrome 145 — a listener on the details fires, a
// bubble listener on an ancestor does not), so a delegated listener on
// #trip-list never fires there and the Plan/Briefing panels would stay
// permanently empty.
function onTripDetailsToggle(e) {
  const el = e.target instanceof Element ? e.target : null;
  const det = el ? el.closest("details") : null;
  if (!det || !det.open) return;
  // Briefing panel: lazy fetch of the consolidated plan+conditions+gear.
  if (det.classList.contains("briefing")) {
    const body = det.querySelector(".briefing-body");
    if (!body || body.dataset.state === "loading" || body.dataset.state === "done") return;
    if (!body.dataset.water) {
      body.dataset.state = "error";
      body.innerHTML = `<div class="err">No water on this trip — set a water to get a briefing.</div>`;
      return;
    }
    loadBriefingFor(body);
    return;
  }
  if (!det.classList.contains("plan")) return;
  const body = det.querySelector(".plan-body");
  if (!body || body.dataset.state === "loading" || body.dataset.state === "done") return;
  if (!body.dataset.water) {
    body.dataset.state = "error";
    body.innerHTML = `<div class="err">No water on this trip — set a water to see the plan.</div>`;
    return;
  }
  loadPlanFor(body);
}

$("#trip-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  const body = {
    user_id: parseInt($("#tf-user").value, 10),
    water_id: parseInt($("#tf-water").value, 10),
    date: $("#tf-date").value,
    target_species: $("#tf-species").value.trim() || null,
    notes: $("#tf-notes").value.trim() || null,
    status: $("#tf-status").value,
  };
  try {
    await api("/api/trips", { method: "POST", body: JSON.stringify(body) });
    $("#tf-species").value = ""; $("#tf-notes").value = "";
    await loadTrips();
  } catch (err) { inlineError($("#trip-form"), "Failed to add trip: " + err.message); }
});

// Photo uploads: hidden <input type=file> per trip card (opened by the 📷
// button). Files are downscaled client-side (canvas, ≤1600px longest edge)
// before the multipart POST, keeping storage on the data volume sane.
$("#trip-list").addEventListener("change", async (e) => {
  const inp = e.target.closest("[data-photoinput]");
  if (!inp) return;
  const files = Array.from(inp.files || []);
  inp.value = "";
  if (!files.length) return;
  await uploadPhotos(parseInt(inp.dataset.photoinput, 10), files);
});

// ============================================================================
// Catch photos — grid, downscale, upload, lightbox
// ============================================================================
const PHOTO_MAX_EDGE = 1600; // px, longest edge after client-side downscale

/** Prepare one file for upload: downscale big images via canvas; pass small
 *  originals through untouched (keeps png/webp lossless). */
function preparePhoto(file) {
  return new Promise((resolve, reject) => {
    const url = URL.createObjectURL(file);
    const img = new Image();
    img.onload = () => {
      const longest = Math.max(img.naturalWidth, img.naturalHeight);
      if (longest <= PHOTO_MAX_EDGE && file.size <= 1.5 * 1024 * 1024) {
        URL.revokeObjectURL(url);
        resolve(file);
        return;
      }
      const scale = PHOTO_MAX_EDGE / longest;
      const w = Math.max(1, Math.round(img.naturalWidth * scale));
      const h = Math.max(1, Math.round(img.naturalHeight * scale));
      const canvas = document.createElement("canvas");
      canvas.width = w;
      canvas.height = h;
      canvas.getContext("2d").drawImage(img, 0, 0, w, h);
      URL.revokeObjectURL(url);
      canvas.toBlob((blob) => {
        if (!blob) reject(new Error("could not re-encode image"));
        else resolve(blob);
      }, "image/jpeg", 0.85);
    };
    img.onerror = () => { URL.revokeObjectURL(url); reject(new Error("unreadable image")); };
    img.src = url;
  });
}

function photoFileName(file, blob) {
  if (blob === file) return file.name || "photo.jpg";
  return (file.name || "photo").replace(/\.[^.]*$/, "") + ".jpg";
}

async function uploadPhotos(tripId, files) {
  let ok = 0;
  for (const file of files) {
    try {
      const blob = await preparePhoto(file);
      const fd = new FormData();
      fd.append("file", blob, photoFileName(file, blob));
      const r = await fetch(`/api/trips/${tripId}/photos`, { method: "POST", body: fd });
      if (!r.ok) {
        let detail = r.statusText;
        try {
          const b = await r.json();
          if (typeof b.detail === "string") detail = b.detail;
        } catch { /* keep statusText */ }
        throw new Error(detail);
      }
      ok++;
      // Raw fetch above bypasses api()'s hook: the photo list lives under
      // the trips family — drop it so renderPhotos() below sees the upload.
      invalidateApiFamily("/api/trips");
    } catch (err) {
      inlineError($(`[data-trip="${tripId}"]`) || document.body,
        `Photo "${file.name}" failed: ${err.message}`);
    }
  }
  if (ok) await renderPhotos(tripId);
}

async function renderPhotos(tripId) {
  const box = $(`[data-photos="${tripId}"]`);
  if (!box) return;
  let photos = [];
  try {
    photos = await api(`/api/trips/${tripId}/photos`);
  } catch { return; } // grid stays empty; never break the trip list
  box.innerHTML = photos.length
    ? photos.map((p) =>
        `<img class="photo-thumb" src="${esc(p.url)}" loading="lazy" alt="catch photo"
           data-phoview="${esc(p.url)}" data-photoid="${esc(p.id)}" data-tripid="${tripId}">`
      ).join("")
    : "";
  box.hidden = !photos.length;
}

let lightboxTrap = null; // focus-trap release fn for the lightbox overlay (R1-MED)

function openLightbox(url, photoId, tripId) {
  let ov = $("#lightbox");
  if (!ov) {
    ov = document.createElement("div");
    ov.id = "lightbox";
    ov.className = "lightbox hidden";
    ov.innerHTML = `
      <div class="lightbox-inner">
        <img id="lightbox-img" alt="catch photo">
        <div class="lightbox-bar">
          <span class="meta">esc or click outside to close</span>
          <span class="spacer" style="flex:1"></span>
          <button id="lightbox-del" class="danger">delete</button>
          <button id="lightbox-close" class="ghost">close</button>
        </div>
      </div>`;
    document.body.appendChild(ov);
    ov.addEventListener("click", (e) => { if (e.target === ov) closeLightbox(); });
    $("#lightbox-close").addEventListener("click", closeLightbox);
    $("#lightbox-del").addEventListener("click", async () => {
      const img = $("#lightbox-img");
      const id = img.dataset.photoid;
      const tid = img.dataset.tripid;
      if (!id || !armConfirm($("#lightbox-del"), "really delete?")) return;
      try {
        await api(`/api/photos/${id}`, { method: "DELETE" });
        closeLightbox();
        if (tid) renderPhotos(parseInt(tid, 10));
      } catch (err) { inlineError($(".lightbox-bar"), "Failed to delete photo: " + err.message); }
    });
  }
  const img = $("#lightbox-img");
  img.src = url;
  img.dataset.photoid = photoId || "";
  img.dataset.tripid = tripId || "";
  ov.classList.remove("hidden");
  if (lightboxTrap) lightboxTrap(); // re-open: drop the stale trap first
  lightboxTrap = trapFocus(ov);
}

function closeLightbox() {
  const ov = $("#lightbox");
  if (!ov) return;
  ov.classList.add("hidden");
  if (lightboxTrap) { lightboxTrap(); lightboxTrap = null; }
  const img = $("#lightbox-img");
  if (img) img.removeAttribute("src");
}

document.addEventListener("keydown", (e) => {
  if (e.key === "Escape") closeLightbox();
});

// ============================================================================
// Productive-spot map — Leaflet (CDN) + OSM tiles
// Offline posture: if the CDN script fails to load (typeof L === "undefined")
// or tiles can't be fetched, the map degrades to a note + the text spot list
// below it. The app never blocks on the map. Base-map tiles are INTENTIONALLY
// not cached by the service worker (task t_fc2254e4): tile URLs are
// high-cardinality (zoom × pan) and caching them would balloon the SW cache
// for marginal benefit — the "map tiles need a connection" chip documents the
// limitation instead.
// ============================================================================
const LEAFLET_IMG_BASE = "https://cdnjs.cloudflare.com/ajax/libs/leaflet/1.9.4/images/";
const MAP = { map: null, water: null, adding: false, markers: [], waterLayer: null, waterMarker: null, waterBounds: null, hasFootprint: false, tilesOk: 0, watchdog: null };

function mapWater() {
  return WATERS.find((w) => w.slug === $("#mp-water").value) || null;
}

function mapAvailable() {
  return typeof L !== "undefined";
}

function setMapNote(html) {
  const el = $("#mp-note");
  if (!el) return;
  el.innerHTML = html;
  el.hidden = !html;
}

function setTilesNote(unavailable) {
  let chip = $("#mp-tilechip");
  if (unavailable) {
    if (!chip) {
      chip = document.createElement("div");
      chip.id = "mp-tilechip";
      chip.className = "map-tilechip";
      chip.textContent = "map tiles need a connection (not cached offline) — spots still work";
      $("#mp-map").appendChild(chip);
    }
  } else if (chip) {
    chip.remove();
  }
}

// ----------------------------------------------------------------------------
// Water-body indicator (task t_3e3437bb): the water itself is marked — a blue
// water-drop marker + a translucent footprint (L.circle for radius_km waters,
// a channel-following ribbon for extent waters carrying extent.path, else a
// chord ellipse between the endpoints) — so a water with zero spots still
// shows WHERE the water is. All of this lives behind mapAvailable()/MAP.map
// guards: if Leaflet/tiles are gone the text spot list below still works and
// the indicator simply doesn't render.
// ----------------------------------------------------------------------------
// Lazy memoized divIcon — MUST NOT be built at top level: if the Leaflet CDN
// script failed to load (offline), `L` is undefined and a top-level
// L.divIcon() call would throw and kill the whole app script, destroying the
// degraded text-list path. drawWaterIndicator() only runs when the map is up.
let _waterDropIcon = null;
function waterDropIcon() {
  if (!_waterDropIcon) {
    _waterDropIcon = L.divIcon({
      className: "water-drop",
      html:
        "<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 24 24' width='30' height='30'>" +
        "<path d='M12 2C12 2 5 10.6 5 15.2a7 7 0 0 0 14 0C19 10.6 12 2 12 2Z' " +
        "fill='#2f7fd0' stroke='#ffffff' stroke-width='1.6'/></svg>",
      iconSize: [30, 30],
      iconAnchor: [15, 28], // bottom tip of the drop
      tooltipAnchor: [0, -26],
      popupAnchor: [0, -26],
    });
  }
  return _waterDropIcon;
}

// Initial bearing p1→p2 in degrees clockwise from true north — feeds the
// chord-ellipse fallback so its major axis follows the river reach.
function bearingDeg(p1, p2) {
  const rad = Math.PI / 180;
  const φ1 = p1.lat * rad, φ2 = p2.lat * rad;
  const Δλ = (p2.lng - p1.lng) * rad;
  const y = Math.sin(Δλ) * Math.cos(φ2);
  const x = Math.cos(φ1) * Math.sin(φ2) - Math.sin(φ1) * Math.cos(φ2) * Math.cos(Δλ);
  return (Math.atan2(y, x) / rad + 360) % 360;
}

// Leaflet core ships no ellipse factory (only circle/polygon/rectangle), so
// the river-reach footprint is synthesized: a sampled ring of an ellipse
// whose major axis follows the a→b bearing. Pure lat/lng math — no map
// needed, and getBounds() works on the resulting polygon.
function ellipsePolygon(center, radiusXM, radiusYM, bearing, style, samples) {
  const n = samples || 64;
  const br = bearing * Math.PI / 180;
  const eMaj = Math.sin(br), nMaj = Math.cos(br); // major axis unit vector (E, N)
  const eMin = nMaj, nMin = -eMaj;                 // minor axis, perpendicular
  const M_PER_DEG_LAT = 111320;
  const mPerDegLng = M_PER_DEG_LAT * Math.cos(center.lat * Math.PI / 180);
  const pts = [];
  for (let i = 0; i < n; i++) {
    const t = (i / n) * 2 * Math.PI;
    const c = Math.cos(t), s = Math.sin(t);
    const eastM = radiusXM * c * eMaj + radiusYM * s * eMin;
    const northM = radiusXM * c * nMaj + radiusYM * s * nMin;
    pts.push([center.lat + northM / M_PER_DEG_LAT, center.lng + eastM / mPerDegLng]);
  }
  return L.polygon(pts, style);
}

// Translucent footprint layer, or null when the water carries neither
// radius_km nor a valid extent (degrade to marker-only, never crash).
function waterFootprint(w) {
  // interactive:false on every footprint geometry (task t_09ec0d2d): the
  // footprint is pure decoration — the DROP MARKER carries the tooltip and
  // popup. Interactive vectors swallow map clicks, which broke click-to-add
  // spot over the water itself (the lake center is exactly where a user
  // aims). Non-interactive lets clicks fall through to the map.
  const style = {
    color: "#2f7fd0", weight: 1.5, opacity: 0.65,
    fillColor: "#2f7fd0", fillOpacity: 0.22,
    interactive: false,
  };
  const ex = w.extent;
  if (ex && Array.isArray(ex.a) && Array.isArray(ex.b) && ex.a.length === 2 && ex.b.length === 2) {
    // Preferred: a ribbon along the ACTUAL channel — extent.path is the OSM
    // river line between the legal endpoints, so the footprint hugs the
    // water instead of cutting across meanders. Constant pixel width reads as
    // a river ribbon at any zoom.
    if (Array.isArray(ex.path) && ex.path.length >= 2 &&
        ex.path.every((p) => Array.isArray(p) && p.length === 2 &&
          Number.isFinite(p[0]) && Number.isFinite(p[1]))) {
      return L.polyline(ex.path, {
        color: "#2f7fd0", weight: 16, opacity: 0.5,
        lineJoin: "round", lineCap: "round",
        interactive: false,
      });
    }
    // Fallback: chord ellipse between the endpoints (average the endpoints
    // for the center — accurate at reach scale).
    const a = L.latLng(ex.a[0], ex.a[1]);
    const b = L.latLng(ex.b[0], ex.b[1]);
    const center = L.latLng((a.lat + b.lat) / 2, (a.lng + b.lng) / 2);
    return ellipsePolygon(
      center,
      Math.max(a.distanceTo(b) / 2, 500),
      ((Number(ex.width_km) || 1) * 1000) / 2,
      bearingDeg(a, b),
      style,
    );
  }
  if (w.radius_km) {
    return L.circle([w.lat, w.lon], { radius: w.radius_km * 1000, ...style });
  }
  return null;
}

// Feature group holding the labeled water marker + footprint. The group is
// added to the map HERE, before bounds are read: L.Circle.getBounds() reads
// this._map.layerPointToLatLng, so a detached layer throws
// "Cannot read properties of undefined (reading 'layerPointToLatLng')" and
// would kill the whole render (map block AND the text spot list below it).
function drawWaterIndicator(w, map) {
  const group = L.featureGroup();
  const fp = waterFootprint(w);
  if (fp) fp.addTo(group);
  const mk = L.marker([w.lat, w.lon], { icon: waterDropIcon(), zIndexOffset: 500 });
  // Visible NAME LABEL (task t_ecd42a85): permanent tooltip, so the map
  // always says which water body you're looking at — no hover required.
  mk.bindTooltip(w.name, { direction: "top", className: "water-label", permanent: true, opacity: 1 });
  mk.bindPopup(`<b>${esc(w.name)}</b><br><span style="opacity:.7">${w.lat}, ${w.lon}</span>`);
  mk.addTo(group);
  group.addTo(map);
  return { group, marker: mk, bounds: fp ? fp.getBounds() : L.latLngBounds([[w.lat, w.lon]]), hasFootprint: !!fp };
}

// Add-mode marker passthrough (task t_09ec0d2d): the water-drop marker sits
// at the water's center — exactly where a user aims when dropping a spot.
// Interactive markers swallow the click (opening the popup instead), so in
// adding mode the marker's DOM element ignores pointers and the click falls
// through to the map's click handler. Restored on exit (popup works again).
function applyAddingModeToMarker() {
  const el = MAP.waterMarker ? MAP.waterMarker.getElement() : null;
  if (el) el.style.pointerEvents = MAP.adding ? "none" : "";
}

// ----------------------------------------------------------------------------
// Per-water framing (task t_ecd42a85): fitBounds on a small lake's footprint
// settles at REGIONAL zoom in the short map container — the vertical fit
// dominates, and maxZoom is a CAP, not a floor. Framing is therefore computed
// explicitly: the max zoom at which the (padded) footprint fits, RAISED to a
// size-based floor — the water's longest dimension must span at least half
// the container's shorter side, so Collins (~0.7 km) frames at lake scale
// (z15–16) instead of ~14. "Focus water" flies to exactly this framing.
// ----------------------------------------------------------------------------
// Max zoom at which the bounds fit inside the container — analytic solution
// of Leaflet's getBoundsZoom(bounds, false), no map-state dependency.
// Point (degenerate) bounds return a big finite zoom; callers cap it.
function zoomForBounds(bounds, map) {
  const size = map.getSize();
  if (!size.x || !size.y) return 12;
  const nw = bounds.getNorthWest(), se = bounds.getSouthEast();
  const cy = ((nw.lat + se.lat) / 2) * Math.PI / 180;
  const mLat = 111320;
  const mLng = mLat * Math.cos(cy);
  const hM = Math.abs(nw.lat - se.lat) * mLat;
  const wM = Math.abs(nw.lng - se.lng) * mLng;
  if (hM < 1 && wM < 1) return 18;
  const mppMin = Math.max(hM / size.y, wM / size.x); // min m/px that fits
  // Leaflet: m/px(z) = 156543.03 · cos(φ) / 2^z  ⇒  z = log2(156543.03·cos(φ)/mppMin).
  // (Gate review R1-MED: cos was on the wrong side — dividing by it
  // over-zoomed ~0.7 levels at 39°N.)
  const z = Math.log2((156543.03 * Math.cos(cy)) / mppMin);
  return Number.isFinite(z) ? z : 12;
}

// Size-based MINIMUM zoom floor: the water's longest dimension spans at
// least ~half the container's shorter side (lake scale, not regional).
// Marker-only waters (no footprint geometry) fall back to a small-lake
// default so they still frame sensibly. Clamped to [10, 17].
function waterFloorZoom(w, map) {
  let dM = null;
  if (MAP.waterBounds) {
    const b = MAP.waterBounds;
    const cy = (b.getCenter().lat * Math.PI) / 180;
    dM = Math.max(
      Math.abs(b.getNorthWest().lat - b.getSouthEast().lat) * 111320,
      Math.abs(b.getNorthWest().lng - b.getSouthEast().lng) * 111320 * Math.cos(cy),
    );
  }
  if (dM == null && w.radius_km) dM = 2 * w.radius_km * 1000;
  dM = Math.max(Number(dM) || 500, 50);
  const size = map.getSize();
  const minPx = Math.max(Math.min(size.x, size.y), 50);
  const phi = (w.lat * Math.PI) / 180;
  // m/px(z) = 156543.03 · cos(φ) / 2^z; require dM / m/px(z) >= 0.5·minPx.
  // (Gate review R1-MED: cos(φ) belongs in the NUMERATOR — dividing by it
  // lowered the floor ~0.7 levels at 39°N.)
  const z = Math.log2((156543.03 * 0.5 * minPx * Math.cos(phi)) / dM);
  return Math.min(17, Math.max(10, Math.ceil(z)));
}

// The zoom at which this water frames: the fit-zoom of the padded
// footprint, raised to the floor. Point footprints use the floor outright —
// a "fit" zoom for a single point is meaningless.
function waterFrameZoom(w, map) {
  const floor = waterFloorZoom(w, map);
  if (!MAP.hasFootprint || !MAP.waterBounds) return floor;
  const fit = zoomForBounds(MAP.waterBounds.pad(0.2), map);
  return Math.max(fit, floor);
}

// Reframe the map onto the water. includeSpots widens the bounds to cover
// the spot markers but never tightens past the water's own framing zoom
// (one lonely spot must not blow the view up to street scale).
function frameOnWater(w, { includeSpots = false, animate = false } = {}) {
  const map = MAP.map;
  if (!map || !w) return;
  let zoom = waterFrameZoom(w, map);
  let bounds = MAP.waterBounds
    ? MAP.waterBounds.pad(0.2)
    : L.latLngBounds([[w.lat, w.lon]]);
  if (includeSpots && MAP.markers.length) {
    const all = L.latLngBounds(MAP.waterBounds || L.latLngBounds([[w.lat, w.lon]]));
    for (const m of MAP.markers) all.extend(m.getLatLng());
    bounds = all.pad(0.3);
    const fit = zoomForBounds(bounds, map);
    if (Number.isFinite(fit)) zoom = Math.min(fit, zoom);
  }
  if (animate) map.flyTo(bounds.getCenter(), zoom, { duration: 0.6 });
  else map.setView(bounds.getCenter(), zoom);
}

function initMapIfNeeded() {
  if (MAP.map) return;
  const w = mapWater() || WATERS[0];
  const center = w ? [w.lat, w.lon] : [39.0, -121.5];
  const map = L.map($("#mp-map")).setView(center, 11);
  // Pin the icon directory explicitly (documented `imagePath` option).
  // Do NOT set absolute iconUrl values here: IconDefault._getIconUrl()
  // PREPENDS imagePath to options.iconUrl, and marker icon instances
  // inherit options from this prototype — absolute URLs would be
  // double-prefixed (imagePath + absoluteUrl) and 404.
  L.Icon.Default.mergeOptions({ imagePath: LEAFLET_IMG_BASE });
  const tiles = L.tileLayer("https://tile.openstreetmap.org/{z}/{x}/{y}.png", {
    maxZoom: 18,
    attribution: '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors',
  });
  tiles.on("load", () => {
    MAP.tilesOk++;
    if (MAP.watchdog) { clearTimeout(MAP.watchdog); MAP.watchdog = null; }
    setTilesNote(false);
  });
  tiles.on("tileerror", () => setTilesNote(true));
  tiles.addTo(map);
  map.on("click", onMapClick);
  // Keyboard spot placement (gate review R1-MED): in add mode the map
  // container is focusable (see setMapAdding); Enter drops a spot at the
  // current view center — a mouse-free path to the same flow.
  map.getContainer().addEventListener("keydown", (e) => {
    if (e.key === "Enter" && MAP.adding) {
      e.preventDefault();
      const c = map.getCenter();
      dropSpotAt(+c.lat.toFixed(5), +c.lng.toFixed(5));
    }
  });
  MAP.map = map;
  // Watchdog: no tile within 8s ⇒ assume offline tiles.
  MAP.watchdog = setTimeout(() => { if (!MAP.tilesOk) setTilesNote(true); }, 8000);
}

async function loadMapView() {
  if (!$("#mp-water").options.length) {
    fillSelect("#mp-water", WATERS.map((w) => [w.slug, w.name]));
  }
  const w = mapWater();
  MAP.water = w ? w.slug : null;
  if (!mapAvailable()) {
    setMapNote("🗺 <b>Map needs a connection</b> — Leaflet (CDN) didn’t load, so no tiles or markers. Your spots are listed below.");
    $("#mp-map").style.visibility = "hidden";
    await renderMapSpots();
    return;
  }
  $("#mp-map").style.visibility = "";
  setMapNote("");
  initMapIfNeeded();
  await renderMapSpots();
  if (MAP.map) MAP.map.invalidateSize(); // container was hidden until now
}

async function renderMapSpots() {
  const w = mapWater();
  const meta = $("#mp-meta");
  if (!w) {
    meta.textContent = "pick a water";
    return;
  }
  let spots = [];
  try {
    spots = await api(`/api/spots?water_slug=${encodeURIComponent(w.slug)}`);
  } catch (err) {
    meta.textContent = "spot list failed: " + err.message;
    return;
  }
  meta.textContent = `${spots.length} spot${spots.length === 1 ? "" : "s"}`;
  if (mapAvailable() && MAP.map) {
    for (const m of MAP.markers) m.remove();
    MAP.markers = [];
    if (MAP.waterLayer) { MAP.waterLayer.remove(); MAP.waterLayer = null; }
    MAP.waterMarker = null;
    // Water-body indicator (drop marker + footprint) — always shown, even
    // with zero spots, so the water is never just an invisible point.
    // Guarded: a geometry hiccup degrades to "no indicator" — the spot
    // layer and view framing below must never die with it.
    let wi;
    try {
      wi = drawWaterIndicator(w, MAP.map);
    } catch (e) {
      console.warn("[map] water indicator failed to render:", e);
      wi = { group: null, bounds: L.latLngBounds([[w.lat, w.lon]]) };
    }
    MAP.waterLayer = wi.group;
    MAP.waterMarker = wi.marker;
    MAP.waterBounds = wi.bounds;
    MAP.hasFootprint = !!wi.hasFootprint;
    applyAddingModeToMarker(); // a re-render may replace the marker element
    const bounds = [];
    for (const s of spots) {
      const mk = L.marker([s.lat, s.lon]).addTo(MAP.map).bindPopup(
        `<b>${esc(s.name)}</b>${s.notes ? "<br>" + esc(s.notes) : ""}<br>` +
        `<span style="opacity:.7">${s.lat}, ${s.lon}</span>`
      );
      MAP.markers.push(mk);
      bounds.push([s.lat, s.lon]);
    }
    // Per-water framing (task t_ecd42a85): lake-scale floor for small lakes
    // (fitBounds alone settles at regional zoom in the short container);
    // spots widen the view but never tighten past the water's framing zoom.
    frameOnWater(w, { includeSpots: true });
  }
  // Text list — always rendered; this IS the offline fallback surface.
  $("#mp-list").innerHTML = spots.length
    ? `<div class="card"><h3 style="margin-top:0">${esc(w.name)} — spots</h3>` +
      spots.map((s) => `<div class="spot-row">
        <span class="pin">📍</span>
        <span class="grow"><strong>${esc(s.name)}</strong> <span class="meta">${s.lat}, ${s.lon}</span>${
          s.notes ? `<div class="meta">${esc(s.notes)}</div>` : ""
        }</span>
        <button class="ghost" data-editspot="${s.id}" style="padding:3px 10px">edit</button>
        <button class="danger" data-delspot="${s.id}" style="padding:3px 10px">✕</button>
      </div>`).join("") + `</div>`
    : `<div class="card meta">No spots yet for ${esc(w.name)} — hit “＋ add spot (click map)” and click where the fish are.</div>`;
}

function setMapAdding(on) {
  MAP.adding = on;
  const btn = $("#mp-add");
  btn.textContent = on ? "✓ click the map to drop it… (or press Enter)" : "＋ add spot (click map)";
  btn.classList.toggle("active", on);
  const cont = MAP.map ? MAP.map.getContainer() : null;
  if (cont) {
    cont.style.cursor = on ? "crosshair" : "";
    // Keyboard path (R1-MED): the map container becomes focusable in add
    // mode so Enter-at-view-center can drop a spot without a mouse.
    cont.tabIndex = on ? 0 : -1;
    if (on) cont.focus();
  }
  applyAddingModeToMarker();
}

// Spot name/notes modal (task t_09ec0d2d): replaces the pair of native
// blocking dialogs in spot add + edit. Name is required — an inline error
// inside the dialog, no save. Cancel / Escape / backdrop-click resolves
// null (abort). Resolves {name, notes} on save.
function spotDialog(title, initialName, initialNotes) {
  return new Promise((resolve) => {
    const dlg = document.createElement("div");
    dlg.className = "dlg-backdrop";
    dlg.innerHTML = `<div class="dlg" role="dialog" aria-modal="true" aria-label="${esc(title)}">
      <h3 style="margin-top:0">${esc(title)}</h3>
      <form data-dlg-form>
        <label class="meta" for="dlg-spot-name">Spot name</label>
        <input id="dlg-spot-name" type="text" maxlength="100" value="${escAttr(initialName || "")}">
        <label class="meta" for="dlg-spot-notes">Notes</label>
        <textarea id="dlg-spot-notes" rows="2" maxlength="2000" placeholder="(optional)">${esc(initialNotes || "")}</textarea>
        <div class="err" data-dlg-error role="alert" hidden></div>
        <div class="dlg-actions">
          <button type="button" class="ghost" data-dlg-cancel>Cancel</button>
          <button type="submit" class="btn">Save</button>
        </div>
      </form>
    </div>`;
    document.body.appendChild(dlg);
    $("#dlg-spot-name").focus();
    const releaseTrap = trapFocus(dlg);
    let done = false;
    const close = (v) => {
      if (done) return;
      done = true;
      document.removeEventListener("keydown", onKey, true);
      releaseTrap();
      dlg.remove();
      resolve(v);
    };
    const onKey = (e) => { if (e.key === "Escape") close(null); };
    document.addEventListener("keydown", onKey, true);
    dlg.querySelector("[data-dlg-cancel]").addEventListener("click", () => close(null));
    dlg.addEventListener("click", (e) => { if (e.target === dlg) close(null); });
    dlg.querySelector("[data-dlg-form]").addEventListener("submit", (e) => {
      e.preventDefault();
      const name = $("#dlg-spot-name").value.trim();
      const errEl = dlg.querySelector("[data-dlg-error]");
      if (!name) {
        errEl.textContent = "Give the spot a name (or Cancel to abort).";
        errEl.hidden = false;
        $("#dlg-spot-name").focus();
        return;
      }
      errEl.hidden = true;
      close({ name, notes: $("#dlg-spot-notes").value.trim() });
    });
  });
}

async function dropSpotAt(lat, lon) {
  const r = await spotDialog("Add spot", "", "");
  if (!r) return;
  addSpotAt(lat, lon, r.name, r.notes || null);
}

async function onMapClick(e) {
  if (!MAP.adding) return;
  await dropSpotAt(+e.latlng.lat.toFixed(5), +e.latlng.lng.toFixed(5));
}

async function addSpotAt(lat, lon, name, notes) {
  try {
    await api("/api/spots", {
      method: "POST",
      body: JSON.stringify({ name, water_slug: MAP.water, lat, lon, notes }),
    });
    setMapAdding(false);
    await renderMapSpots();
  } catch (err) { inlineError($("#mp-note"), "Failed to add spot: " + err.message); }
}

function openMapForWater(slug) {
  if (slug) {
    const sel = $("#mp-water");
    if (sel) {
      // The select is populated lazily in loadMapView — assigning .value
      // before any <option> exists is silently dropped, so the first
      // open-from-trip-card opened the map on the WRONG water (gate review
      // R1-MED). Populate first, exactly like boot() does.
      if (sel.options.length === 0) {
        fillSelect("#mp-water", WATERS.map((w) => [w.slug, w.name]));
      }
      if ([...sel.options].some((o) => o.value === slug)) sel.value = slug;
    }
  }
  const btn = $('.tabs button[data-tab="map"]');
  if (btn) btn.click(); // tab handler runs loadMapView()
}

$("#mp-add").addEventListener("click", () => {
  if (!mapAvailable()) {
    setMapNote("🗺 <b>Map needs a connection</b> — click-to-add needs the map to load. Spots can still be edited in the list below.");
    return;
  }
  setMapAdding(!MAP.adding);
});

$("#mp-focus").addEventListener("click", () => {
  if (!mapAvailable() || !MAP.map) {
    setMapNote("🗺 <b>Map needs a connection</b> — focus needs the map to load.");
    return;
  }
  const w = mapWater();
  if (!w) return;
  // Reframe to the water's own framing zoom (task t_ecd42a85): the
  // min-zoom floor is what makes this actually zoom in for small lakes —
  // the old flyToBounds(fitBounds) settled at the same regional zoom.
  frameOnWater(w, { animate: true });
});

$("#mp-water").addEventListener("change", () => {
  setMapAdding(false);
  loadMapView();
});

$("#mp-list").addEventListener("click", async (e) => {
  const t = e.target.closest("button");
  if (!t) return;
  if (t.dataset.editspot) {
    let spots = [];
    try {
      spots = await api(`/api/spots?water_slug=${encodeURIComponent(MAP.water || "")}`);
    } catch { return; }
    const s = spots.find((x) => x.id === parseInt(t.dataset.editspot, 10));
    if (!s) return;
    const r = await spotDialog("Edit spot", s.name, s.notes || "");
    if (!r) return;
    try {
      await api(`/api/spots/${s.id}`, {
        method: "PUT",
        body: JSON.stringify({ name: r.name, notes: r.notes || null }),
      });
      await renderMapSpots();
    } catch (err) { inlineError(t.closest(".card"), "Failed to update spot: " + err.message); }
  } else if (t.dataset.delspot) {
    if (!armConfirm(t, "really? ✕")) return;
    try {
      await api(`/api/spots/${t.dataset.delspot}`, { method: "DELETE" });
      await renderMapSpots();
    } catch (err) { inlineError(t.closest(".card"), "Failed to delete spot: " + err.message); }
  }
});

// ---------- plan ----------
let planGeneration = 0;

// Plan-tab initializer (invoked on tab activation, mirroring the sibling
// tabs' loaders). The form itself is static HTML populated by boot(); this
// keeps the date default fresh. NOTE: the function must exist — the tab
// handler calls it unconditionally (a missing definition threw a Reference
// Error on every Plan-tab click).
function loadPlan() {
  if (!$("#pf-date").value) $("#pf-date").value = new Date().toISOString().slice(0, 10);
}

$("#plan-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  const gen = ++planGeneration;
  const q = new URLSearchParams({
    water_slug: $("#pf-water").value,
    live_weather: $("#pf-live").checked ? "true" : "false",
  });
  if ($("#pf-date").value) q.set("date", $("#pf-date").value);
  if ($("#pf-species").value.trim()) q.set("species", $("#pf-species").value.trim());
  const box = $("#plan-result");
  box.innerHTML = `<div class="card meta">Thinking…</div>`;
  try {
    const p = await api("/api/recommend?" + q.toString());
    if (gen !== planGeneration) return;
    // Structured plan output (task t_30aaeeba): the old layout dumped hard
    // data (rod/lure/line/limits) and narrative (tips) into one flat bullet
    // list per species. Now four labelled sections in reading order —
    // targets → conditions → gear → limits — narrative rides under its
    // target, hard data is separated out, and limits get their own section.
    const gearItems = [];
    p.suggestions.forEach((s) => {
      const bits = [];
      if (s.rod) bits.push(`<div class="plan-gear-line"><span class="plan-label">Rod</span> ${esc(s.rod)}</div>`);
      (s.lures || []).forEach((l) => bits.push(`<div class="plan-gear-line"><span class="plan-label">Lure</span> ${esc(l)}</div>`));
      if (s.lines) bits.push(`<div class="plan-gear-line"><span class="plan-label">Line</span> ${esc(s.lines)}</div>`);
      if (bits.length) gearItems.push(`<div class="plan-item"><div class="plan-item-name">${spriteImg(s.species)}${esc(s.species)}</div>${bits.join("")}</div>`);
    });
    const limitItems = [];
    p.suggestions.forEach((s) => {
      if (!s.limits) return;
      limitItems.push(`<div class="plan-item"><div class="plan-item-name">${spriteImg(s.species)}${esc(s.species)}</div>
        <div class="plan-gear-line"><span class="plan-label">Limit</span> ${esc(s.limits)}${s.limits_authority ? ` <span class="meta">(${esc(s.limits_authority)})</span>` : ""}</div></div>`);
    });
    if (p.regs && p.regs.special_regs) {
      limitItems.push(`<div class="plan-item"><div class="plan-item-name">Special regs</div><div class="plan-gear-line">${esc(p.regs.special_regs)}</div></div>`);
    }
    box.innerHTML = `
      <div class="kayak ${esc(p.kayak.level)}">
        <span class="flag">${esc(p.kayak.flag)}</span> — ${esc(p.kayak.reason)}
      </div>
      <div class="card plan-sec">
        <h3>🎯 Targets</h3>
        ${p.suggestions.map((s, i) => `
          <div class="plan-item">
            <div class="plan-item-name">${i + 1}. ${spriteImg(s.species)}${esc(s.species)} <span class="chip planned">${esc(s.activity)}</span>${s.winter_focus ? ' <span class="chip planned">winter focus</span>' : ""}</div>
            ${(s.tips || []).map((t) => `<div class="plan-tip">💡 ${esc(t)}</div>`).join("")}
          </div>`).join("") || `<div class="meta">Nothing in season for that date.</div>`}
      </div>
      <div class="card plan-sec">
        <h3>🌦 Conditions</h3>
        <ul class="plan-conds">${p.weather_notes.map((n) => `<li>${esc(n)}</li>`).join("")}</ul>
        <div class="meta">Engine: ${esc(p.engine)} · live weather: ${p.weather_live ? "yes" : "no"}</div>
      </div>
      <div class="card plan-sec">
        <h3>🎒 Gear</h3>
        ${gearItems.join("") || `<div class="meta">No gear recommendations on file.</div>`}
      </div>
      <div class="card plan-sec">
        <h3>⚖️ Limits</h3>
        ${limitItems.join("") || `<div class="meta">No limits on file for the suggested targets.</div>`}
      </div>
      ${planContextHtml(p)}`;
    // Dismissible live-conditions alerts strip atop the plan (best-effort).
    if (gen === planGeneration) {
      try {
        const cd = await getConditions($("#pf-water").value);
        if (gen === planGeneration && cd) {
          const strip = alertsStripHtml($("#pf-water").value, cd.alerts, null);
          if (strip) box.insertAdjacentHTML("afterbegin", strip);
        }
      } catch { /* non-critical */ }
    }
  } catch (err) {
    box.innerHTML = `<div class="card err">Planning failed: ${esc(err.message)}</div>`;
  }
});

// ---------- plan: dossier-sourced context blocks ----------
function planContextHtml(p) {
  let html = "";
  // Standing reminders (e.g. Loon Lake road-status check) — always visible.
  if (p.reminders && p.reminders.length) {
    html += `<div class="card" style="border-left:4px solid #e0a13c">
      <h3 style="margin-top:0">⚠ Reminders — ${esc(p.date || p.month_name || "")}</h3>
      <ul style="color:var(--dim);font-size:.9rem;padding-left:20px;margin:6px 0">
        ${p.reminders.map((r) => `<li>${esc(r)}</li>`).join("")}
      </ul>
    </div>`;
  }
  if (p.winter_targeting) {
    const wt = p.winter_targeting;
    html += `<div class="card">
      <h3 style="margin-top:0">Winter targeting (Nov–Feb)</h3>
      <div><strong>Focus:</strong> ${esc(wt.focus)}${wt.focus_note ? ` <span class="meta">(${esc(wt.focus_note)})</span>` : ""}</div>
      <div class="meta" style="margin-top:4px">${esc(wt.why)}</div>
      ${wt.source ? `<div class="meta">${esc(wt.source)}</div>` : ""}
    </div>`;
  }
  if (p.regs) {
    const rows = (p.regs.species || []).map((r) => {
      const lim = [];
      if (r.daily_bag != null) lim.push(`${r.daily_bag}/day`);
      if (r.possession != null) lim.push(`${r.possession} possession`);
      if (r.size_limit) lim.push(r.size_limit);
      if (r.conditions) lim.push(r.conditions);
      return `<tr>
        <td><strong>${esc(r.species)}</strong><div class="meta">${esc(r.season || "")}</div></td>
        <td>${lim.length ? esc(lim.join("; ")) : "—"}</td>
        <td class="meta">${esc(r.authority || "")}</td>
      </tr>`;
    }).join("");
    html += `<div class="card">
      <h3 style="margin-top:0">Regulations ${p.regs.zone ? `— ${esc(p.regs.zone)}` : ""}</h3>
      ${regsStampHtml(p.regs_meta)}
      <table style="width:100%;border-collapse:collapse;font-size:.9rem">
        <tr><th style="text-align:left">Species</th><th style="text-align:left">Limits</th><th style="text-align:left">Authority</th></tr>
        ${rows}
      </table>
      ${p.regs.special_regs ? `<div class="meta" style="margin-top:6px">${esc(p.regs.special_regs)}</div>` : ""}
      ${p.regs.health_advisory ? `<div class="meta" style="margin-top:4px">Health advisory: ${esc(p.regs.health_advisory)}</div>` : ""}
      <div class="meta" style="margin-top:4px">Source: ${esc(p.regs.booklet || "")}</div>
    </div>`;
  }
  if (p.stocking) {
    const progs = (p.stocking.programs || []).map((pg) =>
      `<li><strong>${esc(pg.program)}:</strong> ${esc(pg.detail)} <span class="meta">(${esc(pg.source || "")})</span></li>`).join("");
    html += `<div class="card">
      <h3 style="margin-top:0">Stocking</h3>
      ${progs ? `<ul style="color:var(--dim);font-size:.9rem;padding-left:20px;margin:6px 0">${progs}</ul>` : ""}
      <div class="meta" style="margin-top:4px">${esc(p.stocking.advice || "")}${p.stocking.source ? ` <span class="meta">(${esc(p.stocking.source)})</span>` : ""}</div>
    </div>`;
  }
  if (p.water_context && p.water_context.length) {
    html += `<div class="card">
      <h3 style="margin-top:0">Water conditions (static context)</h3>
      <ul style="color:var(--dim);font-size:.9rem;padding-left:20px;margin:6px 0">
        ${p.water_context.map((f) => `<li>${esc(f.fact)} <span class="meta">(as of ${esc(f.as_of)} — ${esc(f.source)})</span></li>`).join("")}
      </ul>
    </div>`;
  }
  return html;
}

// ---------- weather ----------
let wfGeneration = 0;

async function loadWeather() {
  const slug = $("#wf-water").value;
  const box = $("#weather-result");
  const gen = ++wfGeneration;
  const goBtn = $("#wf-go");
  goBtn.disabled = true;
  box.innerHTML = `<div class="card meta">Fetching NWS + Open-Meteo + USGS…</div>`;
  try {
    const w = await api(`/api/weather/${slug}`);
    if (gen !== wfGeneration) return;  // superseded by a newer request
    $("#wf-meta").textContent = "generated " + fmtTs(w.generated_at);
    const nws = w.nws, om = w.open_meteo, usgs = w.usgs;

    let nwsHtml = "";
    if (nws.error) {
      nwsHtml = `<div class="err">NWS: ${esc(nws.error)}</div>`;
    } else {
      const stale = nws.stale ? ` <span class="stale">(cached ${fmtTs(nws.fetched_at) || "?"}, stale)</span>` : "";
      nwsHtml = `
        <div class="card">
          <h3 style="margin-top:0">NWS forecast <span class="meta">(${esc((nws.office || "").split("/").pop())} grid ${esc(nws.grid)},${esc(nws.gridY)})</span>${stale}</h3>
          <div class="meta" style="margin-bottom:8px">${esc(nws.headline || "")}</div>
          ${(nws.periods || []).slice(0, 8).map((p) => `
            <div class="period">
              <span class="nm">${esc(p.name)}<br><span class="meta">${fmtTs(p.startTime)}</span></span>
              <span>${p.temperature}°${esc(p.tempUnit)}</span>
              <span class="tx">${esc(p.shortForecast)}</span>
            </div>`).join("")}
        </div>`;
    }

    let omHtml = "";
    if (om.error) {
      omHtml = `<div class="err">Open-Meteo: ${esc(om.error)}</div>`;
    } else {
      const h = om.hourly || {};
      const temps = (h.temperature_2m || []).slice(0, 24);
      const winds = (h.wind_speed_10m || []).slice(0, 24);
      const tMin = Math.min(...temps), tMax = Math.max(...temps);
      const wMax = Math.max(...winds, 0.1);
      const omStale = om.stale ? ` <span class="stale">(cached ${fmtTs(om.fetched_at) || "?"}, stale)</span>` : "";
      const d = om.daily || {};
      // Sunrise/sunset arrive as LOCAL ISO strings (timezone=America/Los_Angeles)
      // — slice the clock part directly; no Date parsing, no TZ assumptions.
      // Missing fields degrade to a hidden line, never "undefined".
      const sunUp = fmtClockLocal(Array.isArray(d.sunrise) ? d.sunrise[0] : null);
      const sunDown = fmtClockLocal(Array.isArray(d.sunset) ? d.sunset[0] : null);
      const sunBits = [];
      if (sunUp) sunBits.push(`☀️ Sunrise ${sunUp}`);
      if (sunDown) sunBits.push(`🌇 Sunset ${sunDown}`);
      const sunLine = sunBits.length ? `<div class="sunline">${sunBits.join(" · ")}</div>` : "";
      // Lunar: demoted to a collapsible "extra" (task t_fc2254e4) — computed
      // server-side (pure local calc, no external API), same date basis as
      // the rest of the bundle, but FOLDED by default: full prominence lent
      // it false scientific weight. Kept because the user wants lunar shown;
      // missing/invalid fields degrade to a hidden block, never "undefined".
      const ln = (w && typeof w.lunar === "object" && w.lunar) ? w.lunar : null;
      const lunarBits = [];
      let lunarPretty = "";
      if (ln && PHASE_EMOJI[ln.phase] && Number.isFinite(ln.illumination_pct)) {
        const pct = Math.max(0, Math.min(100, Math.round(ln.illumination_pct)));
        lunarPretty = ln.phase.split(" ").map((x) => x.charAt(0).toUpperCase() + x.slice(1)).join(" ");
        lunarBits.push(`${PHASE_EMOJI[ln.phase]} ${lunarPretty} · ${pct}% lit`);
        if (Number.isInteger(ln.next_full_moon_in_days)) {
          lunarBits.push(ln.next_full_moon_in_days === 0 ? "full tonight" : `full in ${ln.next_full_moon_in_days}d`);
        }
        if (Number.isInteger(ln.next_new_moon_in_days)) {
          lunarBits.push(ln.next_new_moon_in_days === 0 ? "new tonight" : `new in ${ln.next_new_moon_in_days}d`);
        }
      }
      const lunarLine = lunarBits.length
        ? `<details class="lunar-extra"><summary>${lunarPretty} <span class="meta">· lunar (extra)</span></summary>
           <div class="sunline">${lunarBits.join(" · ")}</div>
           <div class="meta">display-only — not a forecast input</div></details>`
        : "";
      omHtml = `
        <div class="card">
          <h3 style="margin-top:0">Hourly (next 24h) <span class="meta">temp °F · wind mph</span>${omStale}</h3>
          ${sunLine}
          ${lunarLine}
          <div class="hourbar">${temps.map((t, i) =>
            `<div class="bar" title="${escAttr(h.time[i])} ${t}°F wind ${winds[i]} mph"
              style="height:${Math.round(((t - tMin) / Math.max(tMax - tMin, 0.1)) * 100)}%"></div>`).join("")}</div>
          <div class="hourbar">${winds.map((wd, i) =>
            `<div class="bar wind" title="wind ${wd} mph"
              style="height:${Math.round((wd / wMax) * 100)}%"></div>`).join("")}</div>
          <div class="meta">range ${tMin}–${tMax} °F · peak wind ${Math.max(...winds)} mph ·
            precip up to ${Math.max(...(h.precipitation_probability || [0]).slice(0, 24))}%</div>
        </div>`;
    }

    let usgsHtml = "";
    if (usgs === null) {
      usgsHtml = `<div class="card meta">No USGS gauge configured for this water.</div>`;
    } else if (usgs.error) {
      usgsHtml = `<div class="card"><h3 style="margin-top:0">USGS gauges</h3><div class="err">${esc(usgs.error)}</div></div>`;
    } else if (!(usgs.gauges || []).length) {
      usgsHtml = `<div class="card meta">${esc(usgs.note || "No USGS gauge configured for this water.")}</div>`;
    } else {
      const gs = usgs.gauges;
      usgsHtml = `<div class="card">
        <h3 style="margin-top:0">USGS gauges <span class="meta">fetched ${esc(fmtTs(usgs.fetched_at))}</span></h3>
        ${gs.map((g) => {
          const badge = g.status && g.status !== "live" ? ` <span class="stale">[${esc(g.status)}]</span>` : "";
          const val = g.value != null
            ? `<strong>${Number(g.value).toLocaleString()} ${esc(g.unit || "")}</strong>`
            : "<strong>—</strong>";
          return `<div style="margin:8px 0;padding-bottom:8px;border-bottom:1px solid rgba(255,255,255,.08)">
            <div><strong>${esc(g.label || g.site)}</strong> <span class="meta">USGS ${esc(g.site)} · ${esc(g.parameter || "")}${badge}</span></div>
            <div>${val} <span class="meta">as of ${esc(fmtTs(g.as_of))} · via ${esc(g.source || "?")}</span></div>
            ${g.spec_note ? `<div class="meta">${esc(g.spec_note)}</div>` : ""}
            ${g.note ? `<div class="meta" style="color:#e0a13c">${esc(g.note)}</div>` : ""}
          </div>`;
        }).join("")}
      </div>`;
    }

    box.innerHTML = nwsHtml + omHtml + usgsHtml;
    // Live conditions card (USGS IV headline + barometer + alerts): separate
    // endpoint, server-cached; best-effort — never blocks the main panel.
    if (gen === wfGeneration) {
      try {
        const cd = await getConditions(slug);
        if (gen !== wfGeneration) return; // superseded
        if (cd) {
          const lines = [];
          if (cd.usgs) {
            const l1 = usgsLine(cd.usgs);
            if (l1) lines.push(`<div class="cond-line">${l1}</div>`);
            if (cd.usgs.secondary) {
              const l2 = usgsLine(cd.usgs.secondary);
              if (l2) lines.push(`<div class="cond-line">${l2}</div>`);
            }
          }
          const pl = pressureLine(cd.pressure);
          if (pl) lines.push(`<div class="cond-line pressure">${esc(pl)}</div>`);
          const strip = alertsStripHtml(slug, cd.alerts, null);
          box.insertAdjacentHTML("afterbegin",
            `<div class="card"><h3 style="margin-top:0">Live conditions</h3>${lines.join("")}${strip}` +
            `<div class="meta">USGS NWIS instant values + Open-Meteo barometer — cached 15–30 min server-side.</div></div>`);
        }
      } catch { /* conditions are best-effort */ }
    }
  } catch (err) {
    if (gen !== wfGeneration) return;
    box.innerHTML = `<div class="card err">Weather failed: ${esc(err.message)}</div>`;
  } finally {
    if (gen === wfGeneration) goBtn.disabled = false;
  }
}
$("#wf-go").addEventListener("click", loadWeather);
// Selecting a different water must reload immediately — otherwise the panel
// silently keeps the previous water's data (gate review R1-MED; mirrors the
// map tab's change handler).
$("#wf-water").addEventListener("change", loadWeather);

// ---------- gear ----------
let gearEditing = false;
let gearMsgTimer = null;

async function loadGear() {
  if (gearEditing) return;  // don't clobber unsaved edits when switching tabs
  try {
    renderGearView(await api("/api/gear"));
  } catch (err) {
    gearShowError("Could not load gear: " + err.message);
  }
}

// Shape guard: the backend guarantees this (get_gear falls back to static
// defaults on corrupt rows; PUT echoes the validated payload), but the view
// must never blank the tab on bad input — surface the error instead.
function isGearPayload(g) {
  return !!g && typeof g === "object" &&
    ["rods", "reels", "lures", "extras"].every((k) => Array.isArray(g[k]));
}

function renderGearView(g) {
  if (!isGearPayload(g)) {
    gearShowError("Unexpected gear data — please refresh.");
    return;  // leave whatever is currently rendered in place
  }
  gearEditing = false;
  const editBtn = $("#gear-edit");
  editBtn.hidden = false;
  editBtn.disabled = false;
  $("#gear-editor").setAttribute("hidden", "");
  // renderGearEditor hid #gear-result when entering edit mode; it must be
  // un-hidden here or the tab stays blank after Save/Cancel/Reset (the
  // reported blank-page bug — the list was rendered into a hidden container).
  $("#gear-result").removeAttribute("hidden");
  $("#gear-result").innerHTML = `
    <div class="card"><h3>Rods</h3>
      ${g.rods.map((r) => `<div class="catch-row"><span class="cnt">▸</span><span><strong>${esc(r.name)}</strong> — ${esc(r.use)}</span></div>`).join("") || `<div class="meta">None listed.</div>`}
    </div>
    <div class="card"><h3>Reels</h3>
      ${g.reels.map((r) => `<div class="catch-row"><span class="cnt">▸</span><span><strong>${esc(r.name)}</strong> + ${esc(r.pairing)} — ${esc(r.line)}</span></div>`).join("") || `<div class="meta">None listed.</div>`}
    </div>
    <div class="card"><h3>Lures</h3>
      ${g.lures.map((l) => `<div class="catch-row"><span class="cnt">▸</span><span>${esc(l)}</span></div>`).join("") || `<div class="meta">None listed.</div>`}
    </div>
    <div class="card"><h3>Extras</h3>
      ${g.extras.map((l) => `<div class="catch-row"><span class="cnt">▸</span><span>${esc(l)}</span></div>`).join("") || `<div class="meta">None listed.</div>`}
    </div>`;
}

function gearFlash(msg) {
  $("#gear-msg").textContent = msg;
  clearTimeout(gearMsgTimer);
  gearMsgTimer = setTimeout(() => ($("#gear-msg").textContent = ""), 2500);
}

const rodRowHtml = (r) => `<div class="gear-row">
  <input data-f="name" maxlength="100" placeholder="rod name" value="${escAttr(r.name)}">
  <input data-f="use" maxlength="200" placeholder="used for…" value="${escAttr(r.use)}">
  <button class="danger" data-delrow="rods" style="padding:4px 10px">✕</button>
</div>`;
const reelRowHtml = (r) => `<div class="gear-row">
  <input data-f="name" maxlength="100" placeholder="reel name" value="${escAttr(r.name)}">
  <input data-f="pairing" maxlength="100" placeholder="pairs with" value="${escAttr(r.pairing)}">
  <input data-f="line" maxlength="200" placeholder="line" value="${escAttr(r.line)}">
  <button class="danger" data-delrow="reels" style="padding:4px 10px">✕</button>
</div>`;

function renderGearEditor(g) {
  gearEditing = true;
  $("#gear-edit").hidden = true;
  $("#gear-result").setAttribute("hidden", "");
  const ed = $("#gear-editor");
  ed.removeAttribute("hidden");
  ed.innerHTML = `
    <div class="card"><h3>Rods</h3>
      <div id="gear-rods">${g.rods.map(rodRowHtml).join("")}</div>
      <button class="ghost" data-addrow="rods" style="margin-top:8px">+ add rod</button>
    </div>
    <div class="card"><h3>Reels</h3>
      <div id="gear-reels">${g.reels.map(reelRowHtml).join("")}</div>
      <button class="ghost" data-addrow="reels" style="margin-top:8px">+ add reel</button>
    </div>
    <div class="card"><h3>Lures <span class="meta">one per line</span></h3>
      <textarea id="gear-lures" rows="6">${esc(g.lures.join("\n"))}</textarea>
    </div>
    <div class="card"><h3>Extras <span class="meta">one per line</span></h3>
      <textarea id="gear-extras" rows="3">${esc(g.extras.join("\n"))}</textarea>
    </div>
    <div id="gear-error" class="err" hidden></div>
    <div class="card gear-actions">
      <button id="gear-save">Save</button>
      <button id="gear-cancel" class="ghost">Cancel</button>
      <button id="gear-reset" class="danger">Reset to defaults</button>
      <span class="spacer"></span>
      <span class="meta">Saves replace the whole list.</span>
    </div>`;
  ed.onclick = (e) => {
    const t = e.target.closest("button");
    if (!t) return;
    if (t.dataset.addrow === "rods") $("#gear-rods").insertAdjacentHTML("beforeend", rodRowHtml({ name: "", use: "" }));
    else if (t.dataset.addrow === "reels") $("#gear-reels").insertAdjacentHTML("beforeend", reelRowHtml({ name: "", pairing: "", line: "" }));
    else if (t.dataset.delrow) t.closest(".gear-row").remove();
  };
  $("#gear-save").onclick = saveGear;
  $("#gear-cancel").onclick = cancelGear;
  $("#gear-reset").onclick = resetGear;
}

function collectGear() {
  const pick = (row, f) => row.querySelector(`[data-f="${f}"]`).value.trim();
  return {
    rods: $$("#gear-rods .gear-row").map((r) => ({ name: pick(r, "name"), use: pick(r, "use") })),
    reels: $$("#gear-reels .gear-row").map((r) => ({
      name: pick(r, "name"), pairing: pick(r, "pairing"), line: pick(r, "line"),
    })),
    lures: $("#gear-lures").value.split("\n").map((s) => s.trim()).filter(Boolean),
    extras: $("#gear-extras").value.split("\n").map((s) => s.trim()).filter(Boolean),
  };
}

function gearShowError(msg) {
  const el = $("#gear-error");
  if (el) {
    el.textContent = msg;
    el.hidden = false;
  } else {
    gearFlash(msg);  // editor not mounted (e.g. GET failed) — use the toolbar slot
  }
}

async function saveGear() {
  try {
    const saved = await gearApi("PUT");
    renderGearView(saved);
    gearFlash("Saved");
  } catch (err) {
    gearShowError("Save failed: " + err.message);
  }
}

async function cancelGear() {
  try {
    renderGearView(await api("/api/gear"));
  } catch (err) {
    gearShowError("Cancel failed: " + err.message);
  }
}

async function resetGear() {
  if (!armConfirm($("#gear-reset"), "really reset?")) return;
  try {
    await gearApi("DELETE");
    renderGearView(await api("/api/gear"));
    gearFlash("Reset to defaults");
  } catch (err) {
    gearShowError("Reset failed: " + err.message);
  }
}

// PUT/DELETE with readable 422 detail (field + message) instead of bare status text.
async function gearApi(method) {
  const opts = { method, headers: { "Content-Type": "application/json" } };
  if (method === "PUT") opts.body = JSON.stringify(collectGear());
  const res = await fetch("/api/gear", opts);
  if (!res.ok) {
    let detail = res.statusText;
    try {
      const j = await res.json();
      const errs = (Array.isArray(j.detail) ? j.detail : []).map(
        (e) => `${e.msg || ""}${e.loc ? " [" + e.loc.slice(-2).join(".") + "]" : ""}`);
      if (errs.length) detail = errs.join("; ");
    } catch (_) { /* non-JSON error body — keep statusText */ }
    throw new Error(detail);
  }
  // Successful mutation: invalidate the gear family in the SW so the
  // immediate re-fetch (below or in callers) sees post-save state.
  invalidateApiFamily("/api/gear");
  // 2xx handling: DELETE is 204 (null); PUT echoes the saved payload. If a
  // 2xx ever arrives with an empty/non-JSON body, refetch instead of letting
  // res.json() throw — callers must always receive a renderable payload.
  if (res.status === 204) return null;
  try {
    return await res.json();
  } catch (_) {
    if (method === "PUT") {
      const r2 = await fetch("/api/gear");
      if (!r2.ok) throw new Error("saved, but refetch failed: " + r2.statusText);
      return r2.json();
    }
    throw new Error("empty response from server");
  }
}

$("#gear-edit").addEventListener("click", async () => {
  if (gearEditing) return;
  try {
    renderGearEditor(await api("/api/gear"));
  } catch (err) {
    gearShowError("Could not load gear: " + err.message);
  }
});

// ---------- catch import (relocated from the Community tab, t_ecd42a85) ----------
// The "Community" concept is cut — no social feed. What survived is the
// genuinely useful FishBrain importer, rehomed as a quiet, collapsed card
// under the Trips tab. Machinery unchanged: fuzzy column parse + water
// matching server-side (/api/community/fishbrain/import), batch undo here.
// The Reddit feed UI left with the tab (its API stays, disabled by default,
// for a later phase).
let fbGen = 0;

// Chip labels for water slugs (shorter than the full WATERS names).
const FB_WATER_NAMES = {
  "collins-lake": "Collins Lake",
  "new-bullards-bar": "New Bullards Bar",
  "loon-lake": "Loon Lake",
  "sacramento-river-westport": "Sacramento River",
};

function fbWaterLabel(slug) {
  if (!slug) return "Other";
  return FB_WATER_NAMES[slug] || (WATERS.find((w) => w.slug === slug) || {}).name || slug;
}

async function loadFbImports() {
  const gen = ++fbGen;
  const rowsBox = $("#fb-rows");
  const batBox = $("#fb-batches");
  if (!rowsBox || !batBox) return;
  rowsBox.innerHTML = `<div class="meta">Loading…</div>`;
  try {
    const d = await api("/api/community?days=30");
    if (gen !== fbGen) return;  // superseded by a newer load
    const fb = d.fishbrain || {};
    const batches = fb.batches || [];
    batBox.innerHTML = batches.length
      ? batches.map((b) => `
      <div class="fb-batch">
        <span class="meta">batch ${esc(b.batch_id)} · ${b.row_count} rows · ${esc(fmtTs(b.imported_at))}${b.source_label ? " · " + esc(b.source_label) : ""}</span>
        <button class="danger" data-undobat="${esc(b.batch_id)}" style="padding:3px 10px">Undo</button>
      </div>`).join("")
      : "";
    const rows = fb.rows || [];
    rowsBox.innerHTML = rows.length
      ? rows.map((r) => `
      <div class="fb-entry">
        <div><strong>${esc(r.species || "(unknown species)")}</strong>
          <span class="chip">${esc(fbWaterLabel(r.water))}</span></div>
        <div class="meta">${r.date ? esc(r.date) : "undated"}${r.weight_lb != null ? ` · ${r.weight_lb} lb` : ""}${r.length_in != null ? ` · ${r.length_in} in` : ""}${r.location ? ` · ${esc(r.location)}` : ""}</div>
        ${r.notes ? `<div class="meta">${esc(r.notes)}</div>` : ""}
        ${r.photo_url ? (SAFE_LINK_RE.test(String(r.photo_url))
          ? `<div class="meta">📷 <a href="${esc(r.photo_url)}" target="_blank" rel="noopener noreferrer">photo</a></div>`
          : `<div class="meta">📷 ${esc(r.photo_url)}</div>`) : ""}
      </div>`).join("")
      : `<div class="meta">No imports yet — paste a FishBrain export above.</div>`;
  } catch (err) {
    if (gen !== fbGen) return;
    rowsBox.innerHTML = `<div class="err">Import list failed: ${esc(err.message)}</div>`;
    batBox.innerHTML = "";
  }
}

// Lazy: the card is collapsed by default — load on first expand, and again
// after import/undo (which set dataset.loaded directly).
$("#fb-import-details").addEventListener("toggle", () => {
  const d = $("#fb-import-details");
  if (d.open && !d.dataset.loaded) {
    d.dataset.loaded = "1";
    loadFbImports();
  }
});

$("#fb-import-btn").addEventListener("click", async () => {
  const ta = $("#fb-text");
  const text = ta.value.trim();
  const sum = $("#fb-summary");
  if (!text) { sum.textContent = "Nothing to import."; return; }
  const btn = $("#fb-import-btn");
  btn.disabled = true;
  sum.textContent = "Importing…";
  try {
    const r = await fetch("/api/community/fishbrain/import", {
      method: "POST",
      headers: { "Content-Type": "text/plain" },
      body: text,
    });
    let body = null;
    try { body = await r.json(); } catch { /* non-JSON error body */ }
    if (!r.ok) {
      let detail = r.statusText;
      if (body && typeof body.detail === "string") detail = body.detail;
      throw new Error(detail);
    }
    ta.value = "";
    const sm = body.species_missing ? `, ${body.species_missing} without species` : "";
    sum.textContent = `Imported ${body.imported}, skipped ${body.skipped}${sm} (batch ${body.batch_id})`;
    invalidateApiFamily("/api/community"); // raw fetch above bypasses api()'s hook
    $("#fb-import-details").dataset.loaded = "1";
    await loadFbImports();
  } catch (err) {
    sum.textContent = "Import failed: " + err.message;
  } finally {
    btn.disabled = false;
  }
});

$("#fb-batches").addEventListener("click", async (e) => {
  const t = e.target.closest("[data-undobat]");
  if (!t) return;
  if (!armConfirm(t, "really remove?")) return;
  try {
    await api(`/api/community/fishbrain/import/${encodeURIComponent(t.dataset.undobat)}`, { method: "DELETE" });
    $("#fb-summary").textContent = "Batch removed.";
    await loadFbImports();
  } catch (err) {
    $("#fb-summary").textContent = "Batch removal failed: " + err.message;
  }
});

// ---------- chat (grounded assistant, Phase 1 MVP, task t_38d49bbc) ----------
// A conversational layer over the app's OWN verified data: POST
// /api/assistant/query grounds the answer in the trip briefing + that
// water's regs, and fails soft (status "disabled"/"unavailable" with an
// offline message) when the LLM is unconfigured/unreachable — never a 500,
// never a fabrication. The deterministic GO/CAUTION verdict in the briefing
// stays the source of truth; this pane is advisory commentary only.
let chatBusy = false;
let chatCtrl = null;   // AbortController for the in-flight request (R1-MED)
let lastChat = null;   // {question, waterSlug, dateStr} — lets Retry re-post

// Local calendar date (NOT toISOString().slice — that is the UTC date, which
// is "tomorrow" between local midnight and 08:00 in America/Los_Angeles;
// gate review R1-LOW). Used for form defaults AND the chat tab.
function localTodayIso() {
  const d = new Date();
  const p = (n) => String(n).padStart(2, "0");
  return `${d.getFullYear()}-${p(d.getMonth() + 1)}-${p(d.getDate())}`;
}

function loadChat() {
  const sel = $("#chat-water");
  if (sel && sel.options.length === 0) {
    fillSelect("#chat-water", WATERS.map((w) => [w.slug, w.name]));
  }
  const dt = $("#chat-date");
  if (dt && !dt.value) dt.value = localTodayIso();
}

function chatMsg(cls, html) {
  const log = $("#chat-log");
  const div = document.createElement("div");
  div.className = "chat-msg " + cls;
  div.innerHTML = html;
  log.appendChild(div);
  log.scrollTop = log.scrollHeight;
  return div;
}

async function sendChat(opts = {}) {
  if (chatBusy) return;
  const input = $("#chat-input");
  // Retry re-sends the held question (R1-MED: the old code cleared the
  // input before the request, so a failure cost a retype).
  const question = opts.retry && lastChat ? lastChat.question : input.value.trim();
  if (!question) return;
  const waterSlug = opts.retry && lastChat ? lastChat.waterSlug : $("#chat-water").value;
  const dateStr = opts.retry && lastChat ? lastChat.dateStr : ($("#chat-date").value || localTodayIso());
  lastChat = { question, waterSlug, dateStr };
  input.value = "";
  chatMsg("user", esc(question));
  // Honest label: the server can spend up to ~20s on briefing upstreams +
  // LLM_TIMEOUT (default 30s). Stop wires an AbortController (R1-MED).
  const thinking = chatMsg("bot thinking",
    "Thinking… (can take up to a minute) <button class=\"chat-stop\" type=\"button\">Stop</button>");
  chatBusy = true;
  $("#chat-send").disabled = true;
  chatCtrl = new AbortController();
  thinking.querySelector(".chat-stop").addEventListener("click", () => chatCtrl.abort());
  try {
    const r = await api("/api/assistant/query", {
      method: "POST",
      signal: chatCtrl.signal,
      body: JSON.stringify({ water_slug: waterSlug, date: dateStr, question }),
    });
    thinking.remove();
    // Honest states: a non-"answered" status is dimmed + badged so an
    // offline/misconfigured notice is never mistaken for a real answer.
    const badge = r.status === "answered" ? "" :
      `<div class="chat-status">${esc(r.status)}</div>`;
    chatMsg("bot" + (r.status === "answered" ? "" : " muted"), badge + esc(r.answer));
  } catch (e) {
    thinking.remove();
    if (e.name === "AbortError") {
      chatMsg("bot muted", "Stopped.");
    } else {
      const errDiv = chatMsg("bot error",
        `⚠️ ${esc(e.message)} <button class="chat-retry" type="button">Try again</button>`);
      errDiv.querySelector(".chat-retry").addEventListener("click", () => sendChat({ retry: true }));
    }
  } finally {
    chatBusy = false;
    chatCtrl = null;
    $("#chat-send").disabled = false;
    input.focus();
  }
}

$("#chat-send").addEventListener("click", sendChat);
$("#chat-input").addEventListener("keydown", (e) => {
  if (e.key === "Enter") { e.preventDefault(); sendChat(); }
});

boot().catch((e) => {
  document.body.insertAdjacentHTML("afterbegin",
    `<div style="background:#3a1512;color:#ffb4a8;padding:10px 16px">Boot error: ${esc(e.message)}</div>`);
});
