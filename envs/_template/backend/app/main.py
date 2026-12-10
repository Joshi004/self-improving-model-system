"""APP's backend: the only code that writes the database.

Copy the patterns from envs/todo/backend/app/main.py:
  - a psycopg ConnectionPool opened in the lifespan;
  - every write records an `activity` row, actor from the X-Actor header;
  - errors are plain sentences that name the valid ids / values (the agent reads them);
  - /health and /meta/today (the world's clock, from sims_world: read on every request, since a
    reset can load another world).
"""

import os
from contextlib import asynccontextmanager
from datetime import date, datetime

from fastapi import FastAPI, HTTPException
from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool
from pydantic import BaseModel

DATABASE_URL = os.environ["DATABASE_URL"]
pool = ConnectionPool(DATABASE_URL, kwargs={"row_factory": dict_row}, open=False)


@asynccontextmanager
async def lifespan(_: FastAPI):
    pool.open(wait=True, timeout=30)
    yield
    pool.close()


app = FastAPI(title="APP backend", version="1.0.0", lifespan=lifespan)


@app.get("/health")
def health() -> dict[str, str]:
    with pool.connection() as conn:
        conn.execute("SELECT 1")
    return {"status": "ok"}


class WorldClock(BaseModel):
    today: date
    now: datetime  # the world's local date and time, fixed for the whole attempt
    world: str


@app.get("/meta/today")
def today() -> WorldClock:
    with pool.connection() as conn:
        row = conn.execute("SELECT name, now FROM sims_world").fetchone()
    if row is None:
        raise HTTPException(500, "the world has no clock (sims_world is empty)")
    return WorldClock(today=row["now"].date(), now=row["now"], world=row["name"])
