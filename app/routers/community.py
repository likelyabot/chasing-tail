"""Catch-import API: FishBrain manual imports (the relocated importer).

The Community TAB was cut (task t_ecd42a85) — the "community" concept
overpromised a social feed. What remained genuinely useful is the FishBrain
CSV/JSON importer (fuzzy column parse, water matching, batch undo), now
surfaced as a quiet "Import catches" card under the Trips tab. These
endpoints keep their /api/community paths (stable contract; the Reddit feed
API stays behind them, disabled by default, for a later phase).

GET    /api/community?water_slug=&days=7   FishBrain imports + Reddit feed bundle
POST   /api/community/fishbrain/import     paste a FishBrain CSV/JSON export
DELETE /api/community/fishbrain/import/{batch_id}   undo an import batch
"""
import sqlite3
import uuid
from collections.abc import Iterator

from fastapi import APIRouter, Depends, HTTPException, Query, Request

from .. import config, db
from ..services import community as comm
from ..services.rawbody import drain_body, receive_bounded

router = APIRouter(prefix="/api/community", tags=["community"])

# Bulk imports commit in CHUNKS (per N rows) instead of one giant
# transaction: each commit releases the SQLite write lock briefly, so
# concurrent writers (a catch logged mid-import) wait milliseconds, not the
# whole import — combined with busy_timeout this keeps the API responsive.
IMPORT_COMMIT_CHUNK = 200


def get_conn() -> Iterator[sqlite3.Connection]:
    conn = db.connect()
    try:
        yield conn
    finally:
        conn.close()


@router.get("")
async def community(
    water_slug: str | None = None,
    days: int = Query(default=7, ge=1, le=3650),
    conn: sqlite3.Connection = Depends(get_conn),
):
    """FishBrain imports + Reddit feed, both filtered by water (when given)
    and the recency window. Reddit is disabled (not errored) unless the
    REDDIT_* env vars are set."""
    if water_slug is not None and db.get_water_by_slug(conn, water_slug) is None:
        raise HTTPException(404, f"water '{water_slug}' not found")
    return await comm.build_community_bundle(conn, water_slug, days)


@router.post("/fishbrain/import")
async def fishbrain_import(
    request: Request,
    source_label: str | None = None,
    conn: sqlite3.Connection = Depends(get_conn),
):
    """Accept a pasted FishBrain export (CSV or JSON) as raw text.

    Fuzzy column detection + tolerant date parsing; unparseable rows are
    skipped and counted, never fatal. Returns the normalized rows plus
    their matched water (null = "Other").
    """
    # Pre-check the declared size BEFORE buffering anything (mirrors the
    # photos router): a multi-GB POST is drained to its declared length
    # (bounded by the hard ceiling) and rejected with 413, instead of being
    # received fully into RAM before the 2 MB cap could even be checked.
    clen = request.headers.get("content-length")
    if clen is not None and clen.isdigit() and int(clen) > comm.MAX_EXPORT_BYTES:
        await drain_body(request, min(int(clen), config.BODY_DRAIN_CEILING))
        raise HTTPException(413, "export too large (max 2 MB)")

    # Memory-bounded read — also covers chunked bodies and lying
    # Content-Length headers (anything past the cap is drained, not kept).
    raw, total = await receive_bounded(
        request, comm.MAX_EXPORT_BYTES, config.BODY_DRAIN_CEILING
    )
    if total > comm.MAX_EXPORT_BYTES:
        raise HTTPException(413, "export too large (max 2 MB)")
    if not raw.strip():
        raise HTTPException(400, "empty export — paste a FishBrain CSV or JSON export")
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        raise HTTPException(400, "export must be UTF-8 text")
    try:
        rows, skipped = comm.parse_fishbrain_export(text)
    except ValueError as e:
        raise HTTPException(400, str(e))
    if not rows:
        raise HTTPException(400, f"no usable rows (skipped {skipped})")

    batch_id = uuid.uuid4().hex[:12]
    now = comm._utcnow()
    label = (source_label or "FishBrain import").strip()[:100] or "FishBrain import"
    conn.execute(
        "INSERT INTO fishbrain_batches (batch_id, imported_at, row_count, source_label) "
        "VALUES (?,?,?,?)",
        (batch_id, now, len(rows), label),
    )
    for i, r in enumerate(rows):
        conn.execute(
            """INSERT INTO fishbrain_rows
               (batch_id, imported_at, species, date, weight_lb, length_in,
                location, notes, photo_url)
               VALUES (?,?,?,?,?,?,?,?,?)""",
            (batch_id, now, r["species"], r["date"], r["weight_lb"], r["length_in"],
             r["location"], r["notes"], r["photo_url"]),
        )
        # Periodic commit: release the write lock between chunks so other
        # writers are not queued behind the entire import (see
        # IMPORT_COMMIT_CHUNK).
        if (i + 1) % IMPORT_COMMIT_CHUNK == 0:
            conn.commit()
    conn.commit()
    # Gate review R1-MED: rows whose species column was unrecognized import
    # as species-less — surface the count so the user sees it instead of
    # discovering empty species in the feed later.
    species_missing = sum(1 for r in rows if not r.get("species"))
    return {
        "batch_id": batch_id,
        "imported": len(rows),
        "skipped": skipped,
        "species_missing": species_missing,
        "rows": [{**r, "water": comm.match_water(r.get("location") or "")} for r in rows],
    }


@router.delete("/fishbrain/import/{batch_id}")
def fishbrain_delete(batch_id: str, conn: sqlite3.Connection = Depends(get_conn)):
    """Undo an import batch (rows cascade-delete with the batch)."""
    deleted = conn.execute(
        "SELECT COUNT(*) FROM fishbrain_rows WHERE batch_id=?", (batch_id,)
    ).fetchone()[0]
    cur = conn.execute("DELETE FROM fishbrain_batches WHERE batch_id=?", (batch_id,))
    conn.commit()
    if cur.rowcount == 0:
        raise HTTPException(404, f"batch '{batch_id}' not found")
    return {"batch_id": batch_id, "deleted_rows": deleted}
