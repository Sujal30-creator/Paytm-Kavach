"""Aggregate router for the versioned API."""

from fastapi import APIRouter

from app.api.v1 import analysis, health

router = APIRouter()
router.include_router(health.router)
router.include_router(analysis.router)
