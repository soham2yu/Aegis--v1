from dataclasses import dataclass, field
from typing import Dict, List

from app.ai.activity_analyzer import ActivityEvent


ACTIVITY_BASE_SCORE: Dict[str, int] = {
    "WEAPON_DETECTED": 68,
    "FIRE_OR_SMOKE_DETECTED": 66,
    "THEFT_SNATCH_AND_RUN": 62,
    "SURRENDER_OR_HOLDUP": 60,
    "RAPID_COLLAPSE": 58,
    "MASKED_SUSPECT_DETECTED": 56,
    "BREAK_IN_PRYING": 55,
    "ALTERCATION_SUSPECTED": 54,
    "OBJECT_DISPLACEMENT_THEFT": 52,
    "CAMERA_TAMPERING": 52,
    "PERSON_DOWN": 52,
    "PICKPOCKET_PROXIMITY": 50,
    "UNATTENDED_OBJECT": 48,
    "PERIMETER_BREACH": 46,
    "TAILGATING_SUSPECTED": 44,
    "CONCEALMENT_SUSPECTED": 44,
    "CROSS_CAMERA_EVASION": 42,
    "FLEEING_SCENE": 40,
    "PROLONGED_CASING": 38,
    "UNAUTHORIZED_ENTRY": 35,
    "SUSPICIOUS_RECONNAISSANCE": 34,
    "CROWD_GATHERING": 33,
    "CROUCHING_STEALTH": 32,
    "ARM_EXTENDED": 28,
    "PHONE_RECORDING_SUSPECTED": 28,
    "HANDS_RAISED": 26,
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
    compound_flags: List[str] = field(default_factory=list)


def assess_risk(
    event: ActivityEvent,
    *,
    night_mode: bool = False,
    has_weapon: bool = False,
    has_bag: bool = False,
    has_phone: bool = False,
    recon_scans: int = 0,
    crowd_size: int = 1,
    shift_bonus: int = 0,
    shift_mode: str = "",
    feedback_offset: int = 0,
) -> RiskAssessment:
    base = ACTIVITY_BASE_SCORE.get(event.activity_type, 25)
    zone_bonus = ZONE_SENSITIVITY_BONUS.get(event.zone_sensitivity, 8)
    conf_bonus = min(10, int(round(event.confidence * 10)))
    dwell_bonus = min(12, int(event.dwell_seconds // 3) * 2)
    multi_cam_bonus = 10 if event.cameras_count >= 2 else 0

    compound_bonus = 0
    compound_flags: List[str] = []

    if night_mode and event.activity_type in (
        "PERIMETER_BREACH", "UNAUTHORIZED_ENTRY", "CROUCHING_STEALTH",
        "UNATTENDED_OBJECT", "TAILGATING_SUSPECTED", "WEAPON_DETECTED",
        "CAMERA_TAMPERING", "ALTERCATION_SUSPECTED",
    ):
        compound_bonus += 8
        compound_flags.append("LOW_LIGHT_EXPLOITATION")

    if has_weapon and event.activity_type in (
        "ALTERCATION_SUSPECTED", "CROUCHING_STEALTH", "PERIMETER_BREACH",
        "UNAUTHORIZED_ENTRY", "UNUSUAL_MOVEMENT", "TAILGATING_SUSPECTED",
    ):
        compound_bonus += 16
        compound_flags.append("ARMED_ESCALATION")

    if has_bag and event.zone_sensitivity in ("CRITICAL", "RESTRICTED") and event.activity_type in (
        "LOITERING", "CROUCHING_STEALTH", "PERIMETER_BREACH", "TAILGATING_SUSPECTED",
    ):
        compound_bonus += 8
        compound_flags.append("RESTRICTED_BAG_CARRY")

    if (has_phone or "PHONE" in event.activity_type) and recon_scans >= 2:
        compound_bonus += 10
        compound_flags.append("SURVEILLANCE_FILMING_SCAN")

    if crowd_size >= 3 and event.activity_type in ("ALTERCATION_SUSPECTED", "PERIMETER_BREACH", "UNAUTHORIZED_ENTRY"):
        compound_bonus += 8
        compound_flags.append("MULTI_SUBJECT_ESCALATION")

    if event.speed_norm >= 0.20 and event.activity_type in ("PERIMETER_BREACH", "UNATTENDED_OBJECT", "WEAPON_DETECTED"):
        compound_bonus += 6
        compound_flags.append("HIGH_VELOCITY_ACTION")

    if shift_bonus > 0 and event.activity_type in (
        "PERIMETER_BREACH", "UNAUTHORIZED_ENTRY", "CROUCHING_STEALTH", "LOITERING",
        "TAILGATING_SUSPECTED", "BREAK_IN_PRYING", "THEFT_SNATCH_AND_RUN",
        "OBJECT_DISPLACEMENT_THEFT", "UNATTENDED_OBJECT", "PROLONGED_CASING",
    ):
        compound_flags.append(f"{shift_mode or 'NIGHT_WATCH'}_CONTEXT")
    else:
        shift_bonus = 0

    if feedback_offset < 0:
        compound_flags.append("FEEDBACK_SUPPRESSED")
    elif feedback_offset > 0:
        compound_flags.append("FEEDBACK_REINFORCED")

    total = max(5, min(100, base + zone_bonus + conf_bonus + dwell_bonus + multi_cam_bonus + compound_bonus + shift_bonus + feedback_offset))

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
            "compound_escalation": compound_bonus,
            "time_of_day_context": shift_bonus,
            "feedback_learned_offset": feedback_offset,
        },
        compound_flags=compound_flags,
    )
