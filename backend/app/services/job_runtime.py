"""Cycle de vie fiable des jobs de collecte (timeout global, watchdog, heartbeat).

Points de sécurité importants :

* le watchdog **ne libère jamais** le verrou d'une source et ne tue jamais un
  thread Python : il pose seulement un événement d'annulation coopérative ;
* un job est marqué ``INTERRUPTED`` uniquement lorsque le thread qui l'exécutait
  est mort, ou lorsque le processus propriétaire n'existe plus ;
* la récupération distingue un thread vivant dans ce processus d'un processus
  mort, afin de ne jamais qualifier un job actif d'interrompu.
"""

from __future__ import annotations

import json
import logging
import os
import tempfile
import threading
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Callable, Dict, Optional

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.clock import as_utc, utc_now
from app.core.schema_extra import table_columns

logger = logging.getLogger("smart_ecommerce.job_runtime")

_REGISTRY_PATH = Path(tempfile.gettempdir()) / (
    "smart_ecommerce_job_runtime_test.json"
    if os.getenv("APP_ENV", "").strip().lower() == "test"
    else "smart_ecommerce_job_runtime.json"
)
_REGISTRY_LOCK = threading.RLock()
_MEMORY: Dict[int, Dict[str, Any]] = {}
_WATCHDOG_THREAD: Optional[threading.Thread] = None
_WATCHDOG_STOP = threading.Event()


# --------------------------------------------------------------------------- #
# Registre inter-processus (diagnostic uniquement, jamais source de vérité)
# --------------------------------------------------------------------------- #
def _read_registry() -> Dict[str, Dict[str, Any]]:
    try:
        if not _REGISTRY_PATH.exists():
            return {}
        raw = json.loads(_REGISTRY_PATH.read_text(encoding="utf-8"))
        return raw if isinstance(raw, dict) else {}
    except Exception:
        return {}


def _write_registry(data: Dict[str, Dict[str, Any]]) -> None:
    tmp = _REGISTRY_PATH.with_suffix(".tmp")
    try:
        tmp.write_text(json.dumps(data, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
        tmp.replace(_REGISTRY_PATH)
    except Exception as exc:  # pragma: no cover - dépend du FS
        logger.warning("Impossible de persister le registre des jobs : %s", exc)


def register_job(job_id: int, source: str, deadline_at: datetime) -> None:
    now = utc_now()
    entry: Dict[str, Any] = {
        "job_id": int(job_id),
        "source": source,
        "owner_pid": os.getpid(),
        "thread_ident": threading.get_ident(),
        "started_at": now.isoformat(),
        "heartbeat_at": now.isoformat(),
        "heartbeat_phase": "started",
        "deadline_at": as_utc(deadline_at).isoformat(),
        "cancel_requested_at": None,
        "cancel_reason": None,
    }
    with _REGISTRY_LOCK:
        _MEMORY[int(job_id)] = entry
        data = _read_registry()
        data[str(job_id)] = entry
        _write_registry(data)


def heartbeat(job_id: int, phase: str) -> None:
    entry = _MEMORY.get(int(job_id))
    if entry is None:
        candidate = _read_registry().get(str(job_id))
        if candidate and candidate.get("owner_pid") == os.getpid():
            entry = candidate
    if entry is None:
        return
    with _REGISTRY_LOCK:
        entry["heartbeat_at"] = utc_now().isoformat()
        entry["heartbeat_phase"] = phase
        _MEMORY[int(job_id)] = entry
        data = _read_registry()
        data[str(job_id)] = entry
        _write_registry(data)


def request_cancel(job_id: int, reason: str) -> None:
    with _REGISTRY_LOCK:
        data = _read_registry()
        entry = data.get(str(job_id)) or dict(_MEMORY.get(int(job_id)) or {})
        if not entry:
            return
        if entry.get("cancel_requested_at"):
            return
        now = utc_now().isoformat()
        entry["cancel_requested_at"] = now
        entry["cancel_reason"] = reason
        entry["heartbeat_at"] = entry.get("heartbeat_at") or now
        data[str(job_id)] = entry
        _MEMORY[int(job_id)] = entry
        _write_registry(data)
    logger.warning("Annulation coopérative demandée pour le job #%s : %s", job_id, reason)


def cancel_requested(job_id: int) -> bool:
    with _REGISTRY_LOCK:
        entry = _MEMORY.get(int(job_id)) or _read_registry().get(str(job_id)) or {}
        return bool(entry.get("cancel_requested_at"))


def unregister_job(job_id: int) -> None:
    with _REGISTRY_LOCK:
        _MEMORY.pop(int(job_id), None)
        data = _read_registry()
        if data.pop(str(job_id), None) is not None:
            _write_registry(data)


def get_active_jobs() -> Dict[int, Dict[str, Any]]:
    with _REGISTRY_LOCK:
        data = _read_registry()
    out: Dict[int, Dict[str, Any]] = {}
    for key, value in data.items():
        try:
            out[int(key)] = dict(value)
        except (TypeError, ValueError):
            continue
    return out


def get_job_runtime(job_id: int) -> Optional[Dict[str, Any]]:
    with _REGISTRY_LOCK:
        value = _MEMORY.get(int(job_id)) or _read_registry().get(str(job_id))
        return dict(value) if value else None


def _parse(value: Any) -> Optional[datetime]:
    if not value:
        return None
    try:
        dt = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        return as_utc(dt)
    except (TypeError, ValueError):
        return None


def is_pid_alive(pid: Any) -> bool:
    """Vérifie l'existence d'un PID sans jamais envoyer de signal au processus."""

    try:
        pid_int = int(pid)
    except (TypeError, ValueError):
        return False
    if pid_int <= 0:
        return False
    if os.name == "nt":
        try:
            import ctypes

            kernel32 = ctypes.windll.kernel32
            handle = kernel32.OpenProcess(0x1000, False, pid_int)  # QUERY_LIMITED_INFORMATION
            if not handle:
                return False
            try:
                code = ctypes.c_ulong()
                if kernel32.GetExitCodeProcess(handle, ctypes.byref(code)):
                    return code.value == 259  # STILL_ACTIVE
                return True
            finally:
                kernel32.CloseHandle(handle)
        except Exception:  # pragma: no cover - dépend de l'OS
            return False
    try:
        os.kill(pid_int, 0)
        return True
    except ProcessLookupError:
        return False
    except PermissionError:
        return True


def _thread_alive(thread_ident: Any) -> bool:
    try:
        ident = int(thread_ident)
    except (TypeError, ValueError):
        return False
    return any(t.ident == ident and t.is_alive() for t in threading.enumerate())


def job_is_live_here(job_id: int) -> bool:
    entry = get_job_runtime(job_id)
    if not entry or entry.get("owner_pid") != os.getpid():
        return False
    return _thread_alive(entry.get("thread_ident"))


def source_runtime_state(source: str) -> Optional[Dict[str, Any]]:
    """État réel d'une source, déduit du registre et du heartbeat."""

    entries = [e for e in get_active_jobs().values() if e.get("source") == source]
    if not entries:
        return None
    entry = max(entries, key=lambda e: e.get("started_at") or "")
    heartbeat_dt = _parse(entry.get("heartbeat_at"))
    cfg = _settings()
    stale_sec = float(getattr(cfg, "scraper_heartbeat_stale_sec", 120.0))
    age = (utc_now() - heartbeat_dt).total_seconds() if heartbeat_dt else None
    if entry.get("cancel_requested_at") or (age is not None and age > stale_sec):
        state = "STALLED"
    elif not is_pid_alive(entry.get("owner_pid")):
        state = "ORPHANED"
    else:
        state = "RUNNING"
    return {
        "state": state,
        "job_id": entry.get("job_id"),
        "owner_pid": entry.get("owner_pid"),
        "heartbeat_at": heartbeat_dt,
        "heartbeat_age_seconds": max(0, int(age)) if age is not None else None,
        "started_at": _parse(entry.get("started_at")),
        "deadline_at": _parse(entry.get("deadline_at")),
        "phase": entry.get("heartbeat_phase"),
        "cancel_reason": entry.get("cancel_reason"),
    }


def _settings():  # import différé pour éviter tout cycle
    from app.core.config import get_settings

    return get_settings()


# --------------------------------------------------------------------------- #
# Colonnes additives : présentes uniquement après migration approuvée
# --------------------------------------------------------------------------- #
def _available_columns(db: Session, table_name: str) -> set[str]:
    try:
        return table_columns(db, table_name)
    except Exception:
        return set()


def update_job_columns(db: Session, job_id: int, values: Dict[str, Any]) -> bool:
    """Met à jour uniquement les colonnes réellement présentes en base."""

    allowed = _available_columns(db, "scraping_jobs")
    clean = {k: v for k, v in values.items() if k in allowed and k != "id"}
    if not clean:
        return False
    assignments = ", ".join(f"{k} = :{k}" for k in sorted(clean))
    params: Dict[str, Any] = dict(clean)
    params["job_id"] = int(job_id)
    try:
        db.execute(text(f"UPDATE scraping_jobs SET {assignments} WHERE id = :job_id"), params)
        db.commit()
        return True
    except Exception as exc:  # pragma: no cover - dépend du schéma
        db.rollback()
        logger.warning("Écriture des champs runtime du job #%s impossible : %s", job_id, exc)
        return False


def mark_job_interrupted(db: Session, job_id: int, reason: str) -> None:
    update_job_columns(
        db,
        job_id,
        {
            "status": "interrupted",
            "finished_at": utc_now(),
            "errors": reason,
        },
    )


# --------------------------------------------------------------------------- #
# Récupération sûre des jobs orphelins
# --------------------------------------------------------------------------- #
def recover_stale_running_jobs(
    db: Session,
    max_age_minutes: int = 15,
    *,
    is_source_locked: Optional[Callable[[str], bool]] = None,
) -> int:
    """Marque INTERRUPTED uniquement les jobs dont l'exécuteur est mort.

    Un job possédant une entrée de registre dont le PID est vivant est laissé
    intact. Un job sans registre (ancienne ligne héritée) n'est récupéré que
    s'il est ancien, non terminé et que sa source n'a pas de verrou vivant dans
    ce processus.
    """

    cutoff = utc_now() - timedelta(minutes=max(1, max_age_minutes))
    registry = get_active_jobs()
    stale = (
        db.execute(text("SELECT id, source, started_at FROM scraping_jobs WHERE status = 'running'"))
        .mappings()
        .all()
    )
    recovered = 0
    for row in stale:
        job_id = int(row["id"])
        source = str(row["source"])
        entry = registry.get(job_id)
        if entry is not None:
            if job_is_live_here(job_id) or is_pid_alive(entry.get("owner_pid")):
                continue  # job vivant : jamais INTERRUPTED
            mark_job_interrupted(db, job_id, "Processus propriétaire terminé ; job non finalisé.")
            recovered += 1
            continue

        # Ligne héritée sans registre : récupération conservatrice.
        if is_source_locked and is_source_locked(source):
            continue
        started = _parse(row.get("started_at"))
        if started is None or started > cutoff:
            continue
        mark_job_interrupted(
            db, job_id, "Job orphelin sans exécuteur connu (redémarrage ou timeout)."
        )
        recovered += 1
    if recovered:
        logger.info("%s job(s) interrompu(s) récupérés en toute sécurité.", recovered)
    return recovered


# --------------------------------------------------------------------------- #
# Watchdog
# --------------------------------------------------------------------------- #
def check_timeouts(db_factory: Callable[[], Session]) -> int:
    """Demande l'annulation des jobs dépassés ; ne touche jamais à leurs verrous."""

    now = utc_now()
    cfg = _settings()
    stale_sec = float(getattr(cfg, "scraper_heartbeat_stale_sec", 120.0))
    cancelled = 0
    for job_id, entry in get_active_jobs().items():
        if entry.get("owner_pid") != os.getpid():
            continue
        if entry.get("cancel_requested_at"):
            continue
        if not _thread_alive(entry.get("thread_ident")):
            request_cancel(job_id, "Thread de collecte terminé sans finalisation.")
            with db_factory() as db:
                mark_job_interrupted(db, job_id, "Thread de collecte terminé sans finalisation.")
            cancelled += 1
            continue
        deadline = _parse(entry.get("deadline_at"))
        heartbeat_dt = _parse(entry.get("heartbeat_at"))
        reason: Optional[str] = None
        if deadline is not None and now > deadline:
            elapsed = float(getattr(cfg, "scraper_job_timeout_sec", 600.0))
            reason = f"Timeout global dépassé après {elapsed:.0f}s."
        elif heartbeat_dt is not None and (now - heartbeat_dt).total_seconds() > stale_sec:
            reason = f"Heartbeat absent depuis {(now - heartbeat_dt).total_seconds():.0f}s."
        if reason:
            request_cancel(job_id, reason)
            with db_factory() as db:
                update_job_columns(db, job_id, {"cancel_requested_at": now, "errors": reason})
            cancelled += 1
    return cancelled


def _watchdog_loop(db_factory: Callable[[], Session]) -> None:
    cfg = _settings()
    interval = max(1.0, float(getattr(cfg, "scraper_watchdog_interval_sec", 15.0)))
    while not _WATCHDOG_STOP.wait(interval):
        try:
            check_timeouts(db_factory)
        except Exception:  # pragma: no cover - boucle de fond
            logger.exception("Erreur du watchdog des jobs.")


def start_watchdog(db_factory: Callable[[], Session]) -> None:
    global _WATCHDOG_THREAD
    if _WATCHDOG_THREAD is not None and _WATCHDOG_THREAD.is_alive():
        return
    _WATCHDOG_STOP.clear()
    _WATCHDOG_THREAD = threading.Thread(
        target=_watchdog_loop,
        args=(db_factory,),
        name="scraping-job-watchdog",
        daemon=True,
    )
    _WATCHDOG_THREAD.start()
    logger.info("Watchdog des jobs démarré (PID=%s).", os.getpid())


def stop_watchdog() -> None:
    _WATCHDOG_STOP.set()
    if _WATCHDOG_THREAD is not None and _WATCHDOG_THREAD.is_alive():
        _WATCHDOG_THREAD.join(timeout=2.0)
    logger.info("Watchdog des jobs arrêté.")


def watchdog_is_running() -> bool:
    return bool(_WATCHDOG_THREAD and _WATCHDOG_THREAD.is_alive())
