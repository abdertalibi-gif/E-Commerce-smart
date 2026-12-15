from __future__ import annotations

from datetime import datetime, timezone
import pytest
from fastapi.testclient import TestClient

from app.core.datetime_utils import parse_robust_datetime
from app.main import app

client = TestClient(app)


def test_parse_robust_datetime_iso_utc():
    val = "2026-12-13T17:02:39Z"
    dt = parse_robust_datetime(val)
    assert dt.tzinfo == timezone.utc
    assert dt.year == 2026
    assert dt.hour == 17


def test_parse_robust_datetime_positive_offset():
    val = "2026-12-13T19:02:39+02:00"
    dt = parse_robust_datetime(val)
    assert dt.tzinfo == timezone.utc
    assert dt.hour == 17  # 19:02 +02:00 -> 17:02 UTC


def test_parse_robust_datetime_negative_offset():
    val = "2026-12-13T12:02:39-05:00"
    dt = parse_robust_datetime(val)
    assert dt.tzinfo == timezone.utc
    assert dt.hour == 17  # 12:02 -05:00 -> 17:02 UTC


def test_parse_robust_datetime_js_date_tostring():
    val = "Sun Dec 13 2026 17:02:39 GMT+0000 (Coordinated Universal Time)"
    dt = parse_robust_datetime(val)
    assert dt.tzinfo == timezone.utc
    assert dt.year == 2026
    assert dt.month == 12
    assert dt.day == 13
    assert dt.hour == 17
    assert dt.minute == 2


def test_parse_robust_datetime_invalid():
    with pytest.raises(ValueError):
        parse_robust_datetime("not-a-valid-date-string")


def test_parse_robust_datetime_none():
    with pytest.raises(ValueError):
        parse_robust_datetime(None)


def test_health_timestamp_format():
    response = client.get("/api/v1/health")
    assert response.status_code == 200
    data = response.json()
    assert "timestamp" in data
    dt = parse_robust_datetime(data["timestamp"])
    assert dt.tzinfo == timezone.utc
