"""Failed sign-in throttling: per account and per client address."""

from __future__ import annotations

import pytest

from app.core.rate_limit import SignInLimiter, SignInRateLimitedError
from tests.test_auth import SECRET, sign_in
from tests.test_chat_api import Harness


@pytest.fixture
def demo(monkeypatch: pytest.MonkeyPatch) -> Harness:
    return Harness(
        monkeypatch,
        auth_mode="demo",
        auth_secret=SECRET,
        dev_student_id=None,
        sign_in_max_failures=3,
        sign_in_max_failures_per_address=5,
        sign_in_window_seconds=60,
    )


def test_account_is_locked_after_failures_even_with_right_password(demo: Harness) -> None:
    for _ in range(3):
        assert sign_in(demo, "student", "99P0001", "wrong-password").status_code == 401
    blocked = sign_in(demo, "student", "99P0001")
    assert blocked.status_code == 429
    assert blocked.json()["error"]["code"] == "SIGN_IN_RATE_LIMITED"
    assert 1 <= int(blocked.headers["Retry-After"]) <= 60


def test_success_clears_account_failures(demo: Harness) -> None:
    for _ in range(2):
        assert sign_in(demo, "student", "99P0001", "wrong-password").status_code == 401
    assert sign_in(demo, "student", "99P0001").status_code == 200
    # The account counter restarted; the address still holds 2 failures.
    assert sign_in(demo, "student", "99P0001", "wrong-password").status_code == 401
    assert sign_in(demo, "student", "99P0001").status_code == 200


def test_one_accounts_failures_do_not_lock_others_on_the_same_address(demo: Harness) -> None:
    for _ in range(4):
        sign_in(demo, "student", "99P0001", "wrong-password")
    assert sign_in(demo, "student", "99P0001").status_code == 429
    assert sign_in(demo, "student", "99P0002").status_code == 200


def test_address_limit_covers_many_accounts(demo: Harness) -> None:
    for account in ("X1", "X2", "X3", "X4", "X5"):
        assert sign_in(demo, "student", account, "nope").status_code == 401
    assert sign_in(demo, "advisor", "ADV-001", "nope").status_code == 429


def test_window_expires() -> None:
    now = [0.0]
    limiter = SignInLimiter(max_failures=2, window_seconds=10, clock=lambda: now[0])
    limiter.record_failure(["a"])
    limiter.record_failure(["a"])
    with pytest.raises(SignInRateLimitedError) as err:
        limiter.check(["a"])
    assert err.value.headers == {"Retry-After": "10"}
    now[0] = 9.5
    with pytest.raises(SignInRateLimitedError):
        limiter.check(["a"])
    now[0] = 10.0
    limiter.check(["a"])  # oldest failure left the window
