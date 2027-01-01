"""Security, secret redaction, hashing, idempotency, and kill-switch helpers."""

from __future__ import annotations

import hashlib
import re
from pathlib import Path
from typing import Any

# Patterns that commonly represent secrets or credentials in logs/events.
_SECRET_PATTERNS = [
    re.compile(r"(?i)(bearer\s+)[A-Za-z0-9._\-]+"),
    re.compile(r"(?i)((?:api[_-]?key|token|secret|password|otp|refresh_token|access_token)\s*[:=]\s*['\"]?)([^'\"\s,&}]+)"),
    re.compile(r"AIza[0-9A-Za-z_\-]{20,}"),
    re.compile(r"ya29\.[0-9A-Za-z_\-]+"),
    re.compile(r"GOCSPX-[0-9A-Za-z_\-]+"),
]

_SENSITIVE_KEYS = {
    "token",
    "access_token",
    "refresh_token",
    "client_secret",
    "api_key",
    "apikey",
    "password",
    "otp",
    "authorization",
    "cookie",
    "cookies",
    "secret",
}


def redact_text(value: str) -> str:
    """Redact credential-like substrings from free text."""
    out = value
    out = _SECRET_PATTERNS[0].sub(r"\1[REDACTED]", out)
    out = _SECRET_PATTERNS[1].sub(r"\1[REDACTED]", out)
    for pat in _SECRET_PATTERNS[2:]:
        out = pat.sub("[REDACTED]", out)
    return out


def redact_data(obj: Any) -> Any:
    """Recursively redact sensitive dictionary keys and token patterns."""
    if isinstance(obj, dict):
        cleaned: dict[str, Any] = {}
        for k, v in obj.items():
            if str(k).lower() in _SENSITIVE_KEYS:
                cleaned[k] = "[REDACTED]"
            else:
                cleaned[k] = redact_data(v)
        return cleaned
    if isinstance(obj, list):
        return [redact_data(item) for item in obj]
    if isinstance(obj, tuple):
        return tuple(redact_data(item) for item in obj)
    if isinstance(obj, str):
        return redact_text(obj)
    return obj


def compute_sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def compute_sha256_text(text: str) -> str:
    return compute_sha256_bytes(text.encode("utf-8"))


def compute_sha256_file(path: str | Path, chunk_size: int = 1024 * 1024) -> str:
    h = hashlib.sha256()
    with Path(path).open("rb") as f:
        while True:
            chunk = f.read(chunk_size)
            if not chunk:
                break
            h.update(chunk)
    return h.hexdigest()


def make_publication_key(
    campaign_id: str,
    source_id: str,
    clip_hash: str,
    account_id: str,
    platform: str,
) -> str:
    """Build a deterministic idempotency key for social publishing."""
    parts = [
        str(campaign_id).strip().lower(),
        str(source_id).strip().lower(),
        str(clip_hash).strip().lower(),
        str(account_id).strip().lower(),
        str(platform).strip().lower(),
    ]
    raw = "|".join(parts)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def is_safe_path(base_dir: str | Path, target_path: str | Path) -> bool:
    """Prevent path traversal outside the authorized project directory."""
    try:
        base = Path(base_dir).resolve()
        target = Path(target_path).resolve()
        return base == target or base in target.parents
    except Exception:
        return False
