from __future__ import annotations

from datetime import datetime, timezone
import re
from email.utils import parsedate_to_datetime
from typing import Any, Optional


def parse_robust_datetime(v: Any) -> datetime:
    """
    Robustly parses and normalizes datetime inputs to timezone-aware UTC datetime.
    Supports:
    - datetime objects
    - ISO 8601 strings (with Z or offsets like +02:00, -05:00)
    - JavaScript Date.toString() format (e.g. "Sun Dec 13 2026 17:02:39 GMT+0000 (Coordinated Universal Time)")
    - Unix epoch timestamps (int/float)
    Raises ValueError on invalid formats (triggering HTTP 422 validation error).
    """
    if v is None:
        raise ValueError("Timestamp value cannot be None.")
    if isinstance(v, datetime):
        if v.tzinfo is None:
            return v.replace(tzinfo=timezone.utc)
        return v.astimezone(timezone.utc)
    if isinstance(v, (int, float)):
        return datetime.fromtimestamp(float(v), tz=timezone.utc)
    if isinstance(v, str):
        cleaned = v.strip()
        if not cleaned:
            raise ValueError("Timestamp string cannot be empty.")

        # 1. Try ISO 8601 parsing
        try:
            dt = datetime.fromisoformat(cleaned.replace("Z", "+00:00"))
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=timezone.utc)
            return dt.astimezone(timezone.utc)
        except (ValueError, TypeError):
            pass

        # 2. Try email/RFC 2822 parsing (handles many standard date strings)
        try:
            dt = parsedate_to_datetime(cleaned)
            if dt is not None:
                if dt.tzinfo is None:
                    dt = dt.replace(tzinfo=timezone.utc)
                return dt.astimezone(timezone.utc)
        except Exception:
            pass

        # 3. Try parsing JavaScript Date.toString() format via regex match:
        # e.g., "Sun Dec 13 2026 17:02:39 GMT+0000 (Coordinated Universal Time)"
        m = re.search(
            r'([A-Za-z]{3}\s+[A-Za-z]{3}\s+\d{1,2}\s+\d{4}\s+\d{2}:\d{2}:\d{2}\s+GMT[+-]\d{4})',
            cleaned,
        )
        if m:
            try:
                dt = parsedate_to_datetime(m.group(1))
                if dt is not None:
                    if dt.tzinfo is None:
                        dt = dt.replace(tzinfo=timezone.utc)
                    return dt.astimezone(timezone.utc)
            except Exception:
                pass

        # 4. Try manual parsing of JS Date string if regex didn't catch
        # Format: Day Month DD YYYY HH:MM:SS GMT±XXXX
        try:
            parts = cleaned.split(" GMT")
            if len(parts) == 2:
                base_part = parts[0] # e.g. "Sun Dec 13 2026 17:02:39"
                # Remove day of week if present
                tokens = base_part.split()
                if len(tokens) >= 5:
                    # tokens: [Sun, Dec, 13, 2026, 17:02:39]
                    date_str = " ".join(tokens[1:]) # "Dec 13 2026 17:02:39"
                    dt = datetime.strptime(date_str, "%b %d %Y %H:%M:%S")
                    offset_str = parts[1].split()[0] # "+0000" or "-0500"
                    sign = 1 if offset_str[0] == "+" else -1
                    hours = int(offset_str[1:3])
                    minutes = int(offset_str[3:5])
                    from datetime import timedelta
                    offset = timezone(sign * timedelta(hours=hours, minutes=minutes))
                    return dt.replace(tzinfo=offset).astimezone(timezone.utc)
        except Exception:
            pass

        raise ValueError(
            f"Invalid timestamp input: '{v}'. Must be a valid ISO 8601 UTC or offset datetime string."
        )

    raise ValueError(f"Unsupported timestamp type: {type(v)}")
