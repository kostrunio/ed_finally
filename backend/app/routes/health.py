"""Health check endpoint."""

from fastapi import APIRouter

router = APIRouter(prefix="/api", tags=["system"])


@router.get("/health")
async def health() -> dict:
    """Report that the service is up."""
    return {"status": "ok"}
