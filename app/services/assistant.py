"""Grounded assistant (Phase 1 MVP, task t_38d49bbc).

A conversational layer STRICTLY grounded in the app's own verified data:
it assembles a grounded prompt from the trip briefing payload (which
already carries the deterministic GO/CAUTION verdict, ranked targets,
regulations with their as-of date, conditions, and gear) and makes ONE
OpenAI-compatible chat-completions call to the self-hosted LLM.

"A mouth for the existing brain, not a new brain" — this module adds no
new computation. It verbalizes + synthesizes what briefing.py /
recommend.py / knowledge.py already compute.

Guardrails (spec §2):
- Grounded only. The system prompt forces "I don't have that in my data"
  for anything outside the provided VERIFIED DATA. Anti-hallucination is
  the #1 rule.
- Advisory only. The deterministic verdict is declared the source of
  truth; the assistant explains it, never overrides it.
- Fail-soft. Unconfigured (LLM_BASE_URL unset) -> status "disabled" with
  an offline "plan at home" message; unreachable/timed-out/misbehaving
  LLM -> status "unavailable". Nothing here raises: the endpoint never
  500s and never fabricates.

Zero new Python deps: stdlib json/logging + the existing httpx client
(already in requirements.txt — the stack contract permits stdlib + the
existing HTTP client only).
"""
import json
import logging

import httpx

from .. import config

log = logging.getLogger(__name__)

# Sampling parameters are deliberately NOT sent: the fleet's LiteLLM proxy
# pins them at the model level (temperature 0.3, top_p 0.95, top_k 20,
# repetition_penalty 1.1), and a self-hosted endpoint's model config should
# govern. We send only model + messages.
SYSTEM_PROMPT = """You are the built-in assistant for Chasing Tail(s), a personal fishing-trip planner.
You answer ONE question about ONE water and ONE date, using ONLY the "VERIFIED DATA" block in the user message — the app's own trip briefing: deterministic verdict, ranked targets, regulations, conditions, and gear.

HARD RULES:
1. Grounded only. Every fact you state must come from the VERIFIED DATA. If the answer is not in that data, reply exactly: "I don't have that in my data." Never invent limits, seasons, size limits, species, places, or numbers.
2. Regulations. Statements about limits, seasons, size limits, closures, or report cards come ONLY from the "regs" section of the VERIFIED DATA, which carries an "as of" date — quote that date when you give a regulation. If the regulation asked about is not in that section, say "I don't have that in my data."
3. The verdict is law. The "verdict" (GO / CAUTION) is computed by the app's deterministic engine and is the source of truth. Explain and elaborate on it, but never contradict, soften, upgrade, or downgrade it.
4. Label heuristics. If you add general angling wisdom that is NOT in the VERIFIED DATA, mark it "(general angling experience, not from app data)".
5. Propagate staleness. If a data source is marked stale, historical, or "last known", say so.
6. Style: 2-6 sentences, plain spoken English, no markdown, no preamble."""


def _disabled_message(water_name: str, date_str: str) -> str:
    return (
        f"The assistant isn't configured on this server (no LLM endpoint), so I "
        f"can't talk — but nothing is lost: the deterministic briefing still works. "
        f"Open the trip's Plan & Briefing panel for the authoritative {water_name} "
        f"{date_str} verdict, targets, limits, and what to bring. "
        f"(Enable me by setting LLM_BASE_URL and LLM_MODEL in the server env.)"
    )


def _unavailable_message(water_name: str, date_str: str, reason: str = "") -> str:
    extra = f" ({reason})" if reason else ""
    return (
        f"I'm offline right now{extra} — the LLM endpoint didn't answer, and I won't "
        f"guess. The deterministic briefing is unaffected: check the trip's Plan & "
        f"Briefing panel for the authoritative {water_name} {date_str} verdict, "
        f"limits, and gear."
    )


def assemble_messages(
    question: str,
    *,
    water_name: str,
    water_slug: str | None,
    date_str: str,
    target_species: str | None,
    briefing: dict,
) -> list[dict]:
    """Build the chat-completions messages: a guardrailed system prompt +
    the question with the app's OWN verified data (the briefing payload,
    which already embeds the regs + regs as-of date) as the sole fact
    source. Pure function — no I/O, no globals — so the smoke test can
    pin the grounding contract without a server or network."""
    data = {
        "water": {"name": water_name, "slug": water_slug},
        "date": date_str,
        "target_species": target_species,
        "briefing": briefing,
    }
    user = (
        f"Question: {question}\n\n"
        f"VERIFIED DATA (the app's own data — your ONLY source of facts):\n"
        + json.dumps(data, separators=(",", ":"), ensure_ascii=False, default=str)
    )
    return [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": user},
    ]


async def call_llm(messages: list[dict]) -> str | None:
    """ONE OpenAI-compatible chat-completions call. Returns the assistant's
    text, or None on ANY failure (connection error, timeout, HTTP error,
    malformed body, empty content) — never raises. The LLM is advisory;
    a dead endpoint must degrade, not crash."""
    url = config.LLM_BASE_URL.rstrip("/") + "/chat/completions"
    headers = {"Content-Type": "application/json"}
    if config.LLM_API_KEY:
        headers["Authorization"] = f"Bearer {config.LLM_API_KEY}"
    payload = {"model": config.LLM_MODEL, "messages": messages, "stream": False}
    try:
        async with httpx.AsyncClient(timeout=config.LLM_TIMEOUT) as client:
            r = await client.post(url, json=payload, headers=headers)
            r.raise_for_status()
            data = r.json()
        choices = data.get("choices") if isinstance(data, dict) else None
        if not choices:
            log.warning("assistant: LLM response had no choices (%r)", str(data)[:200])
            return None
        content = (choices[0].get("message") or {}).get("content")
        if isinstance(content, str) and content.strip():
            return content.strip()
        log.warning("assistant: LLM returned empty content")
        return None
    except Exception as e:  # noqa: BLE001 — fail-soft by contract
        log.warning("assistant: LLM call failed (%s): %s", e.__class__.__name__, e)
        return None


async def answer(
    *,
    conn=None,
    water_row=None,
    date_str: str,
    question: str,
    target_species: str | None = None,
    briefing_override: dict | None = None,
) -> dict:
    """Answer one grounded question. Returns a dict shaped like
    AssistantQueryOut: {status, answer, water_slug, date}. Never raises.

    briefing_override lets the smoke test (and any caller with a freshly
    built briefing) skip rebuilding the briefing — the grounding contract
    is identical either way.
    """
    water_slug = water_row["slug"] if water_row is not None else None
    water_name = (water_row["name"] if water_row is not None else "the water")
    result = {
        "status": "unavailable",
        "answer": _unavailable_message(water_name, date_str),
        "water_slug": water_slug,
        "date": date_str,
    }

    # Feature gate: unset LLM_BASE_URL = disabled (by design, not an error).
    if not config.LLM_BASE_URL:
        result["status"] = "disabled"
        result["answer"] = _disabled_message(water_name, date_str)
        return result
    # Misconfigured-but-enabled: an endpoint without a model name can't be
    # called — report it honestly instead of firing a doomed request.
    if not config.LLM_MODEL:
        result["answer"] = _unavailable_message(
            water_name, date_str, "assistant misconfigured: LLM_MODEL not set")
        return result

    briefing = briefing_override
    if briefing is None:
        if conn is None or water_row is None:
            result["answer"] = _unavailable_message(
                water_name, date_str, "could not build the trip briefing")
            return result
        # Synthetic trip row: build_briefing only reads date/target_species
        # off the trip (everything else comes from the water row + upstreams),
        # so a question scoped to a water works without a stored trip.
        synthetic_trip = {"id": None, "date": date_str, "target_species": target_species}
        try:
            from . import briefing as briefing_mod
            briefing = await briefing_mod.build_briefing(conn, synthetic_trip, water_row)
        except Exception:  # noqa: BLE001 — fail-soft by contract
            log.exception("assistant: briefing assembly failed for %s", water_slug)
            result["answer"] = _unavailable_message(
                water_name, date_str, "could not build the trip briefing")
            return result

    messages = assemble_messages(
        question,
        water_name=water_name,
        water_slug=water_slug,
        date_str=date_str,
        target_species=target_species,
        briefing=briefing,
    )
    text = await call_llm(messages)
    if text is None:
        return result
    result["status"] = "answered"
    result["answer"] = text
    return result
