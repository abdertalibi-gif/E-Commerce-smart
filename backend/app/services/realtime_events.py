"""Bus d'événements temps réel et journal persistant pour le monitoring scraping.

Garantit :
- des numéros de séquence croissants (`seq`) par `job_id` pour reprise SSE sûre (`Last-Event-ID` / `after_seq`) ;
- la diffusion immédiate aux abonnés SSE sans bloquer le thread collecteur ;
- l'enregistrement optionnel en base (`scraping_job_events` lorsque présent) et dans le cache runtime pour survivre aux rechargements.
"""

from __future__ import annotations

import json
import logging
import queue
import threading
from datetime import datetime
from typing import Any, Callable, Dict, List, Optional, Tuple

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.clock import as_utc, utc_now
from app.core.schema_extra import scraping_job_events, table_exists

logger = logging.getLogger("smart_ecommerce.realtime_events")

ALLOWED_SCRAPING_EVENTS = frozenset(
    {
        "job_created",
        "job_started",
        "page_visited",
        "product_examined",
        "price_detected",
        "price_changed",
        "observation_persisted",
        "warning",
        "error",
        "job_completed",
    }
)

_MAX_EVENTS_PER_JOB = 500


class JobEventBus:
    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._events: Dict[int, List[Dict[str, Any]]] = {}
        self._seq: Dict[int, int] = {}
        self._subscribers: Dict[int, List[queue.Queue[Optional[Dict[str, Any]]]]] = {}
        self._terminal: set[int] = set()
        self._latest_state: Dict[int, Dict[str, Any]] = {}

    def reset(self) -> None:
        with self._lock:
            self._events.clear()
            self._seq.clear()
            self._subscribers.clear()
            self._terminal.clear()
            self._latest_state.clear()

    def publish(
        self,
        *,
        job_id: int,
        event_type: str,
        source: str,
        activity: str,
        status: str = "running",
        monitor_status: str = "RUNNING",
        counters: Optional[Dict[str, int]] = None,
        progress: Optional[Dict[str, Any]] = None,
        data: Optional[Dict[str, Any]] = None,
        timestamp: Optional[datetime] = None,
        db: Optional[Session] = None,
    ) -> Dict[str, Any]:
        if event_type not in ALLOWED_SCRAPING_EVENTS:
            raise ValueError(f"Type d'événement inconnu: {event_type}")

        jid = int(job_id)
        ts = as_utc(timestamp) or utc_now()
        clean_counters = {
            "products_examined": int((counters or {}).get("products_examined", 0)),
            "prices_detected": int((counters or {}).get("prices_detected", 0)),
            "price_changes": int((counters or {}).get("price_changes", 0)),
            "prices_unchanged": int((counters or {}).get("prices_unchanged", 0)),
            "rejected_count": int((counters or {}).get("rejected_count", 0)),
            "verification_writes": int((counters or {}).get("verification_writes", 0)),
            "pages_visited": int((counters or {}).get("pages_visited", 0)),
        }
        clean_progress = dict(
            progress
            if progress is not None
            else {"current": 0, "total": None, "measurable": False, "pct": None}
        )

        with self._lock:
            next_seq = self._seq.get(jid, 0) + 1
            self._seq[jid] = next_seq
            payload: Dict[str, Any] = {
                "seq": next_seq,
                "event": event_type,
                "job_id": jid,
                "source": source,
                "status": status,
                "monitor_status": monitor_status,
                "timestamp": ts.isoformat(),
                "activity": activity,
                "counters": clean_counters,
                "progress": clean_progress,
                "data": dict(data or {}),
            }

            bucket = self._events.setdefault(jid, [])
            bucket.append(payload)
            if len(bucket) > _MAX_EVENTS_PER_JOB:
                del bucket[:-_MAX_EVENTS_PER_JOB]

            self._latest_state[jid] = {
                "job_id": jid,
                "source": source,
                "status": status,
                "monitor_status": monitor_status,
                "activity": activity,
                "heartbeat_at": ts.isoformat(),
                "counters": clean_counters,
                "progress": clean_progress,
                "last_seq": next_seq,
            }

            is_terminal = event_type == "job_completed"
            if is_terminal:
                self._terminal.add(jid)

            subs = list(self._subscribers.get(jid, []))

        if db is not None:
            persist_event_row(db, payload, ts)

        for sub_q in subs:
            try:
                sub_q.put_nowait(payload)
                if is_terminal:
                    sub_q.put_nowait(None)
            except Exception:
                pass

        return payload

    def get_latest_state(self, job_id: int) -> Optional[Dict[str, Any]]:
        with self._lock:
            state = self._latest_state.get(int(job_id))
            return dict(state) if state else None

    def get_events(
        self,
        job_id: int,
        after_seq: int = 0,
        db: Optional[Session] = None,
    ) -> List[Dict[str, Any]]:
        jid = int(job_id)
        with self._lock:
            mem = [dict(ev) for ev in self._events.get(jid, []) if int(ev.get("seq", 0)) > after_seq]
        if mem:
            return mem
        if db is not None:
            return load_persisted_events(db, jid, after_seq=after_seq)
        return []

    def is_terminal(self, job_id: int) -> bool:
        with self._lock:
            return int(job_id) in self._terminal

    def subscribe(
        self,
        job_id: int,
        after_seq: int = 0,
        db: Optional[Session] = None,
    ) -> Tuple[List[Dict[str, Any]], queue.Queue[Optional[Dict[str, Any]]], bool, Callable[[], None]]:
        jid = int(job_id)
        q: queue.Queue[Optional[Dict[str, Any]]] = queue.Queue()
        with self._lock:
            replay = [dict(ev) for ev in self._events.get(jid, []) if int(ev.get("seq", 0)) > after_seq]
            terminal = jid in self._terminal
            if not terminal:
                self._subscribers.setdefault(jid, []).append(q)

        if not replay and db is not None:
            replay = load_persisted_events(db, jid, after_seq=after_seq)

        def unsubscribe() -> None:
            with self._lock:
                lst = self._subscribers.get(jid)
                if lst and q in lst:
                    lst.remove(q)
                    if not lst:
                        self._subscribers.pop(jid, None)

        return replay, q, terminal, unsubscribe


def persist_event_row(db: Session, payload: Dict[str, Any], created_at: datetime) -> bool:
    try:
        if not table_exists(db, "scraping_job_events"):
            return False
        db.execute(
            scraping_job_events.insert().values(
                job_id=int(payload["job_id"]),
                seq=int(payload["seq"]),
                event_type=str(payload["event"]),
                source=str(payload["source"]),
                activity=str(payload.get("activity") or "")[:255],
                payload_json=json.dumps(payload, ensure_ascii=False, separators=(",", ":")),
                created_at=created_at,
            )
        )
        return True
    except Exception as exc:
        logger.debug("Persistance événement SSE ignorée : %s", exc)
        return False


def load_persisted_events(
    db: Session,
    job_id: int,
    after_seq: int = 0,
    limit: int = 500,
) -> List[Dict[str, Any]]:
    try:
        if not table_exists(db, "scraping_job_events"):
            return []
        rows = db.execute(
            select(scraping_job_events.c.payload_json)
            .where(
                scraping_job_events.c.job_id == int(job_id),
                scraping_job_events.c.seq > int(after_seq),
            )
            .order_by(scraping_job_events.c.seq.asc())
            .limit(limit)
        ).scalars().all()
        out: List[Dict[str, Any]] = []
        for raw in rows:
            try:
                parsed = json.loads(raw)
                if isinstance(parsed, dict):
                    out.append(parsed)
            except Exception:
                continue
        return out
    except Exception as exc:
        logger.debug("Lecture événements persistés impossible : %s", exc)
        return []


def format_sse_message(event_payload: Dict[str, Any]) -> str:
    seq = event_payload.get("seq", "")
    ev_name = event_payload.get("event", "message")
    data = json.dumps(event_payload, ensure_ascii=False, separators=(",", ":"))
    return f"id: {seq}\nevent: {ev_name}\ndata: {data}\n\n"


event_bus = JobEventBus()
