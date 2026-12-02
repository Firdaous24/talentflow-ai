"""Transparent ordering by documentary coverage (design §3.3). Non-negotiable rules:

1. The sort key is lexicographic and nothing else. No weight, score, percentage or
   hidden tie-breaker.
   - Ranking of one offer's candidates (recruiter ranking and discovery, same offer,
     same totals): `CoverageKey` = (required documented DESC, preferred documented DESC,
     to-interpret ASC).
   - A candidate's recommendations across offers (decision of 2026-12-01): totals differ
     from one offer to another, so counting documented criteria would favour long offers.
     `GapKey` counts what each offer leaves uncovered instead:
     (required not covered ASC, preferred not covered ASC, to-interpret ASC).
2. Entries with the same key form one group; inside a group the order is arrival order
   (publication order for offers), labelled as not meaningful.
3. Nothing here acts on the order: no threshold, no "top N", no rejection.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Generic, TypeVar

T = TypeVar("T")


@dataclass(frozen=True)
class CoverageKey:
    required_documented: int
    preferred_documented: int
    needs_review: int

    def sort_value(self) -> tuple[int, int, int]:
        return (-self.required_documented, -self.preferred_documented, self.needs_review)


@dataclass(frozen=True)
class GapKey:
    """What an offer's criteria leave uncovered by a CV: never a proportion."""

    required_missing: int
    preferred_missing: int
    needs_review: int

    def sort_value(self) -> tuple[int, int, int]:
        return (self.required_missing, self.preferred_missing, self.needs_review)


@dataclass(frozen=True)
class Ranked(Generic[T]):
    key: CoverageKey | GapKey
    arrived_at: datetime
    tie_breaker: str  # A stable identifier, only to make equal arrival times deterministic.
    item: T


@dataclass(frozen=True)
class Group(Generic[T]):
    key: CoverageKey | GapKey
    entries: list[Ranked[T]]


def rank(entries: Sequence[Ranked[T]]) -> list[Group[T]]:
    """Sort by the entries' key (one key type per call), then group equal keys in arrival order."""
    ordered = sorted(entries, key=lambda entry: (entry.key.sort_value(), entry.arrived_at, entry.tie_breaker))
    groups: list[Group[T]] = []
    for entry in ordered:
        if groups and groups[-1].key == entry.key:
            groups[-1].entries.append(entry)
        else:
            groups.append(Group(key=entry.key, entries=[entry]))
    return groups
