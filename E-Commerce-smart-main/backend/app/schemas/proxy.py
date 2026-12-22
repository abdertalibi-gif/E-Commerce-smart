from __future__ import annotations

from datetime import datetime
from typing import List, Literal, Optional

from pydantic import BaseModel, Field


class ProxyStatusOut(BaseModel):
    proxy_configured: bool
    proxy_enabled: bool
    proxy_required: bool
    proxy_health: Literal["ONLINE", "OFFLINE", "UNKNOWN"]
    connection_status: str
    last_health_check: Optional[datetime] = None
    collection_route: Literal["DIRECT", "AUTHORIZED PROXY"]
    masked_proxy_url: Optional[str] = None
    proxy_errors: List[str] = Field(default_factory=list)


class ProxyHealthCheckOut(ProxyStatusOut):
    checked_url: Optional[str] = None
    latency_ms: Optional[int] = None
