"""Demo sign-in and roles (G1): tokens, role isolation, per-student sessions."""

from __future__ import annotations

import json
import time
from pathlib import Path

import pytest

import app.api.deps as api_deps
from app.core import security
from app.core.config import Settings
from app.llm.contracts import GenerationResponse
from tests.test_chat_api import Harness, _tool_turn

SECRET = "unit-test-secret-" + "x" * 32
PASSWORDS = {
    ("student", "99P0001"): "Demo-Student-1!",
    ("student", "99P0004"): "Demo-Student-4!",
    ("student", "99P0002"): "Demo-Student-2!",
    ("advisor", "ST-0217"): "Demo-Advisor-1!",
}
SIGN_IN = "/api/v1/auth/sign-in"
ME = "/api/v1/auth/me"
SIGN_OUT = "/api/v1/auth/sign-out"
SESSIONS = "/api/v1/chat/sessions"


@pytest.fixture
def demo(monkeypatch: pytest.MonkeyPatch) -> Harness:
    return Harness(monkeypatch, auth_mode="demo", auth_secret=SECRET, dev_student_id=None)


def sign_in(h: Harness, role: str, account_id: str, password: str | None = None):
    pw = password if password is not None else PASSWORDS[(role, account_id)]
    return h.client.post(SIGN_IN, json={"role": role, "account_id": account_id, "password": pw})


def bearer(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def token_for(h: Harness, role: str, account_id: str) -> str:
    response = sign_in(h, role, account_id)
    assert response.status_code == 200, response.text
    return response.json()["token"]


# ------------------------------------------------------------- sign-in
def test_student_sign_in_ok(demo: Harness) -> None:
    response = sign_in(demo, "student", "99P0001")
    assert response.status_code == 200
    body = response.json()
    assert set(body) == {"token", "account"}
    assert body["account"] == {
        "role": "student",
        "account_id": "99P0001",
        "display_name": "Demo Student One",
        "first_name": "Demo",
        "first_sign_in": True,  # no confirmed import exists yet (GROUP 2)
    }
    assert "password" not in response.text and "scrypt" not in response.text
    claims = security.verify_token(SECRET, body["token"])
    assert (claims.account_id, claims.role) == ("99P0001", "student")
    assert 0 < claims.expires_at - time.time() <= 8 * 3600


def test_advisor_sign_in_ok_and_never_first_sign_in(demo: Harness) -> None:
    body = sign_in(demo, "advisor", "ST-0217").json()
    assert body["account"]["role"] == "advisor"
    assert body["account"]["first_sign_in"] is False


def test_wrong_password_wrong_role_unknown_account_share_one_response(demo: Harness) -> None:
    bad = [
        sign_in(demo, "student", "99P0001", "nope"),
        sign_in(demo, "advisor", "99P0001", "Demo-Student-1!"),  # right pw, wrong role
        sign_in(demo, "student", "ST-0217", "Demo-Advisor-1!"),  # right pw, wrong role
        sign_in(demo, "student", "00NOBODY", "whatever"),
    ]
    assert {r.status_code for r in bad} == {401}
    assert len({r.text for r in bad}) == 1
    assert "99P0001" not in bad[0].text


def test_sign_in_body_rejects_unknown_fields(demo: Harness) -> None:
    response = demo.client.post(
        SIGN_IN,
        json={"role": "student", "account_id": "99P0001", "password": "x", "student_id": "DEMO-STUDENT-002"},
    )
    assert response.status_code == 422


# ------------------------------------------------------- token handling
def test_me_and_sign_out(demo: Harness) -> None:
    token = token_for(demo, "student", "99P0001")
    me = demo.client.get(ME, headers=bearer(token))
    assert me.status_code == 200 and me.json()["account_id"] == "99P0001"
    assert demo.client.post(SIGN_OUT, headers=bearer(token)).status_code == 204
    assert demo.client.post(SIGN_OUT).status_code == 401


def test_expired_token_is_401(demo: Harness) -> None:
    expired = security.issue_token(
        SECRET, account_id="99P0001", role="student", now=time.time() - 9 * 3600
    )
    assert demo.client.get(ME, headers=bearer(expired)).status_code == 401
    assert demo.client.get(SESSIONS, headers=bearer(expired)).status_code == 401


def test_tampered_tokens_are_401(demo: Harness) -> None:
    token = token_for(demo, "student", "99P0001")
    header, payload, signature = token.split(".")
    forged_payload = security._b64e(
        json.dumps(
            {"sub": "ST-0217", "role": "advisor", "iat": 0, "exp": int(time.time()) + 3600}
        ).encode()
    )
    none_header = security._b64e(json.dumps({"alg": "none", "typ": "JWT"}).encode())
    wrong_secret = security.issue_token("another-secret-" + "y" * 32, account_id="99P0001", role="student")
    for bad in (
        f"{header}.{forged_payload}.{signature}",
        f"{none_header}.{payload}.",
        f"{none_header}.{payload}.{signature}",
        wrong_secret,
        token[:-2] + ("AA" if not token.endswith("AA") else "BB"),
        "not-a-token",
        "a.b.c",
    ):
        assert demo.client.get(ME, headers=bearer(bad)).status_code == 401, bad


def test_token_for_removed_account_is_401(demo: Harness) -> None:
    ghost = security.issue_token(SECRET, account_id="99P9999", role="student")
    assert demo.client.get(ME, headers=bearer(ghost)).status_code == 401


def test_non_bearer_authorization_is_401(demo: Harness) -> None:
    token = token_for(demo, "student", "99P0001")
    assert demo.client.get(ME, headers={"Authorization": f"Basic {token}"}).status_code == 401
    assert demo.client.get(ME, headers={"Authorization": "Bearer "}).status_code == 401


# --------------------------------------------- demo mode: routes need a token
@pytest.mark.parametrize(
    ("method", "path"),
    [
        ("post", "/api/v1/chat"),
        ("get", SESSIONS),
        ("get", f"{SESSIONS}/abc"),
        ("delete", f"{SESSIONS}/abc"),
        ("get", "/api/v1/student/summary"),
        ("get", ME),
    ],
)
def test_no_token_in_demo_mode_is_401(demo: Harness, method: str, path: str) -> None:
    kwargs = {"json": {"message": "hi"}} if method == "post" else {}
    response = getattr(demo.client, method)(path, **kwargs)
    assert response.status_code == 401
    assert response.json()["error"]["code"] == "UNAUTHORIZED"


def test_dev_student_id_is_ignored_in_demo_mode(monkeypatch: pytest.MonkeyPatch) -> None:
    h = Harness(monkeypatch, auth_mode="demo", auth_secret=SECRET)  # dev id stays set
    assert h.client.get(SESSIONS).status_code == 401


def test_advisor_token_cannot_use_student_routes(demo: Harness) -> None:
    token = token_for(demo, "advisor", "ST-0217")
    for path in (SESSIONS, "/api/v1/student/summary"):
        response = demo.client.get(path, headers=bearer(token))
        assert response.status_code == 403
        assert response.json()["error"]["code"] == "FORBIDDEN"
    assert demo.client.post("/api/v1/chat", json={"message": "hi"}, headers=bearer(token)).status_code == 403


def test_student_token_cannot_pass_advisor_dependency(demo: Harness) -> None:
    @demo.app.get("/_probe/advisor")
    def probe(advisor: api_deps.CurrentAdvisorDependency) -> dict[str, str]:
        return {"advisor": advisor.account_id}

    student = token_for(demo, "student", "99P0001")
    advisor = token_for(demo, "advisor", "ST-0217")
    assert demo.client.get("/_probe/advisor").status_code == 401
    assert demo.client.get("/_probe/advisor", headers=bearer(student)).status_code == 403
    ok = demo.client.get("/_probe/advisor", headers=bearer(advisor))
    assert ok.status_code == 200 and ok.json() == {"advisor": "ST-0217"}


def test_sessions_are_scoped_per_student_by_token(demo: Harness) -> None:
    one = token_for(demo, "student", "99P0001")
    two = token_for(demo, "student", "99P0002")
    demo.queue(_tool_turn("CSE221"))
    chat = demo.client.post("/api/v1/chat", json={"message": "Can I take CSE221?"}, headers=bearer(one))
    assert chat.status_code == 200, chat.text
    session_id = chat.json()["session_id"]

    mine = demo.client.get(SESSIONS, headers=bearer(one)).json()["sessions"]
    assert [s["session_id"] for s in mine] == [session_id]
    assert demo.client.get(SESSIONS, headers=bearer(two)).json()["sessions"] == []
    assert demo.client.get(f"{SESSIONS}/{session_id}", headers=bearer(two)).status_code == 404
    assert demo.client.delete(f"{SESSIONS}/{session_id}", headers=bearer(two)).status_code == 404
    assert demo.client.get(f"{SESSIONS}/{session_id}", headers=bearer(one)).status_code == 200


def test_body_cannot_override_token_identity(demo: Harness) -> None:
    token = token_for(demo, "student", "99P0001")
    response = demo.client.post(
        "/api/v1/chat",
        json={"message": "hi", "student_id": "DEMO-STUDENT-002", "role": "advisor"},
        headers=bearer(token),
    )
    assert response.status_code == 422


def test_student_summary_uses_token_student(demo: Harness, monkeypatch: pytest.MonkeyPatch) -> None:
    seen: list[str] = []

    class _Summary:
        def summarize(self, student_id: str):
            seen.append(student_id)
            raise api_deps.AuthenticationError()  # short-circuit: only the id matters

    demo.app.dependency_overrides[api_deps.get_student_summary_service] = lambda: _Summary()
    demo.client.get("/api/v1/student/summary", headers=bearer(token_for(demo, "student", "99P0002")))
    assert seen == ["DEMO-STUDENT-002"]


# ----------------------------------------------------- AUTH_MODE=off unchanged
def test_off_mode_ignores_tokens_and_has_no_auth_endpoints(monkeypatch: pytest.MonkeyPatch) -> None:
    h = Harness(monkeypatch)  # default auth_mode=off
    assert h.settings.auth_mode == "off"
    h.queue([GenerationResponse(content="Hello! I can help with advising.")])
    assert h.post({"message": "Hello"}).status_code == 200
    junk = {"Authorization": "Bearer junk"}
    assert h.client.get(SESSIONS, headers=junk).status_code == 200
    for response in (
        h.client.post(SIGN_IN, json={"role": "student", "account_id": "99P0001", "password": "x"}),
        h.client.get(ME),
        h.client.post(SIGN_OUT),
    ):
        assert response.status_code == 404
        assert response.json()["error"]["code"] == "AUTH_DISABLED"


def test_off_mode_still_fails_closed_without_dev_identity(monkeypatch: pytest.MonkeyPatch) -> None:
    h = Harness(monkeypatch, dev_student_id=None)
    assert h.client.get(SESSIONS).status_code == 403


# ---------------------------------------------------------- settings / data
def test_demo_mode_requires_a_strong_secret() -> None:
    with pytest.raises(ValueError, match="AUTH_SECRET"):
        Settings(_env_file=None, auth_mode="demo")
    with pytest.raises(ValueError, match="AUTH_SECRET"):
        Settings(_env_file=None, auth_mode="demo", auth_secret="short")
    assert Settings(_env_file=None, auth_mode="demo", auth_secret=SECRET).auth_mode == "demo"
    assert Settings(_env_file=None).auth_mode == "off"


def test_cors_allows_authorization_header(demo: Harness) -> None:
    response = demo.client.options(
        SESSIONS,
        headers={
            "Origin": "http://localhost:5173",
            "Access-Control-Request-Method": "GET",
            "Access-Control-Request-Headers": "authorization",
        },
    )
    assert response.status_code == 200
    assert "authorization" in response.headers["access-control-allow-headers"].lower()


def test_demo_accounts_file_is_hashes_only_and_consistent() -> None:
    path = Settings(_env_file=None).demo_accounts_path
    raw = json.loads(Path(path).read_text(encoding="utf-8"))
    assert len(raw["students"]) == 4 and len(raw["advisors"]) == 2
    text = json.dumps(raw)
    assert "password\"" not in text
    all_accounts = raw["students"] + raw["advisors"]
    assert len({a["account_id"] for a in all_accounts}) == 6
    for account in all_accounts:
        assert account["password_hash"].startswith("scrypt$")
    student_ids = {s["student_id"] for s in raw["students"]}
    assert len(student_ids) == 4
    for advisor in raw["advisors"]:
        assert advisor["account_id"].startswith("ST-")
        assert set(advisor["assigned_student_ids"]) <= student_ids
    for (role, account_id), password in PASSWORDS.items():
        match = next(a for a in all_accounts if a["account_id"] == account_id)
        assert security.verify_password(password, match["password_hash"])
        assert not security.verify_password(password + "x", match["password_hash"])


def test_password_hash_is_salted() -> None:
    assert security.hash_password("a") != security.hash_password("a")
    assert not security.verify_password("a", "garbage")
