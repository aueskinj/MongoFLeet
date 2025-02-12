"""Best-effort scrubbing for diagnostic output.

This is a second line of defence. The first is not putting secrets into
manifests, messages or state at all.
"""

import re
from typing import Any

MASK = "***"
_SENSITIVE_KEY = re.compile(
    r"passw(or)?d|passphrase|secret|token|private.?key|access.?key|keyfile|credential", re.I
)
# Greedy up to the last "@" before the path, so unescaped "@" in a password is covered.
_URI_CREDENTIALS = re.compile(r"(mongodb(?:\+srv)?://)[^/\s]*@", re.I)
_PEM = re.compile(
    r"-----BEGIN [A-Z ]*PRIVATE KEY-----.*?(-----END [A-Z ]*PRIVATE KEY-----|\Z)", re.S
)


def redact_text(text: str) -> str:
    return _PEM.sub(MASK, _URI_CREDENTIALS.sub(rf"\1{MASK}@", text))


def _is_reference(value: Any) -> bool:
    return isinstance(value, dict) and set(value) == {"provider", "key"}


def redact(value: Any) -> Any:
    """Return a redacted copy. Secret references are kept: they hold no secret."""
    if isinstance(value, dict):
        return {
            k: MASK
            if _SENSITIVE_KEY.search(str(k)) and v is not None and not _is_reference(v)
            else redact(v)
            for k, v in value.items()
        }
    if isinstance(value, list | tuple):
        return [redact(v) for v in value]
    if isinstance(value, str):
        return redact_text(value)
    return value
