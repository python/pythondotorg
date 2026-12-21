"""Sentry hooks, wired up in pydotorg/settings/cabotage.py."""

from contextlib import suppress
from http import HTTPStatus
from typing import Any


def traces_sampler(sampling_context: dict[str, Any]) -> float:
    """Don't trace /robots.txt probes."""
    with suppress(Exception):
        parent_sampled = sampling_context.get("parent_sampled")
        if parent_sampled is not None:
            return float(parent_sampled)
        if (sampling_context.get("wsgi_environ") or {}).get("PATH_INFO") == "/robots.txt":
            return 0.0
    return 0.1


def before_send_transaction(event: dict[str, Any], hint: dict[str, Any]) -> dict[str, Any] | None:
    """Drop scanner 404s and CSRF-bot 403s on POST /."""
    with suppress(Exception):
        status = event["contexts"]["response"]["status_code"]
        if status == HTTPStatus.NOT_FOUND:
            return None
        if status == HTTPStatus.FORBIDDEN and event["transaction"] == "/" and event["request"]["method"] == "POST":
            return None
    return event
