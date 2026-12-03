#!/usr/bin/env python3

import urllib.parse

_MAX_DECODE_LAYERS = 5
_DELIMITERS = ("/", "\\", "?", "#")


def validate_url(url: str) -> None:
    """Rejects URLs whose paths would not route to the intended endpoint."""
    if "\\" in url or "#" in url:
        raise ValueError(f"Invalid request path: {url!r}")
    path = urllib.parse.urlsplit(url).path
    for segment in path.split("/"):
        if not _is_valid_segment(segment):
            raise ValueError(f"Invalid request path: {url!r}")


def _is_valid_segment(segment: str) -> bool:
    layer = segment
    for _ in range(_MAX_DECODE_LAYERS):
        if layer in (".", "..") or any(d in layer for d in _DELIMITERS):
            return False
        decoded = urllib.parse.unquote(layer)
        if decoded == layer:
            return True
        layer = decoded
    return False
