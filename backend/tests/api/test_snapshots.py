"""Background snapshot task test."""

import asyncio

from app import db
from app.context import AppContext
from app.market import PriceCache
from app.snapshots import run_snapshots
from tests.api.fakes import FakeSource


async def test_run_snapshots_records_periodically(tmp_path):
    path = str(tmp_path / "test.db")
    db.init_db(path)
    cache = PriceCache()
    ctx = AppContext(db_path=path, cache=cache, source=FakeSource(cache))
    task = asyncio.create_task(run_snapshots(ctx, interval=0.01))
    await asyncio.sleep(0.05)
    task.cancel()
    conn = db.connect(path)
    try:
        snapshots = db.get_snapshots(conn)
    finally:
        conn.close()
    assert len(snapshots) >= 2
    assert snapshots[0]["total_value"] == 10000.0
