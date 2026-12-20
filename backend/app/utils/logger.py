from __future__ import annotations

import logging
from pathlib import Path
from typing import Optional, Union

_PROJECT_ROOT = Path(__file__).resolve().parents[3]
DEFAULT_LOG_FILE = _PROJECT_ROOT / "data" / "scraping_logs.log"

_SENSITIVE_FRAGMENTS = ("password=", "api_key=", "token=", "secret=", "neondb_owner:")


class _SensitiveDataFilter(logging.Filter):
    """Empêche toute fuite accidentelle d'identifiants ou tokens dans scraping_logs.log."""

    def filter(self, record: logging.LogRecord) -> bool:
        msg = record.getMessage()
        lower = msg.lower()
        if any(frag in lower for frag in _SENSITIVE_FRAGMENTS):
            record.msg = "[REDACTED SENSITIVE LOG ENTRY]"
            record.args = ()
        return True


def setup_scraping_logger(
    name: str = "smart_ecommerce.pipeline",
    log_file: Optional[Union[str, Path]] = None,
    level: int = logging.INFO,
) -> logging.Logger:
    """Configure un logger UTF-8 écrivant à la fois sur la console et dans data/scraping_logs.log."""
    target_log = Path(log_file) if log_file is not None else DEFAULT_LOG_FILE
    target_log.parent.mkdir(parents=True, exist_ok=True)

    logger = logging.getLogger(name)
    logger.setLevel(level)

    formatter = logging.Formatter(
        "%(asctime)s | %(levelname)s | %(name)s | %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )

    resolved_target = str(target_log.resolve())
    has_target_handler = any(
        isinstance(h, logging.FileHandler)
        and str(Path(h.baseFilename).resolve()) == resolved_target
        for h in logger.handlers
    )
    if not has_target_handler:
        fh = logging.FileHandler(target_log, encoding="utf-8")
        fh.setLevel(level)
        fh.setFormatter(formatter)
        fh.addFilter(_SensitiveDataFilter())
        logger.addHandler(fh)

    if not any(
        isinstance(h, logging.StreamHandler) and not isinstance(h, logging.FileHandler)
        for h in logger.handlers
    ):
        sh = logging.StreamHandler()
        sh.setLevel(level)
        sh.setFormatter(formatter)
        sh.addFilter(_SensitiveDataFilter())
        logger.addHandler(sh)

    return logger


def get_scraping_logger(log_file: Optional[Union[str, Path]] = None) -> logging.Logger:
    return setup_scraping_logger(log_file=log_file)
