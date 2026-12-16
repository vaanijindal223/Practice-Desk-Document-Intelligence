"""FastAPI application entry point."""
from __future__ import annotations

import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from . import config, database
from .routes import auth as auth_routes
from .routes import chat as chat_routes
from .routes import documents as document_routes
from .routes import workspaces as workspace_routes
from .services import ocr
from .worker import worker

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("practice_desk")


@asynccontextmanager
async def lifespan(app: FastAPI):
    database.init_db()
    worker.start()
    logger.info("Backend ready. OCR available: %s", ocr.tesseract_available())
    yield
    worker.stop()


app = FastAPI(
    title="Practice Desk API",
    description="Multi-tenant document intelligence for accounting practices",
    version="1.0.0",
    lifespan=lifespan,
)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(auth_routes.router)
app.include_router(workspace_routes.router)
app.include_router(document_routes.router)
app.include_router(chat_routes.router)


@app.get("/health")
def health():
    return {
        "status": "ok",
        "database": str(config.DB_PATH),
        "ocr_available": ocr.tesseract_available(),
        "demo_mode": config.DEMO_MODE,
    }


@app.get("/")
def root():
    return {"name": "Practice Desk API", "docs": "/docs", "health": "/health"}
