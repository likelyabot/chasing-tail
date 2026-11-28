"""Bounded raw-body intake for hand-rolled (non-python-multipart) endpoints.

Two primitives, both over ASGI ``request.receive()``:

* ``drain_body`` — consume up to N bytes (or until the stream ends) WITHOUT
  keeping them. Used when the body is already known to be oversized: the
  client is made to finish its POST so it sees a clean 413 instead of a
  broken pipe, and we burn bounded time/memory on the junk.

* ``receive_bounded`` — read a body we intend to process, with a HARD memory
  bound: at most ``cap + 1`` bytes are accumulated (enough to know the body
  exceeds the cap), and anything beyond that is drained up to ``ceiling``
  total bytes. Covers the three ways a body can exceed its cap: a truthful
  Content-Length, a chunked body with no declared length, and a LYING
  Content-Length (declares 100 bytes, streams gigabytes).

Nothing here raises on a slow or hostile stream; callers decide the HTTP
response. (Stack contract: stdlib only — no new dependencies.)
"""
import logging

log = logging.getLogger(__name__)


async def drain_body(request, limit: int) -> int:
    """Consume up to ``limit`` bytes of the pending request body.

    Stops early when the client finishes the body. Returns the number of
    bytes actually consumed.
    """
    received = 0
    while received < limit:
        msg = await request.receive()
        chunk = msg.get("body", b"")
        received += len(chunk)
        if not msg.get("more_body", False):
            break
    return received


async def receive_bounded(request, cap: int, ceiling: int) -> tuple[bytes, int]:
    """Read the request body with a hard memory bound.

    Returns ``(body, total)`` where ``body`` holds at most ``cap + 1`` bytes
    and ``total`` is the full number of bytes received from the stream.
    Once the cap is crossed we keep draining (so the client gets a clean
    response) but stop consuming entirely at ``ceiling`` total bytes — a
    multi-GB body cannot pin our memory or block us indefinitely.
    """
    buf = bytearray()
    total = 0
    while True:
        msg = await request.receive()
        chunk = msg.get("body", b"")
        total += len(chunk)
        space = cap + 1 - len(buf)
        if space > 0:
            buf.extend(chunk[:space])
        if not msg.get("more_body", False):
            break
        if total >= ceiling:
            log.warning(
                "request body exceeded the %d MB drain ceiling — "
                "stopping consumption and answering", ceiling >> 20,
            )
            break
    return bytes(buf), total
