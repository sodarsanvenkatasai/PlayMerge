"""PlayMerge. Pure, dependency-free rules. All amounts are integer paise."""

from dataclasses import dataclass
from datetime import timedelta

BOOKING_LEAD = timedelta(hours=1)
MIN_DURATION = timedelta(minutes=30)
MAX_DURATION = timedelta(hours=4)


def positive(n):
    if type(n) is not int or n < 1:
        raise ValueError("Expected a positive integer")
    return n


def fits(capacity, confirmed, size):
    for n in (capacity, confirmed, size):
        positive(n)
    if confirmed > capacity:
        raise ValueError("Corrupt match count")
    return confirmed + size <= capacity


def split(total, groups):
    """groups = [(id, size), ...], host first, then increasing booking ID."""
    positive(total)
    groups = list(groups)
    if not groups or len(dict(groups)) != len(groups):
        raise ValueError("Expected distinct groups")
    count = sum(positive(size) for _, size in groups)
    base, extra = divmod(total, count)
    rows = {}
    for key, size in groups:
        plus = min(extra, size)
        rows[key] = base * size + plus
        extra -= plus
    return rows


@dataclass(frozen=True)
class Offer:
    id: int
    size: int


def choose(free, candidates):
    """Pre-filter by match, availability and status. Oldest offer ID wins ties.
    Returns IDs of whole parties. The caller must recheck capacity at join.
    """
    if type(free) is not int or free < 0:
        raise ValueError("Invalid capacity")
    candidates = sorted(candidates, key=lambda c: c.id)
    if len({c.id for c in candidates}) != len(candidates):
        raise ValueError("Duplicate id")
    best = {0: ()}
    for c in candidates:
        positive(c.id)
        positive(c.size)
        for used in range(free - c.size, -1, -1):
            if used not in best:
                continue
            nxt = used + c.size
            option = best[used] + (c.id,)
            if nxt not in best or option < best[nxt]:
                best[nxt] = option
    return best[max(best)]


if __name__ == "__main__":
    print("Fill four spots:", choose(4, [Offer(1, 3), Offer(2, 2), Offer(3, 2)]))
    print("Nine players:", split(200000, [("host", 6), ("party", 3)]))
