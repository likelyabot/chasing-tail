"""Grounded assistant (Phase 1 MVP, task t_38d49bbc).

POST /api/assistant/query — a question + the trip context (water_slug or
trip_id, optional date). Assembles a grounded prompt from the app's OWN
verified data (the trip briefing payload + that water's regs) and makes
ONE chat-completions call to the self-hosted LLM (config via env only).

Fail-soft by contract: unconfigured/unreachable LLM -> 200 with status
"disabled"/"unavailable" and an offline message pointing at the
deterministic briefing — never a 500, never a fabrication. The assistant
is advisory commentary; the deterministic GO/CAUTION verdict in the UI
remains the source of truth.
"""
import logging
import sqlite3
from collections.abc import Iterator
from datetime import date

from fastapi import APIRouter, Depends, HTTPException

from .. import db
from ..models import AssistantQueryIn, AssistantQueryOut
from ..services import assistant

log = logging.getLogger(__name__)

router = APIRouter(prefix="/api/assistant", tags=["assistant"])


def get_conn() -> Iterator[sqlite3.Connection]:
    conn = db.connect()
    try:
        yield conn
    finally:
        conn.close()


@router.post("/query", response_model=AssistantQueryOut)
async def query(body: AssistantQueryIn,
                conn: sqlite3.Connection = Depends(get_conn)) -> dict:
    # Resolve the trip context: an explicit water_slug, or a stored trip
    # (whose water + date + target species are inherited; an explicit
    # date overrides the trip's).
    target_species: str | None = None
    if body.trip_id is not None:
        trip = conn.execute(
            "SELECT * FROM trips WHERE id = ?", (body.trip_id,)
        ).fetchone()
        if not trip:
            raise HTTPException(404, f"trip {body.trip_id} not found")
        water = conn.execute(
            "SELECT * FROM waters WHERE id = ?", (trip["water_id"],)
        ).fetchone()
        if not water:  # FK-integrity paranoia: a dangling water_id must not 500
            raise HTTPException(404, "trip's water not found")
        date_str = body.date or trip["date"]
        target_species = trip["target_species"]
    else:
        slug = (body.water_slug or "").strip()
        water = db.get_water_by_slug(conn, slug)
        if not water:
            raise HTTPException(404, f"water '{slug}' not found")
        date_str = body.date or date.today().isoformat()

    return await assistant.answer(
        conn=conn,
        water_row=water,
        date_str=date_str,
        question=body.question,
        target_species=target_species,
    )
