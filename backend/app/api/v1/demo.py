"""Static demonstration data. No session header is needed."""

from fastapi import APIRouter

from app.api.deps import PaymentServiceDep
from app.schemas.payment import MerchantDirectoryResponse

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
