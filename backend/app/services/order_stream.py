"""G3 live order tracking: SSE status stream backed by the order simulator."""
from __future__ import annotations

import time
from typing import Iterator
from uuid import UUID

from app.database import SessionLocal
from app.models import User
from app.services import commerce_service


def iter_order_status(user_id: UUID, order_id: str, poll_interval: float | None = None) -> Iterator[dict]:
    """Yield status/heartbeat events until the order reaches a terminal state.

    Each tick uses a short-lived DB session so a long-lived stream never holds
    a connection open, and status advancement is shared with `track_order`.
    """
    interval = poll_interval if poll_interval is not None else commerce_service.ORDER_STREAM_POLL_SECONDS
    last_status: str | None = None

    while True:
        db = SessionLocal()
        try:
            user = db.get(User, user_id)
            if user is None:
                yield {"type": "error", "message": "User not found"}
                return
            try:
                snapshot = commerce_service.get_order(db, user, order_id)
            except Exception as exc:
                yield {"type": "error", "message": str(exc)}
                return
        finally:
            db.close()

        if snapshot["status"] != last_status or snapshot["is_terminal"]:
            last_status = snapshot["status"]
            yield {"type": "order_status", "order": snapshot}
        else:
            yield {"type": "heartbeat", "order_id": order_id, "status": snapshot["status"]}

        if snapshot["is_terminal"]:
            yield {"type": "done", "order_id": order_id, "status": snapshot["status"]}
            return
        time.sleep(interval)
