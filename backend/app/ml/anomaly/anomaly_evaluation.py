from __future__ import annotations

from typing import Any, Dict, List


def summarize_anomalies(anomalies: List[Dict[str, Any]], total_checked: int) -> Dict[str, Any]:
    pct = round((len(anomalies) / max(1, total_checked)) * 100.0, 2) if total_checked > 0 else 0.0
    drops = sum(1 for a in anomalies if a["absolute_gap"] < 0)
    spikes = sum(1 for a in anomalies if a["absolute_gap"] > 0)
    return {
        "observations_analyzed": total_checked,
        "anomalies_detected": len(anomalies),
        "anomaly_rate_pct": pct,
        "unusual_drops": drops,
        "unusual_spikes": spikes,
    }
