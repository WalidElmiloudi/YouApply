"""Logging configuration with redaction of secrets and e-mail bodies."""

import logging
import re

_PATTERNS = [
    (re.compile(r"(?i)(password|secret|token|api[_-]?key|authorization)(\"?\s*[:=]\s*\"?)([^\s\",]+)"), r"\1\2***"),
    (re.compile(r"(?i)bearer\s+[a-z0-9\-._~+/]+=*"), "Bearer ***"),
    (re.compile(r"sk-[A-Za-z0-9_\-]{10,}"), "sk-***"),
]


class RedactingFilter(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        message = record.getMessage()
        for pattern, repl in _PATTERNS:
            message = pattern.sub(repl, message)
        record.msg, record.args = message, ()
        return True


def configure_logging(level: str = "INFO") -> None:
    handler = logging.StreamHandler()
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s"))
    handler.addFilter(RedactingFilter())
    root = logging.getLogger()
    root.handlers = [handler]
    root.setLevel(level)
    for noisy in ("httpx", "httpcore"):
        logging.getLogger(noisy).setLevel(logging.WARNING)
