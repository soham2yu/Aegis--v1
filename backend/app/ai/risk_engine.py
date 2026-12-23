from dataclasses import dataclass
from typing import Dict

from app.ai.activity_analyzer import ActivityEvent


ACTIVITY_BASE_SCORE: Dict[str, int] = {
    "WEAPON_DETECTED": 62,
    "PERSON_DOWN": 52,
    "UNATTENDED_OBJECT": 48,
    "PERIMETER_BREACH": 45,
    "CROSS_CAMERA_EVASION": 42,
    "UNAUTHORIZED_ENTRY": 34,
    "CROUCHING_STEALTH": 32,
    "ARM_EXTENDED": 30,
    "PHONE_RECORDING_SUSPECTED": 29,
    "HANDS_RAISED": 28,
    "UNUSUAL_MOVEMENT": 26,
    "LOITERING": 22,
}

ZONE_SENSITIVITY_BONUS: Dict[str, int] = {
    "CRITICAL": 35,
    "RESTRICTED": 22,
    "MONITORED": 10,
    "OPEN_PERIMETER": 4,
}


@dataclass
class RiskAssessment:
    risk_score: int
    risk_level: str  # LOW, MEDIUM, HIGH
    factors: Dict[str, int]


def assess_risk(event: ActivityEvent) -> RiskAssessment:
    base = ACTIVITY_BASE_SCORE.get(event.activity_type, 25)
    zone_bonus = ZONE_SENSITIVITY_BONUS.get(event.zone_sensitivity, 8)
    conf_bonus = min(10, int(round(event.confidence * 10)))
    dwell_bonus = min(12, int(event.dwell_seconds // 3) * 2)
    multi_cam_bonus = 10 if event.cameras_count >= 2 else 0

    total = max(5, min(100, base + zone_bonus + conf_bonus + dwell_bonus + multi_cam_bonus))

    if total >= 70:
        level = "HIGH"
    elif total >= 40:
        level = "MEDIUM"
    else:
        level = "LOW"

    return RiskAssessment(
        risk_score=total,
        risk_level=level,
        factors={
            "activity_base": base,
            "zone_sensitivity": zone_bonus,
            "detection_confidence": conf_bonus,
            "dwell_persistence": dwell_bonus,
            "cross_camera_transit": multi_cam_bonus,
        },
    )
