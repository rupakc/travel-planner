"""The shared result cache must retain more than the original 500 entries so
that identical repeat searches hit within the TTL instead of being evicted.

Sized conservatively for the 1 GB-RAM production VM: a safe doubling, not a
4x bump, because whole-run search entries can be hundreds of KB each.
"""

from app.core.cache import _cache
from app.core.config import settings


def test_shared_cache_capacity_is_raised():
    assert settings.cache_maxsize >= 1000
    assert _cache.maxsize >= 1000
