"""Weather panel data: NWS forecast + Open-Meteo hourly + USGS gauge level."""
from typing import Any
import sqlite3
from collections.abc import Iterator

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import JSONResponse

from .. import db
from ..services import weather as wx

router = APIRouter(prefix="/api/weather", tags=["weather"])


def _strip_internals(obj: Any) -> Any:
    """Recursively drop underscore-prefixed keys from a JSON-shaped value.

    Public bundles must not leak server-side bookkeeping (e.g. the
    ``_fetched_ts`` epoch the cache layer attaches to raw upstream payloads)
    — underscore keys are an internal convention, full stop.
    """
    if isinstance(obj, dict):
        return {k: _strip_internals(v) for k, v in obj.items() if not k.startswith("_")}
    if isinstance(obj, list):
        return [_strip_internals(v) for v in obj]
    return obj


def get_conn() -> Iterator[sqlite3.Connection]:
    conn = db.connect()
    try:
        yield conn
    finally:
        conn.close()


@router.get("/{water_slug}")
async def weather_for_water(water_slug: str, conn: sqlite3.Connection = Depends(get_conn)):
    row = db.get_water_by_slug(conn, water_slug)
    if not row:
        raise HTTPException(404, f"water '{water_slug}' not found")
    bundle = await wx.weather_bundle(dict(row))
    bundle = _strip_internals(bundle)  # no _fetched_ts & co. in the public API
    # Surface per-source failures as 200-with-errors (panel degrades gracefully).
    if bundle["nws"].get("error") and bundle["open_meteo"].get("error"):
        # All sources failed: 502, but carry the bundle so per-source error
        # details reach the client (a bare HTTPException would discard them).
        return JSONResponse(status_code=502, content=bundle)
    return bundle
