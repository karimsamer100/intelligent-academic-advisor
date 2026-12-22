"""The one calculation of "what counts toward the degree, per group".

The progress page, the overview and the degree-audit tool all use this module, so
they cannot disagree.  Rules:

* a catalog course that is in no elective pool is required;
* an elective pool asks for a number of courses, and courses beyond that number
  add nothing to the degree;
* ``remaining_credits`` is ``None`` when a pool's hours are not known (never guessed).
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass

from app.planning.domain.electives import ElectivePool

REQUIRED = "required"
TECHNICAL_ELECTIVES = "technical_electives"
UNIVERSITY_ELECTIVES = "university_electives"


@dataclass(frozen=True, slots=True)
class PoolSpec:
    """The part of an elective pool that progress needs."""

    group: str  # TECHNICAL_ELECTIVES or UNIVERSITY_ELECTIVES
    codes: frozenset[str]
    required_count: int | None
    required_credit_hours: float | None = None
    reviewed: bool = True


@dataclass(frozen=True, slots=True)
class DegreeGroup:
    id: str
    unit: str  # "credits" or "courses"
    required: float | None
    earned: float  # never more than ``required``
    in_progress: float
    remaining_credits: float | None
    reviewed: bool
    codes: tuple[str, ...]  # every code that belongs to the group
    surplus: int = 0  # passed electives beyond the required number


def degree_groups(
    *,
    catalog: Mapping[str, float],
    pools: Iterable[PoolSpec],
    passed: Iterable[str],
    current: Iterable[str] = (),
) -> tuple[DegreeGroup, ...]:
    pools = tuple(pools)
    done, now = set(passed), set(current)
    now -= done
    elective_codes = {code for pool in pools for code in pool.codes}
    core = tuple(sorted(code for code in catalog if code not in elective_codes))
    total = sum(catalog[c] for c in core)
    earned = sum(catalog[c] for c in core if c in done)
    groups = [
        DegreeGroup(
            REQUIRED, "credits", total, earned,
            sum(catalog[c] for c in core if c in now), total - earned, True, core,
        )
    ]
    for group_id in (UNIVERSITY_ELECTIVES, TECHNICAL_ELECTIVES):
        members = [p for p in pools if p.group == group_id]
        if members:
            groups.append(_elective_group(group_id, members, catalog, done, now))
    return tuple(groups)


def remaining_credits(groups: Iterable[DegreeGroup]) -> float | None:
    values = [g.remaining_credits for g in groups]
    return None if any(v is None for v in values) else sum(v for v in values if v is not None)


def _elective_group(
    group_id: str,
    pools: list[PoolSpec],
    catalog: Mapping[str, float],
    done: set[str],
    now: set[str],
) -> DegreeGroup:
    codes = tuple(sorted({code for p in pools for code in p.codes}))
    known_count = all(p.required_count is not None for p in pools)
    earned = in_progress = surplus = 0
    left_credits: float | None = 0.0
    for pool in pools:
        taken = len(pool.codes & done)
        taking = len(pool.codes & now)
        if pool.required_count is None:
            earned += taken
            in_progress += taking
            left_credits = None
            continue
        counted = min(taken, pool.required_count)
        left = pool.required_count - counted
        surplus += taken - counted
        earned += counted
        in_progress += min(taking, left)
        each = _credits_per_course(pool, catalog)
        if left == 0:
            continue
        left_credits = None if each is None or left_credits is None else left_credits + left * each
    return DegreeGroup(
        group_id, "courses",
        sum(p.required_count or 0 for p in pools) if known_count else None,
        earned, in_progress, left_credits, all(p.reviewed for p in pools), codes,
        surplus,
    )


def _credits_per_course(pool: PoolSpec, catalog: Mapping[str, float]) -> float | None:
    if pool.required_credit_hours is not None and pool.required_count:
        return pool.required_credit_hours / pool.required_count
    values = {catalog[c] for c in pool.codes if c in catalog}
    return next(iter(values)) if len(values) == 1 and pool.codes <= catalog.keys() else None


_POOL_GROUPS = {
    "PROGRAM_TECHNICAL_ELECTIVES": TECHNICAL_ELECTIVES,
    "UNIVERSITY_ELECTIVE": UNIVERSITY_ELECTIVES,
}


def pool_specs(pools: Iterable[ElectivePool]) -> tuple[PoolSpec, ...]:
    """Progress view of the data's elective pools (concentrations are not separate credit)."""

    return tuple(
        PoolSpec(
            group=_POOL_GROUPS[pool.pool_type.value],
            codes=frozenset(c.course_code for c in pool.allowed_courses)
            | frozenset(pool.allowed_external_codes),
            required_count=pool.required_course_count,
            required_credit_hours=pool.required_credit_hours,
            reviewed=pool.approval_status.value
            in {"APPROVED", "ACADEMICALLY_REVIEWED", "SOURCE_VERIFIED"},
        )
        for pool in pools
        if pool.pool_type.value in _POOL_GROUPS
    )


__all__ = [
    "REQUIRED",
    "TECHNICAL_ELECTIVES",
    "UNIVERSITY_ELECTIVES",
    "DegreeGroup",
    "PoolSpec",
    "degree_groups",
    "pool_specs",
    "remaining_credits",
]
