"""Retry configuration helpers for the in-memory task dispatcher."""

UNSET = object()


def validate_default_retries(value):
    """Validate and return a non-negative integer default retry count."""
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise ValueError("default_retries must be a non-negative integer")
    return value


def normalize_retries(value, default_retries):
    """Resolve an entry's effective retry count.

    - UNSET: inherit the dispatcher's current default_retries.
    - None: explicitly disable retries (0), independent of default_retries.
    - int >= 0 (not bool): use that explicit retry count.
    """
    if value is UNSET:
        return validate_default_retries(default_retries)
    if value is None:
        return 0
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise ValueError("retries must be a non-negative integer or None")
    return value
