"""Focus Groups API — синтетические фокус-группы через LLM-персон."""
from __future__ import annotations

import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from .config import settings  # noqa: F401
from .database import AsyncSessionLocal, dispose_engines
from .routers import (
    products_router,
    personas_router,
    hypotheses_router,
    sessions_router,
)
from . import storage

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s [%(name)s] %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
)
log = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    # startup
    async with AsyncSessionLocal() as db:
        count = await storage.fail_stale_running(db)
        if count:
            log.warning("Reset %d stale running sessions to failed", count)
    yield
    # shutdown
    await dispose_engines()


app = FastAPI(title="Focus Groups API", version="0.1.0", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

PREFIX = "/api/focus-groups"

app.include_router(products_router, prefix=PREFIX)
app.include_router(personas_router, prefix=PREFIX)
app.include_router(hypotheses_router, prefix=PREFIX)
app.include_router(sessions_router, prefix=PREFIX)


@app.get("/health")
def health():
    return {"status": "ok", "service": "focus-groups"}


if __name__ == "__main__":
    import uvicorn
    uvicorn.run("main:app", host="0.0.0.0", port=8007, reload=True)
