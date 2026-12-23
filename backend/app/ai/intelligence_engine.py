import math
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple
import cv2
import numpy as np


@dataclass
class CameraIntegrity:
    brightness: float
    blur_score: float
    glare_pct: float
    status: str  # CLEAR, LOW_LIGHT, BLURRED, OBSTRUCTED_DARK, OVEREXPOSED_GLARE
    note: str


@dataclass
class PreIntelligenceAssessment:
    verdict: str  # REAL_RISK, DISTRACTION_SUSPECTED, FAKE_OR_BENIGN, NEEDS_VERIFICATION
    real_risk_score: int
    false_alarm_pct: int
    distraction_pct: int
    evidence_for_threat: List[str] = field(default_factory=list)
    evidence_against_threat: List[str] = field(default_factory=list)
    distraction_flags: List[str] = field(default_factory=list)
    recon_flags: List[str] = field(default_factory=list)
    camera_integrity: Optional[CameraIntegrity] = None


def analyze_camera_integrity(frame_bytes: Optional[bytes]) -> CameraIntegrity:
    """Checks real frame quality for lens obstruction, blur, darkness, or blinding glare."""
    if not frame_bytes:
        return CameraIntegrity(0.0, 0.0, 0.0, "NO_FRAME", "No image frame available for integrity check.")
    arr = np.frombuffer(frame_bytes, dtype=np.uint8)
    img = cv2.imdecode(arr, cv2.IMREAD_COLOR)
    if img is None:
        return CameraIntegrity(0.0, 0.0, 0.0, "DECODE_ERROR", "Unable to decode camera frame.")

    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    brightness = float(gray.mean())
    blur_score = float(cv2.Laplacian(gray, cv2.CV_64F).var())
    glare_pct = float((gray > 245).mean() * 100.0)
    dark_pct = float((gray < 18).mean() * 100.0)

    if dark_pct > 82.0 or brightness < 20.0:
        return CameraIntegrity(
            round(brightness, 1), round(blur_score, 1), round(glare_pct, 1),
            "OBSTRUCTED_DARK",
            "Frame is extremely dark or covered — possible lens obstruction, power cut, or total darkness.",
        )
    if glare_pct > 38.0:
        return CameraIntegrity(
            round(brightness, 1), round(blur_score, 1), round(glare_pct, 1),
            "OVEREXPOSED_GLARE",
            "Heavy bright glare detected — possible flashlight/laser blinding or strong direct sunlight.",
        )
    if blur_score < 28.0:
        return CameraIntegrity(
            round(brightness, 1), round(blur_score, 1), round(glare_pct, 1),
            "BLURRED",
            "Image sharpness is low (blurry/defocused) — detection confidence may be reduced; watch for false positives.",
        )
    if brightness < 65.0:
        return CameraIntegrity(
            round(brightness, 1), round(blur_score, 1), round(glare_pct, 1),
            "LOW_LIGHT",
            "Low-light environment (CLAHE enhancement active). Verify fine objects visually before escalating.",
        )
    return CameraIntegrity(
        round(brightness, 1), round(blur_score, 1), round(glare_pct, 1),
        "CLEAR",
        "Good lighting and sharp optical clarity; high reliability for AI object and posture analysis.",
    )


def evaluate_real_vs_fake_and_distraction(
    *,
    tracks: List[dict],
    activity_type: Optional[str] = None,
    zone_sensitivity: str = "OPEN_PERIMETER",
    confidence: float = 0.0,
    dwell_seconds: float = 0.0,
    cameras_count: int = 1,
    has_phone_object: bool = False,
    hand_near_ear: bool = False,
    frame_bytes: Optional[bytes] = None,
    recent_timeline: Optional[List[dict]] = None,
) -> PreIntelligenceAssessment:
    """
    Heuristic cognitive pre-screener that distinguishes:
    - REAL_RISK: corroborated, sustained, high-stakes or weapon/breach/fallen activity
    - DISTRACTION_SUSPECTED: split-attention multi-person decoy, rapid waving while another acts,
      repeated glance-scanning, or sudden camera blinding/obstruction
    - FAKE_OR_BENIGN: calm seated/standing, face-touching misread as phone, low-conf flicker
    - NEEDS_VERIFICATION: ambiguous or degraded-visibility scene
    """
    cam_int = analyze_camera_integrity(frame_bytes)
    ev_for: List[str] = []
    ev_against: List[str] = []
    distraction_flags: List[str] = []
    recon_flags: List[str] = []

    real_score = 10
    false_alarm = 25
    distraction = 5

    persons = [t for t in tracks if t.get("object_class") == "person"]
    non_persons = [t for t in tracks if t.get("object_class") != "person"]

    # 1. Camera integrity / tampering cues
    if cam_int.status in ("OBSTRUCTED_DARK", "OVEREXPOSED_GLARE"):
        real_score += 22
        distraction += 38
        distraction_flags.append(f"Camera integrity anomaly ({cam_int.status}): {cam_int.note}")
        ev_for.append("Sudden visual degradation or glare could indicate intentional camera blinding/tampering.")
    elif cam_int.status in ("BLURRED", "LOW_LIGHT"):
        false_alarm += 16
        ev_against.append(f"Reduced optical quality ({cam_int.status}) increases risk of misclassified objects or posture.")

    # 2. Activity-specific real vs fake analysis
    act = (activity_type or "").upper()
    if act == "WEAPON_DETECTED":
        if confidence >= 0.65:
            real_score += 65
            false_alarm -= 18
            ev_for.append(f"Sharp weapon object detected with strong confidence ({confidence:.0%}).")
        else:
            real_score += 32
            false_alarm += 20
            ev_for.append("Weapon-like object flagged near subject.")
            ev_against.append(f"Moderate/low detection confidence ({confidence:.0%}) — everyday items (pens/tools/cutlery) can mimic knives.")

    elif act == "PERIMETER_BREACH":
        real_score += 55
        false_alarm -= 15
        ev_for.append(f"Subject entered a CRITICAL restricted zone (dwell {dwell_seconds:.1f}s).")
    elif act == "UNAUTHORIZED_ENTRY":
        real_score += 42
        false_alarm -= 10
        ev_for.append(f"Subject entered a RESTRICTED zone (dwell {dwell_seconds:.1f}s).")
    elif act == "UNATTENDED_OBJECT":
        real_score += 46
        ev_for.append(f"Bag/package left stationary and unattended for {dwell_seconds:.1f}s.")
        if zone_sensitivity in ("CRITICAL", "RESTRICTED"):
            real_score += 18
            ev_for.append(f"Unattended item is located inside a {zone_sensitivity} zone.")
        else:
            false_alarm += 18
            ev_against.append("Item is in an open area where someone may have temporarily set down a personal bag.")
    elif act == "PERSON_DOWN":
        if dwell_seconds >= 2.5:
            real_score += 50
            false_alarm -= 15
            ev_for.append(f"Horizontal/collapsed posture persisted for {dwell_seconds:.1f}s — potential medical emergency or assault.")
        else:
            false_alarm += 22
            ev_against.append("Brief horizontal posture could be bending down, tying shoes, or camera-angle distortion.")
    elif act == "PHONE_RECORDING_SUSPECTED":
        if has_phone_object:
            real_score += 24 if zone_sensitivity in ("CRITICAL", "RESTRICTED") else 10
            ev_for.append("Actual mobile phone object detected by YOLO11m near subject.")
            if zone_sensitivity == "OPEN_PERIMETER":
                false_alarm += 25
                ev_against.append("Phone usage in an open/workstation area is commonly routine communication, not espionage.")
        elif hand_near_ear:
            real_score = max(5, real_score - 5)
            false_alarm += 48
            ev_against.append("NO actual phone object was detected — hand near face/ear is frequently scratching, resting chin, or adjusting glasses.")
    elif act == "CROUCHING_STEALTH":
        if zone_sensitivity in ("CRITICAL", "RESTRICTED") or any(t.get("has_bag") for t in persons):
            real_score += 36
            ev_for.append("Crouching/concealment posture coincides with restricted zone or carried bag.")
        else:
            false_alarm += 24
            ev_against.append("Crouching in an open area can be benign (picking up an object, sitting low, or webcam perspective shift).")
    elif act in ("HANDS_RAISED", "ARM_EXTENDED"):
        if len(persons) >= 2:
            distraction += 34
            distraction_flags.append(f"Exaggerated gesture ({act}) while {len(persons)} people are present — check for split-attention decoy.")
        else:
            false_alarm += 36
            ev_against.append("Single person raising hand/arm in open view is often stretching, waving, yawning, or testing camera.")
    elif act == "UNUSUAL_MOVEMENT":
        real_score += 24
        distraction += 20
        ev_for.append("Sudden high-velocity movement detected.")
    elif act == "LOITERING":
        real_score += 18 if zone_sensitivity in ("CRITICAL", "RESTRICTED") else 5
        if zone_sensitivity == "OPEN_PERIMETER":
            false_alarm += 30
            ev_against.append("Stationary presence in an open area without a restricted zone is normally harmless.")

    # 3. Multi-person distraction / coordinated decoy detection
    if len(persons) >= 2:
        active_gesturers = [
            p for p in persons
            if p.get("behavior_label") in ("HANDS_RAISED", "HAND_RAISED", "ARM_EXTENDED", "SPRINTING", "PACING_ERRATIC")
        ]
        secondary_subjects = [
            p for p in persons
            if p.get("behavior_label") in ("CROUCHING", "LEANING_LOW", "LOITERING")
            or p.get("has_bag")
            or p.get("has_phone_object")
            or p.get("zone_name")
        ]
        if active_gesturers and secondary_subjects:
            g_ids = ", ".join(p.get("global_track_id", "?") for p in active_gesturers)
            s_ids = ", ".join(p.get("global_track_id", "?") for p in secondary_subjects)
            if g_ids != s_ids:
                distraction += 45
                real_score += 22
                distraction_flags.append(
                    f"Split-attention pattern: {g_ids} making high-attention gestures/movement while {s_ids} stays low, carries item, or occupies sensitive area."
                )
                ev_for.append("Coordinated distraction tactic detected between multiple individuals in frame.")

    # 4. Reconnaissance / scanning pattern detection
    yaw_hist = set()
    for p in persons:
        yaw = p.get("head_yaw", "FORWARD")
        if yaw in ("LOOKING_LEFT", "LOOKING_RIGHT"):
            yaw_hist.add(yaw)
    if recent_timeline:
        for item in recent_timeline[:12]:
            sent = (item.get("sentence") or "").lower()
            if "left" in sent:
                yaw_hist.add("LOOKING_LEFT")
            if "right" in sent:
                yaw_hist.add("LOOKING_RIGHT")
    if len(yaw_hist) >= 2 and persons:
        recon_flags.append("Repeated left-right head scanning observed across recent frames (possible situational/camera reconnaissance).")
        distraction += 12
        real_score += 10

    # 5. Cross-camera transit escalation
    if cameras_count >= 2:
        real_score += 18
        false_alarm -= 12
        ev_for.append(f"Entity tracked continuously across {cameras_count} separate cameras (persistent transit).")

    # 6. Normal calm baseline check (no incident triggered)
    if not act:
        if not persons and not non_persons:
            return PreIntelligenceAssessment(
                verdict="FAKE_OR_BENIGN",
                real_risk_score=0,
                false_alarm_pct=95,
                distraction_pct=0,
                evidence_for_threat=[],
                evidence_against_threat=["No person, vehicle, weapon, or unattended object detected in view."],
                camera_integrity=cam_int,
            )
        all_calm = all(
            p.get("behavior_label") in ("STANDING", "WALKING")
            and not p.get("has_weapon")
            and not p.get("zone_name")
            for p in persons
        )
        if all_calm and not any(p.get("has_phone_object") for p in persons):
            false_alarm = max(false_alarm, 72)
            ev_against.append("All visible subjects appear calm (standing/seated/walking normally) outside restricted zones.")
            if any(p.get("hand_near_ear") and not p.get("has_phone_object") for p in persons):
                ev_against.append("Hand raised near face/ear without a confirmed phone object — likely scratching, resting, or adjusting glasses.")
        if any(p.get("has_weapon") for p in persons):
            real_score += 65
            false_alarm = 10
            ev_for.append("Weapon-class object detected near a visible person.")
        if any(p.get("zone_name") for p in persons):
            real_score += 38
            ev_for.append("Subject is currently inside a configured restricted/monitored zone.")

    # Clamp probabilities
    real_score = max(0, min(100, real_score))
    false_alarm = max(0, min(100, false_alarm))
    distraction = max(0, min(100, distraction))

    # Determine final verdict
    if distraction >= 45 and real_score < 78:
        verdict = "DISTRACTION_SUSPECTED"
    elif real_score >= 58 and real_score >= false_alarm:
        verdict = "REAL_RISK"
    elif false_alarm >= 55 and real_score < 45:
        verdict = "FAKE_OR_BENIGN"
    else:
        verdict = "NEEDS_VERIFICATION"

    return PreIntelligenceAssessment(
        verdict=verdict,
        real_risk_score=real_score,
        false_alarm_pct=false_alarm,
        distraction_pct=distraction,
        evidence_for_threat=ev_for,
        evidence_against_threat=ev_against,
        distraction_flags=distraction_flags,
        recon_flags=recon_flags,
        camera_integrity=cam_int,
    )
