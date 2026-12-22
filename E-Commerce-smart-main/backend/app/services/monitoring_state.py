from __future__ import annotations

import json
import os
import tempfile
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Optional

from app.core.config import get_settings

_STATE_LOCK = threading.Lock()
# Les tests utilisent un fichier dédié : un serveur réel tournant sur la même
# machine ne doit jamais écraser les métriques observées par la suite de tests.
_STATE_FILE_NAME = (
    "smart_ecommerce_monitoring_state_test.json"
    if os.getenv("APP_ENV", "").strip().lower() == "test"
    else "smart_ecommerce_monitoring_state.json"
)
_DEFAULT_STATE_FILE = Path(tempfile.gettempdir()) / _STATE_FILE_NAME

_MEMORY_STATE: Dict[str, Any] = {
    "sources": {},
    "jobs": {},
    "products": {},
}


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _parse_iso(ts: Optional[str | datetime]) -> Optional[datetime]:
    if ts is None:
        return None
    if isinstance(ts, datetime):
        return ts.replace(tzinfo=timezone.utc) if ts.tzinfo is None else ts.astimezone(timezone.utc)
    try:
        dt = datetime.fromisoformat(str(ts).replace("Z", "+00:00"))
        return dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt.astimezone(timezone.utc)
    except ValueError:
        return None


def compute_staleness(
    reference_ts: Optional[datetime | str],
    threshold_hours: Optional[int] = None,
) -> tuple[bool, Optional[int]]:
    """Retourne `(is_stale, age_seconds)` sans jamais inventer une date absente."""
    dt = _parse_iso(reference_ts)
    if dt is None:
        return False, None
    cfg = get_settings()
    limit_hours = max(1, threshold_hours if threshold_hours is not None else cfg.stale_observation_hours)
    age_sec = max(0, int((datetime.now(timezone.utc) - dt).total_seconds()))
    return age_sec > limit_hours * 3600, age_sec


def _should_persist_to_disk() -> bool:
    try:
        return get_settings().app_env.strip().lower() != "test"
    except Exception:
        return os.getenv("APP_ENV", "").strip().lower() != "test"


def _load_disk_state() -> Optional[Dict[str, Any]]:
    if not _should_persist_to_disk() or not _DEFAULT_STATE_FILE.exists():
        return None
    try:
        data = json.loads(_DEFAULT_STATE_FILE.read_text(encoding="utf-8"))
        if isinstance(data, dict):
            return {
                "sources": dict(data.get("sources") or {}),
                "jobs": dict(data.get("jobs") or {}),
                "products": dict(data.get("products") or {}),
            }
    except Exception:
        return None
    return None


def _save_disk_state(state: Dict[str, Any]) -> None:
    if not _should_persist_to_disk():
        return
    try:
        tmp = _DEFAULT_STATE_FILE.with_suffix(".tmp")
        tmp.write_text(json.dumps(state, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
        tmp.replace(_DEFAULT_STATE_FILE)
    except Exception:
        pass


def reset_monitoring_state(clear_disk: bool = False) -> None:
    """Réinitialise le cache mémoire (utilisé principalement par les tests isolés)."""
    with _STATE_LOCK:
        _MEMORY_STATE["sources"] = {}
        _MEMORY_STATE["jobs"] = {}
        _MEMORY_STATE["products"] = {}
        if clear_disk and _DEFAULT_STATE_FILE.exists():
            try:
                _DEFAULT_STATE_FILE.unlink()
            except Exception:
                pass


def _ensure_loaded_locked() -> None:
    if not _MEMORY_STATE["sources"] and not _MEMORY_STATE["jobs"] and not _MEMORY_STATE["products"]:
        loaded = _load_disk_state()
        if loaded:
            _MEMORY_STATE.update(loaded)


def record_product_verification(
    product_id: int,
    seller_id: int,
    checked_at: datetime,
    changed: bool,
    observed_at: Optional[datetime] = None,
) -> None:
    key = f"{product_id}:{seller_id}"
    checked_iso = _parse_iso(checked_at).isoformat() if checked_at else _now_iso()
    obs_iso = (_parse_iso(observed_at) or _parse_iso(checked_at)).isoformat()
    with _STATE_LOCK:
        _ensure_loaded_locked()
        prev = dict(_MEMORY_STATE["products"].get(key) or {})
        prev["last_checked_at"] = checked_iso
        if changed or not prev.get("last_changed_at"):
            prev["last_changed_at"] = obs_iso
            prev["price_observed_at"] = obs_iso
        _MEMORY_STATE["products"][key] = prev
        _save_disk_state(_MEMORY_STATE)


def get_product_verification(product_id: int, seller_id: Optional[int] = None) -> Dict[str, Optional[str]]:
    with _STATE_LOCK:
        _ensure_loaded_locked()
        products_map = _MEMORY_STATE["products"]
        if seller_id is not None:
            entry = products_map.get(f"{product_id}:{seller_id}") or {}
            return {
                "last_checked_at": entry.get("last_checked_at"),
                "last_changed_at": entry.get("last_changed_at"),
                "price_observed_at": entry.get("price_observed_at"),
            }
        prefix = f"{product_id}:"
        matches = [v for k, v in products_map.items() if k.startswith(prefix)]
        if not matches:
            return {"last_checked_at": None, "last_changed_at": None, "price_observed_at": None}
        latest_checked = max((m.get("last_checked_at") or "" for m in matches), default="") or None
        latest_changed = max((m.get("last_changed_at") or "" for m in matches), default="") or None
        latest_obs = max((m.get("price_observed_at") or "" for m in matches), default="") or None
        return {
            "last_checked_at": latest_checked,
            "last_changed_at": latest_changed,
            "price_observed_at": latest_obs,
        }


def record_source_and_job_metrics(
    source: str,
    job_id: int,
    metrics: Dict[str, Any],
) -> None:
    with _STATE_LOCK:
        _ensure_loaded_locked()
        clean = dict(metrics)
        clean["job_id"] = job_id
        clean["source"] = source
        clean.setdefault("updated_at", _now_iso())
        _MEMORY_STATE["jobs"][str(job_id)] = clean
        # Conserver uniquement les 200 derniers jobs dans le cache runtime
        if len(_MEMORY_STATE["jobs"]) > 200:
            oldest_keys = sorted(_MEMORY_STATE["jobs"].keys(), key=lambda x: int(x))[:-200]
            for old_k in oldest_keys:
                _MEMORY_STATE["jobs"].pop(old_k, None)
        _MEMORY_STATE["sources"][source] = clean
        _save_disk_state(_MEMORY_STATE)


def get_job_metrics(job_id: int) -> Dict[str, Any]:
    with _STATE_LOCK:
        _ensure_loaded_locked()
        return dict(_MEMORY_STATE["jobs"].get(str(job_id)) or {})


def get_source_metrics(source: str) -> Dict[str, Any]:
    with _STATE_LOCK:
        _ensure_loaded_locked()
        return dict(_MEMORY_STATE["sources"].get(source) or {})


def get_all_source_metrics() -> Dict[str, Dict[str, Any]]:
    with _STATE_LOCK:
        _ensure_loaded_locked()
        return {k: dict(v) for k, v in _MEMORY_STATE["sources"].items()}
