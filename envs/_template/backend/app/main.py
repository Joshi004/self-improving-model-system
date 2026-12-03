"""APP's backend: the only code that writes the database.

Copy the patterns from envs/todo/backend/app/main.py:
  - a psycopg ConnectionPool opened in the lifespan;
  - every write records an `activity` row, actor from the X-Actor header;
  - errors are plain sentences that name the valid ids / values (the agent reads them);
  - /health and /meta/today.
"""

import os
from contextlib import asynccontextmanager
from datetime import date

from fastapi import FastAPI
from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool

DATABASE_URL = os.environ["DATABASE_URL"]
TODAY = date.fromisoformat(os.environ.get("SIMS_TODAY", "2026-12-03"))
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


@app.get("/meta/today")
def today() -> dict[str, date]:
    return {"today": TODAY}
