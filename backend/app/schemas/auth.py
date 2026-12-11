"""Auth contract: mirrors ``SignInRequest`` / ``AuthAccount`` in the frontend."""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class SignInRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    role: Literal["student", "advisor"]
    account_id: str = Field(min_length=1, max_length=64)
    password: str = Field(min_length=1, max_length=256)


class AuthAccount(BaseModel):
    role: Literal["student", "advisor"]
    account_id: str
    display_name: str
    first_name: str
    first_sign_in: bool


class SignInResponse(BaseModel):
    token: str
    account: AuthAccount
