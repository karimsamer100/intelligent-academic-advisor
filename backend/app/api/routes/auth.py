"""Demo sign-in endpoints (signed tokens, no LLM)."""

from typing import Annotated

from fastapi import APIRouter, Depends, Request, Response

from app.api.deps import AuthServiceDependency, get_bearer_token, get_current_account, get_sign_in_limiter
from app.core.rate_limit import SignInLimiter
from app.services.auth_service import AuthenticationError
from app.schemas.auth import AuthAccount, SignInRequest, SignInResponse
from app.schemas.common import ErrorResponse
from app.services.auth_service import DemoAccount

router = APIRouter(prefix="/auth", tags=["auth"])


@router.post(
    "/sign-in",
    response_model=SignInResponse,
    summary="Sign in with a demo account",
    responses={
        401: {"model": ErrorResponse, "description": "Invalid credentials (one generic message)"},
        404: {"model": ErrorResponse, "description": "AUTH_MODE is off"},
        429: {"model": ErrorResponse, "description": "Too many failed attempts (Retry-After header)"},
    },
)
def sign_in(
    payload: SignInRequest,
    request: Request,
    auth: AuthServiceDependency,
    limiter: Annotated[SignInLimiter, Depends(get_sign_in_limiter)],
) -> SignInResponse:
    account_key = f"acct:{payload.role}:{payload.account_id.strip().upper()}"
    keys = [account_key, f"ip:{request.client.host if request.client else 'unknown'}"]
    limiter.check(keys)
    try:
        token, account = auth.sign_in(
            role=payload.role, account_id=payload.account_id, password=payload.password
        )
    except AuthenticationError:
        limiter.record_failure(keys)
        raise
    limiter.clear(account_key)
    return SignInResponse(token=token, account=account)


@router.get(
    "/me",
    response_model=AuthAccount,
    summary="The signed-in account",
    responses={401: {"model": ErrorResponse}},
)
def me(
    account: Annotated[DemoAccount, Depends(get_current_account)],
    auth: AuthServiceDependency,
) -> AuthAccount:
    return auth.to_public(account)


@router.post(
    "/sign-out",
    status_code=204,
    summary="Sign out: this token stops working",
    responses={401: {"model": ErrorResponse}},
)
def sign_out(
    _: Annotated[DemoAccount, Depends(get_current_account)],
    token: Annotated[str, Depends(get_bearer_token)],
    auth: AuthServiceDependency,
) -> Response:
    auth.sign_out(token)
    return Response(status_code=204)
