"""Isolated test configuration.

Tests must never depend on (or write to) the production Neon database. These
environment variables are set before any application module is imported so the
global engine is created against a throw-away SQLite database.
"""

from __future__ import annotations

import os

os.environ["APP_ENV"] = "test"
os.environ["DATABASE_URL"] = "sqlite://"
os.environ["SCHEDULER_ENABLED"] = "false"
