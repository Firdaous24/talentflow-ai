"""Recommendations reuse the ranking's own order (design §3.3 and §7.2, phase 10).

Property tests on generated offers (seeded, reproducible; no extra dependency): a
candidate's recommendations follow the strict lexicographic key on documented counts,
ties are grouped in publication order, and the totals never change the order, so no
offer is ever ranked by a proportion ("x % match").
"""

import itertools
import random
import uuid
from datetime import UTC, datetime, timedelta

from app.db.models import JobOffer, OfferCoverage
from app.storage.discovery import Recommendation, order

START = datetime(2026, 12, 1, tzinfo=UTC)


def coverage(required: int, preferred: int, review: int, extra_required: int = 0, extra_preferred: int = 0) -> OfferCoverage:
    return OfferCoverage(
        required_documented=required, required_total=required + extra_required, preferred_documented=preferred,
        preferred_total=preferred + extra_preferred, needs_review_count=review,
    )


def offers(rng: random.Random, size: int) -> list[Recommendation]:
    return [
        Recommendation(
            JobOffer(id=uuid.UUID(int=index + 1), published_at=START + timedelta(minutes=rng.randint(0, 30)), created_at=START),
            f"Fictional Org {index}",
            coverage(rng.randint(0, 5), rng.randint(0, 3), rng.randint(0, 3), rng.randint(0, 4), rng.randint(0, 3)),
        )
        for index in range(size)
    ]


def key(item: Recommendation) -> tuple[int, int, int]:
    return (item.row.required_documented, item.row.preferred_documented, item.row.needs_review_count)


def better_or_equal(a: tuple[int, int, int], b: tuple[int, int, int]) -> bool:
    """Reference written independently: more documented required, then preferred, then fewer to interpret."""
    if a[0] != b[0]:
        return a[0] > b[0]
    if a[1] != b[1]:
        return a[1] > b[1]
    return a[2] <= b[2]


def flat(groups) -> list[uuid.UUID]:
    return [entry.item.job.id for group in groups for entry in group.entries]


def test_recommendations_are_strictly_lexicographic_with_ties_in_publication_order():
    for seed in range(400):
        rng = random.Random(seed)
        items = offers(rng, rng.randint(0, 30))
        groups = order(items)
        assert sorted(flat(groups)) == sorted(item.job.id for item in items)  # Nothing dropped, nothing added.
        keys = [(group.key.required_documented, group.key.preferred_documented, group.key.needs_review) for group in groups]
        for first, second in itertools.pairwise(keys):
            assert better_or_equal(first, second) and first != second
        for group in groups:
            assert all(key(entry.item) == (group.key.required_documented, group.key.preferred_documented, group.key.needs_review) for entry in group.entries)
            published = [(entry.item.job.published_at, str(entry.item.job.id)) for entry in group.entries]
            assert published == sorted(published)


def test_totals_never_change_the_order_so_nothing_is_ranked_by_a_proportion():
    for seed in range(300):
        rng = random.Random(seed)
        items = offers(rng, rng.randint(1, 25))
        regrown = [
            Recommendation(item.job, item.organization, coverage(*key(item), rng.randint(0, 9), rng.randint(0, 9)))
            for item in items
        ]
        assert flat(order(items)) == flat(order(regrown))


def test_two_of_three_comes_before_one_of_one():
    """The documented count decides, never the share of the offer's criteria."""
    many = Recommendation(JobOffer(id=uuid.UUID(int=1), published_at=START + timedelta(hours=1), created_at=START), "Org", coverage(2, 0, 0, extra_required=1))
    whole = Recommendation(JobOffer(id=uuid.UUID(int=2), published_at=START, created_at=START), "Org", coverage(1, 0, 0))
    assert flat(order([whole, many])) == [many.job.id, whole.job.id]


def test_input_order_never_changes_the_result():
    rng = random.Random(7)
    items = offers(rng, 30)
    expected = flat(order(items))
    for _ in range(50):
        shuffled = items[:]
        rng.shuffle(shuffled)
        assert flat(order(shuffled)) == expected
