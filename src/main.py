"""Focus Groups API — синтетические фокус-группы через LLM-персон.

Все роуты под /api/focus-groups. Аутентификации нет (тестовый режим).
"""
from __future__ import annotations

import logging

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from .config import settings  # noqa: F401  (импорт инициализирует Settings на старте)
from .routers import (
    products_router,
    personas_router,
    hypotheses_router,
    sessions_router,
)

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s [%(name)s] %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
)
log = logging.getLogger(__name__)

app = FastAPI(title="Focus Groups API", version="0.1.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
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
