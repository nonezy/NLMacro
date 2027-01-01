"""Parse Discord 429 responses without logging headers, URLs or JSON."""
from http.client import HTTPException
import json
import threading
from urllib.error import HTTPError


def rate_limit(response):
    try:
        body = json.loads(response.read(4096))
    except (ValueError, TypeError, RecursionError, OSError, HTTPException):
        body = {}
    if not isinstance(body, dict):
        body = {}
    header = (response.headers or {}).get if isinstance(response, HTTPError) else response.getheader
    shared = (body.get("global") is True or str(header("X-RateLimit-Global")).lower() == "true"
              or header("X-RateLimit-Scope") == "global")
    for value in (body.get("retry_after"), header("Retry-After"), header("X-RateLimit-Reset-After")):
        if isinstance(value, bool):
            continue
        try:
            seconds = float(value)
        except (TypeError, ValueError, OverflowError):
            continue
        if 0 < seconds <= threading.TIMEOUT_MAX:
            return seconds, shared
    return 3, shared
