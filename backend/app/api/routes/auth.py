"""Demo sign-in endpoints (stateless signed tokens, no LLM)."""

from typing import Annotated

from fastapi import APIRouter, Depends, Response

from app.api.deps import AuthServiceDependency, get_current_account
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
    },
)
def sign_in(payload: SignInRequest, auth: AuthServiceDependency) -> SignInResponse:
    token, account = auth.sign_in(
        role=payload.role, account_id=payload.account_id, password=payload.password
    )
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
    summary="Sign out (tokens are stateless: the client discards its token)",
    responses={401: {"model": ErrorResponse}},
)
def sign_out(_: Annotated[DemoAccount, Depends(get_current_account)]) -> Response:
    return Response(status_code=204)
