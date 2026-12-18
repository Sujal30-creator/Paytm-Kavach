"""Static demonstration data. No session header is needed."""

from fastapi import APIRouter

from app.api.deps import PaymentServiceDep
from app.schemas.anomaly import ProfileDirectoryResponse
from app.schemas.payment import MerchantDirectoryResponse
from app.services.payments.anomaly import list_demo_profiles

router = APIRouter(prefix="/demo", tags=["demo"])


@router.get(
    "/merchants",
    response_model=MerchantDirectoryResponse,
    summary="List the synthetic demo merchants",
)
async def list_merchants(service: PaymentServiceDep) -> MerchantDirectoryResponse:
    """The fixed synthetic directory used for recipient comparison. Not real merchants, and a
    match against it is not verification."""
    return service.merchants()


@router.get(
    "/profiles",
    response_model=ProfileDirectoryResponse,
    summary="List synthetic customer profiles for personalised anomaly demonstration",
)
async def list_profiles() -> ProfileDirectoryResponse:
    """Synthetic customer personas and historical transaction previews. Demo only."""
    return list_demo_profiles()
