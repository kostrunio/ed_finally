"""Background task recording portfolio value snapshots."""

import asyncio

from app import db
from app.context import AppContext
from app.portfolio import total_value

SNAPSHOT_INTERVAL = 30.0


def record_snapshot(ctx: AppContext) -> None:
    """Store the current total portfolio value."""
    conn = db.connect(ctx.db_path)
    try:
        db.insert_snapshot(conn, total_value(ctx, conn))
    finally:
        conn.close()


async def run_snapshots(ctx: AppContext, interval: float = SNAPSHOT_INTERVAL) -> None:
    """Record a snapshot every `interval` seconds until cancelled."""
    while True:
        await asyncio.sleep(interval)
        record_snapshot(ctx)
