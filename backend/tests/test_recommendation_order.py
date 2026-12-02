"""A candidate's recommendations are ordered by what each offer leaves uncovered
(design §7.2 as decided on 2026-12-01; the recruiter ranking keeps §3.3).

Property tests on generated offers (seeded, reproducible; no extra dependency): the order
is strictly lexicographic on (required not covered ASC, preferred not covered ASC,
to interpret ASC), ties are grouped in publication order, a longer offer never gains
by documenting more of its criteria, and nothing is a proportion.
"""

import itertools
import random
import uuid
from datetime import UTC, datetime, timedelta

from app.db.models import JobOffer, OfferCoverage
from app.storage.discovery import Recommendation, order

START = datetime(2026, 12, 1, tzinfo=UTC)


def coverage(required: int, required_total: int, preferred: int, preferred_total: int, review: int) -> OfferCoverage:
    return OfferCoverage(
        required_documented=required, required_total=required_total, preferred_documented=preferred,
        preferred_total=preferred_total, needs_review_count=review,
    )


def offer(index: int, row: OfferCoverage, minutes: int = 0) -> Recommendation:
    return Recommendation(JobOffer(id=uuid.UUID(int=index + 1), published_at=START + timedelta(minutes=minutes), created_at=START), f"Fictional Org {index}", row)


def offers(rng: random.Random, size: int) -> list[Recommendation]:
    items = []
    for index in range(size):
        required, preferred = rng.randint(0, 5), rng.randint(0, 3)
        row = coverage(required, required + rng.randint(0, 3), preferred, preferred + rng.randint(0, 3), rng.randint(0, 3))
        items.append(offer(index, row, rng.randint(0, 30)))
    return items


def gaps(item: Recommendation) -> tuple[int, int, int]:
    row = item.row
    return (row.required_total - row.required_documented, row.preferred_total - row.preferred_documented, row.needs_review_count)


def better_or_equal(a: tuple[int, int, int], b: tuple[int, int, int]) -> bool:
    """Reference written independently: fewer uncovered required, then preferred, then fewer to interpret."""
    if a[0] != b[0]:
        return a[0] < b[0]
    if a[1] != b[1]:
        return a[1] < b[1]
    return a[2] <= b[2]


def flat(groups) -> list[uuid.UUID]:
    return [entry.item.job.id for group in groups for entry in group.entries]


def test_recommendations_are_strictly_lexicographic_on_uncovered_criteria_with_ties_in_publication_order():
    for seed in range(400):
        rng = random.Random(seed)
        items = offers(rng, rng.randint(0, 30))
        groups = order(items)
        assert sorted(flat(groups)) == sorted(item.job.id for item in items)  # Nothing dropped, nothing added.
        keys = [(group.key.required_missing, group.key.preferred_missing, group.key.needs_review) for group in groups]
        for first, second in itertools.pairwise(keys):
            assert better_or_equal(first, second) and first != second  # Groups strictly ascend.
        for group in groups:
            assert all(gaps(entry.item) == (group.key.required_missing, group.key.preferred_missing, group.key.needs_review) for entry in group.entries)
            published = [(entry.item.job.published_at, str(entry.item.job.id)) for entry in group.entries]
            assert published == sorted(published)  # Inside a group: publication order, nothing else.


def test_a_longer_offer_never_gains_by_documenting_more_of_its_criteria():
    """Adding criteria that the CV documents (documented + k, total + k) changes nothing."""
    for seed in range(300):
        rng = random.Random(seed)
        items = offers(rng, rng.randint(1, 25))
        longer = []
        for item in items:
            row, extra_required, extra_preferred = item.row, rng.randint(0, 6), rng.randint(0, 6)
            grown = coverage(row.required_documented + extra_required, row.required_total + extra_required, row.preferred_documented + extra_preferred, row.preferred_total + extra_preferred, row.needs_review_count)
            longer.append(Recommendation(item.job, item.organization, grown))
        assert flat(order(items)) == flat(order(longer))


def test_uncovered_counts_decide_never_a_proportion():
    # 1/1 required (nothing uncovered) comes before 2/3 (one uncovered), whatever the length.
    whole = offer(1, coverage(1, 1, 0, 1, 0), minutes=60)
    longer = offer(2, coverage(2, 3, 1, 2, 1))
    assert flat(order([longer, whole])) == [whole.job.id, longer.job.id]
    # 0/1 and 9/10 both leave one required criterion uncovered: tied on it, whatever their shares (0 % and 90 %).
    none_of_one = offer(3, coverage(0, 1, 0, 0, 0))
    nine_of_ten = offer(4, coverage(9, 10, 0, 0, 0), minutes=5)
    [group] = order([nine_of_ten, none_of_one])
    assert [entry.item.job.id for entry in group.entries] == [none_of_one.job.id, nine_of_ten.job.id]  # Publication order.
    # One uncovered required criterion always comes after none, whatever the preferred ones.
    assert flat(order([offer(5, coverage(2, 3, 5, 5, 0)), offer(6, coverage(1, 1, 0, 4, 3))])) == [uuid.UUID(int=7), uuid.UUID(int=6)]


def test_input_order_never_changes_the_result():
    rng = random.Random(7)
    items = offers(rng, 30)
    expected = flat(order(items))
    for _ in range(50):
        shuffled = items[:]
        rng.shuffle(shuffled)
        assert flat(order(shuffled)) == expected
