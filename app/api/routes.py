from fastapi import (
    APIRouter,
    Depends,
    Header,
    HTTPException,
)

from app.core.security import (
    Principal,
    get_current_principal,
)
from app.models.drug import DrugRequest
from app.services.drug_service import (
    IdempotencyConflictError,
    create_drug_service,
)


router = APIRouter()


@router.get("/auth/me")
def current_identity(
    principal: Principal = Depends(
        get_current_principal
    ),
):
    return {
        "authenticated": True,
        "user_id": principal.user_id,
        "tenant_id": principal.tenant_id,
        "role": principal.role,
    }


@router.post("/drugs")
def create_drug(
    drug: DrugRequest,
    principal: Principal = Depends(
        get_current_principal
    ),
    idempotency_key: str | None = Header(
        default=None,
        min_length=1,
        max_length=255,
    ),
):
    try:
        return create_drug_service(
            drug,
            tenant_id=principal.tenant_id,
            user_id=principal.user_id,
            idempotency_key=idempotency_key,
        )
    except IdempotencyConflictError as error:
        raise HTTPException(
            status_code=422,
            detail=(
                "This Idempotency-Key was already used "
                "with different drug details."
            ),
        ) from error
