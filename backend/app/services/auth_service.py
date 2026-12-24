"""Demo accounts, sign-in and token resolution (deterministic, no LLM)."""

from __future__ import annotations

import json
from collections.abc import Callable
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from app.core.exceptions import AppError
from app.core.security import (
    RevokedTokens,
    Role,
    TokenError,
    hash_password,
    issue_token,
    verify_password,
    verify_token,
)
from app.schemas.auth import AuthAccount


class AuthenticationError(AppError):
    status_code = 401
    code = "UNAUTHORIZED"
    message = "Authentication is required or the credentials are invalid."


class ForbiddenRoleError(AppError):
    status_code = 403
    code = "FORBIDDEN"
    message = "This account is not allowed to use this resource."


class AuthDisabledError(AppError):
    status_code = 404
    code = "AUTH_DISABLED"
    message = "Sign-in is not enabled."


@dataclass(frozen=True, slots=True)
class DemoAccount:
    role: Role
    account_id: str
    display_name: str
    first_name: str
    password_hash: str
    student_id: str | None = None  # students: the bound backend student id
    assigned_student_ids: frozenset[str] = frozenset()  # advisors


@lru_cache(maxsize=4)
def load_demo_accounts(path: str) -> dict[tuple[Role, str], DemoAccount]:
    raw = json.loads(Path(path).read_text(encoding="utf-8"))
    accounts: dict[tuple[Role, str], DemoAccount] = {}
    for item in raw.get("students", []):
        accounts[("student", item["account_id"])] = DemoAccount(
            role="student",
            account_id=item["account_id"],
            display_name=item["display_name"],
            first_name=item["first_name"],
            password_hash=item["password_hash"],
            student_id=item["student_id"],
        )
    for item in raw.get("advisors", []):
        accounts[("advisor", item["account_id"])] = DemoAccount(
            role="advisor",
            account_id=item["account_id"],
            display_name=item["display_name"],
            first_name=item["first_name"],
            password_hash=item["password_hash"],
            assigned_student_ids=frozenset(item.get("assigned_student_ids", [])),
        )
    return accounts


# Used to spend the same time on unknown accounts as on known ones.
_DUMMY_HASH = hash_password("not-a-real-password", salt=b"\x00" * 16)


@dataclass(frozen=True, slots=True)
class Identity:
    account: DemoAccount


class AuthService:
    def __init__(
        self,
        *,
        accounts: dict[tuple[Role, str], DemoAccount],
        secret: str,
        has_confirmed_import: Callable[[str], bool] | None = None,
        revoked: RevokedTokens | None = None,
    ) -> None:
        self._revoked = revoked if revoked is not None else RevokedTokens()
        self._accounts = accounts
        self._secret = secret
        # GROUP 2 plugs the real check in; until then nobody has an import.
        self._has_confirmed_import = has_confirmed_import or (lambda _student_id: False)

    def to_public(self, account: DemoAccount) -> AuthAccount:
        first = False
        if account.role == "student":
            first = not self._has_confirmed_import(account.student_id or "")
        return AuthAccount(
            role=account.role,
            account_id=account.account_id,
            display_name=account.display_name,
            first_name=account.first_name,
            first_sign_in=first,
        )

    def sign_in(self, *, role: Role, account_id: str, password: str) -> tuple[str, AuthAccount]:
        # IDs are printed in capitals; "99p0001" is the same person.
        account = self._accounts.get((role, account_id.strip())) or self._accounts.get(
            (role, account_id.strip().upper())
        )
        ok = verify_password(password, account.password_hash if account else _DUMMY_HASH)
        if account is None or not ok:
            raise AuthenticationError()
        token = issue_token(self._secret, account_id=account.account_id, role=account.role)
        return token, self.to_public(account)

    def advisor_for(self, student_id: str) -> DemoAccount | None:
        """The advisor assigned to a student (first by account id), if any."""

        advisors = sorted(
            (a for (role, _), a in self._accounts.items() if role == "advisor"),
            key=lambda a: a.account_id,
        )
        return next((a for a in advisors if student_id in a.assigned_student_ids), None)

    def authenticate(self, token: str) -> DemoAccount:
        try:
            claims = verify_token(self._secret, token)
        except TokenError:
            raise AuthenticationError() from None
        account = self._accounts.get((claims.role, claims.account_id))
        if account is None or token in self._revoked:
            raise AuthenticationError()
        return account

    def sign_out(self, token: str) -> None:
        """The token stops working now, not when it expires."""

        try:
            self._revoked.add(token, verify_token(self._secret, token).expires_at)
        except TokenError:
            raise AuthenticationError() from None
