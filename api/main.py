"""FastAPI application and the single HTTP entry point for the project."""

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

import config
from api.routers import ads, ai, analysis, health, settings, webhooks

config.reload_config()

app = FastAPI(
    title="Meta Lab API",
    description="A safe, read-only gateway for Meta ads data and anonymized analysis.",
    version="1.0.0",
)
app.add_middleware(
    CORSMiddleware,
    allow_origins=list(config.CORS_ORIGINS),
    allow_credentials=False,
    allow_methods=["GET", "POST"],
    allow_headers=["Content-Type"],
)
app.include_router(health.router, prefix="/api")
app.include_router(ads.router, prefix="/api")
app.include_router(analysis.router, prefix="/api")
app.include_router(ai.router, prefix="/api")
app.include_router(settings.router, prefix="/api")
app.include_router(webhooks.router, prefix="/api")
