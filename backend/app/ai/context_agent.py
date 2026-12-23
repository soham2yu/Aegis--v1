from datetime import datetime
from typing import Any, Dict, Optional


def get_shift_context(now: Optional[datetime] = None) -> Dict[str, Any]:
    """
    Time-of-day Context Agent (addresses Slide 2 'Context Agent').
    Automatically elevates surveillance sensitivity during low-traffic evening
    and night-watch hours (e.g., 02:31 AM restricted-zone entry).
    """
    dt = now or datetime.now()
    hour = dt.hour

    if hour >= 22 or hour < 6:
        return {
            "mode": "NIGHT_WATCH",
            "label": "Night Watch",
            "time_str": dt.strftime("%H:%M"),
            "risk_bonus": 12,
            "is_high_alert_hours": True,
            "note": "After-hours sensitivity active (22:00–06:00). Trespassing, loitering, and stealth activity carry higher risk.",
        }
    if 18 <= hour < 22:
        return {
            "mode": "EVENING_WATCH",
            "label": "Evening Watch",
            "time_str": dt.strftime("%H:%M"),
            "risk_bonus": 5,
            "is_high_alert_hours": False,
            "note": "Low-light evening transition (18:00–22:00). Moderately elevated vigilance active.",
        }
    return {
        "mode": "DAY_SHIFT",
        "label": "Day Shift",
        "time_str": dt.strftime("%H:%M"),
        "risk_bonus": 0,
        "is_high_alert_hours": False,
        "note": "Standard daytime monitoring (06:00–18:00). Routine movement is scored conservatively to prevent alert fatigue.",
    }
