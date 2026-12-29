"""Is there room left on the disk that holds the database? For ``/health``."""

import logging
import shutil
import time

from ..core.config import settings

logger = logging.getLogger(__name__)

MIN_FREE = 0.1  # of the disk
_LOG_EVERY_S = 3600
_logged_at: float | None = None


def ok() -> bool:
    """False when less than a tenth of the disk is free (logged hourly)."""
    global _logged_at
    try:
        disk = shutil.disk_usage(settings.data_dir)
    except OSError:
        return True
    if disk.total <= 0 or disk.free / disk.total >= MIN_FREE:
        return True
    now = time.monotonic()
    if _logged_at is None or now - _logged_at > _LOG_EVERY_S:
        _logged_at = now
        logger.warning(
            "disk nearly full: %d of %d MB free", disk.free >> 20, disk.total >> 20
        )
    return False
