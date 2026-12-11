from sqlalchemy.exc import OperationalError


def is_retryable_error(exc: Exception, *, allow_database: bool = False) -> bool:
    """Return true only for errors explicitly marked safe for a bounded retry."""
    if getattr(exc, "retryable", False) is True:
        return True
    return allow_database and isinstance(exc, OperationalError)
