"""Aggregate router for the versioned API."""

from fastapi import APIRouter

from app.api.v1 import analysis, demo, health, incidents, payments

router = APIRouter()
router.include_router(health.router)
router.include_router(analysis.router)
router.include_router(payments.router)
router.include_router(incidents.router)
router.include_router(demo.router)
