import math
import time
from collections import deque
from dataclasses import dataclass, field
from typing import Deque, Dict, List, Optional, Tuple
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
class ThreatChainMatch:
    chain_type: str
    severity: str  # MEDIUM, HIGH, CRITICAL
    confidence: int  # 0-100
    events_involved: List[str]
    summary: str


@dataclass
class PreIntelligenceAssessment:
    verdict: str  # REAL_RISK, DISTRACTION_SUSPECTED, FAKE_OR_BENIGN, NEEDS_VERIFICATION
    real_risk_score: int
    false_alarm_pct: int
    distraction_pct: int
    scene_anomaly_score: int = 0
    evidence_for_threat: List[str] = field(default_factory=list)
    evidence_against_threat: List[str] = field(default_factory=list)
    distraction_flags: List[str] = field(default_factory=list)
    recon_flags: List[str] = field(default_factory=list)
    threat_chains: List[dict] = field(default_factory=list)
    camera_integrity: Optional[CameraIntegrity] = None


class ThreatChainCorrelator:
    """
    Temporal multi-stage attack-chain correlator.
    Connects sequential low-to-medium events on a camera into high-confidence
    tactical patterns (e.g., LOITERING -> RECON -> BREACH, TAMPER -> ENTRY, DROP -> FLEE).
    """

    def __init__(self, window_seconds: float = 90.0):
        self.window_seconds = window_seconds
        self._history: Dict[str, Deque[Tuple[float, str, str]]] = {}

    def record_and_correlate(
        self,
        camera_code: str,
        activity_type: str,
        track_id: str = "",
        now_ts: Optional[float] = None,
    ) -> List[ThreatChainMatch]:
        ts = now_ts if now_ts is not None else time.time()
        hist = self._history.setdefault(camera_code, deque(maxlen=60))
        if activity_type:
            hist.append((ts, activity_type.upper(), track_id))

        # Keep only events inside correlation window
        cutoff = ts - self.window_seconds
        while hist and hist[0][0] < cutoff:
            hist.popleft()

        recent_types = {ev for _, ev, _ in hist}
        matches: List[ThreatChainMatch] = []

        # 1. Coordinated Blind-Spot Attack: Camera tampering + entry/breach/crouch
        if "CAMERA_TAMPERING" in recent_types and recent_types.intersection(
            {"PERIMETER_BREACH", "UNAUTHORIZED_ENTRY", "CROUCHING_STEALTH", "TAILGATING_SUSPECTED", "WEAPON_DETECTED"}
        ):
            involved = sorted(recent_types.intersection(
                {"CAMERA_TAMPERING", "PERIMETER_BREACH", "UNAUTHORIZED_ENTRY", "CROUCHING_STEALTH", "TAILGATING_SUSPECTED", "WEAPON_DETECTED"}
            ))
            matches.append(ThreatChainMatch(
                chain_type="COORDINATED_BLINDSPOT_ATTACK",
                severity="CRITICAL",
                confidence=92,
                events_involved=involved,
                summary="Camera obstruction/glare/freeze occurred alongside perimeter or stealth activity — possible deliberate blind-spot intrusion.",
            ))

        # 2. Multi-Stage Intrusion Chain: Recon/Loiter/Crouch -> Entry/Breach
        recon_set = recent_types.intersection({"LOITERING", "SUSPICIOUS_RECONNAISSANCE", "PACING_ERRATIC", "CROUCHING_STEALTH"})
        breach_set = recent_types.intersection({"PERIMETER_BREACH", "UNAUTHORIZED_ENTRY", "TAILGATING_SUSPECTED"})
        if recon_set and breach_set:
            involved = sorted(recon_set | breach_set)
            matches.append(ThreatChainMatch(
                chain_type="MULTI_STAGE_INTRUSION_CHAIN",
                severity="CRITICAL",
                confidence=86,
                events_involved=involved,
                summary=f"Escalating intrusion sequence detected ({' -> '.join(involved)}) within {int(self.window_seconds)}s.",
            ))

        # 3. Drop-and-Flee Pattern: Unattended object + rapid movement/exit
        if "UNATTENDED_OBJECT" in recent_types and recent_types.intersection({"UNUSUAL_MOVEMENT", "CROSS_CAMERA_EVASION"}):
            involved = sorted(recent_types.intersection({"UNATTENDED_OBJECT", "UNUSUAL_MOVEMENT", "CROSS_CAMERA_EVASION"}))
            matches.append(ThreatChainMatch(
                chain_type="DROP_AND_FLEE_PATTERN",
                severity="CRITICAL",
                confidence=88,
                events_involved=involved,
                summary="Unattended bag/package followed by rapid flight or cross-camera evasion — prioritize EOD cordon.",
            ))

        # 4. Active Surveillance Collection: Phone + Reconnaissance scanning
        if "PHONE_RECORDING_SUSPECTED" in recent_types and recent_types.intersection({"SUSPICIOUS_RECONNAISSANCE", "LOITERING"}):
            involved = sorted(recent_types.intersection({"PHONE_RECORDING_SUSPECTED", "SUSPICIOUS_RECONNAISSANCE", "LOITERING"}))
            matches.append(ThreatChainMatch(
                chain_type="ACTIVE_SURVEILLANCE_COLLECTION",
                severity="HIGH",
                confidence=78,
                events_involved=involved,
                summary="Confirmed phone usage combined with sustained loitering or left-right scanning — possible hostile surveillance/mapping.",
            ))

        # 5. Violent Takedown Pattern: Altercation + Collapse/Person Down
        if "ALTERCATION_SUSPECTED" in recent_types and recent_types.intersection({"RAPID_COLLAPSE", "PERSON_DOWN"}):
            involved = sorted(recent_types.intersection({"ALTERCATION_SUSPECTED", "RAPID_COLLAPSE", "PERSON_DOWN"}))
            matches.append(ThreatChainMatch(
                chain_type="VIOLENT_TAKEDOWN_PATTERN",
                severity="CRITICAL",
                confidence=90,
                events_involved=involved,
                summary="Close-quarters altercation escalated to a collapse/person down — dispatch QRF and medical team immediately.",
            ))

        # 6. Theft & Escape Chain: Theft/concealment/pickpocket/object-move + fleeing/evasion
        theft_acts = recent_types.intersection({
            "THEFT_SNATCH_AND_RUN", "OBJECT_DISPLACEMENT_THEFT",
            "PICKPOCKET_PROXIMITY", "CONCEALMENT_SUSPECTED",
        })
        escape_acts = recent_types.intersection({"FLEEING_SCENE", "UNUSUAL_MOVEMENT", "CROSS_CAMERA_EVASION"})
        if theft_acts and escape_acts:
            involved = sorted(theft_acts | escape_acts)
            matches.append(ThreatChainMatch(
                chain_type="THEFT_AND_ESCAPE_CHAIN",
                severity="CRITICAL",
                confidence=91,
                events_involved=involved,
                summary=f"Theft indicator followed by flight/evasion ({' -> '.join(involved)}) — intercept suspect and lock exit routes.",
            ))

        # 7. Forced Entry / Break-In Chain: Casing/recon/loitering + prying/breach
        casing_acts = recent_types.intersection({"PROLONGED_CASING", "SUSPICIOUS_RECONNAISSANCE", "LOITERING", "MASKED_SUSPECT_DETECTED"})
        entry_acts = recent_types.intersection({"BREAK_IN_PRYING", "PERIMETER_BREACH", "UNAUTHORIZED_ENTRY"})
        if casing_acts and entry_acts:
            involved = sorted(casing_acts | entry_acts)
            matches.append(ThreatChainMatch(
                chain_type="FORCED_ENTRY_CHAIN",
                severity="CRITICAL",
                confidence=89,
                events_involved=involved,
                summary=f"Target casing followed by forced entry/breach attempt ({' -> '.join(involved)}).",
            ))

        # 8. Armed Robbery Chain: Weapon + holdup/altercation/theft
        if recent_types.intersection({"WEAPON_DETECTED", "MASKED_SUSPECT_DETECTED"}) and recent_types.intersection(
            {"SURRENDER_OR_HOLDUP", "ALTERCATION_SUSPECTED", "THEFT_SNATCH_AND_RUN", "FLEEING_SCENE"}
        ):
            involved = sorted(recent_types.intersection(
                {"WEAPON_DETECTED", "MASKED_SUSPECT_DETECTED", "SURRENDER_OR_HOLDUP", "ALTERCATION_SUSPECTED", "THEFT_SNATCH_AND_RUN", "FLEEING_SCENE"}
            ))
            matches.append(ThreatChainMatch(
                chain_type="ARMED_ROBBERY_CHAIN",
                severity="CRITICAL",
                confidence=95,
                events_involved=involved,
                summary=f"High-severity armed crime sequence detected ({' -> '.join(involved)}) — immediate armed QRF response!",
            ))

        return matches

    def get_recent_events(self, camera_code: str) -> List[str]:
        return [ev for _, ev, _ in self._history.get(camera_code, ())]


class CameraBaselineModel:
    """
    Lightweight online EMA baseline learner per camera.
    Learns normal lighting, sharpness, person count, and motion speed so
    unusual deviations stand out as a normalized 0-100 anomaly score.
    """

    def __init__(self, alpha: float = 0.04):
        self.alpha = alpha
        self._state: Dict[str, dict] = {}

    def update_and_score(
        self,
        camera_code: str,
        *,
        brightness: float,
        blur_score: float,
        person_count: int,
        avg_speed: float,
    ) -> Tuple[int, List[str]]:
        st = self._state.get(camera_code)
        if st is None:
            self._state[camera_code] = {
                "samples": 1,
                "brightness": brightness,
                "blur": blur_score,
                "persons": float(person_count),
                "speed": avg_speed,
            }
            return 0, []

        n = st["samples"]
        score = 0
        notes: List[str] = []

        if n >= 8:
            b_delta = abs(brightness - st["brightness"])
            if b_delta > 45.0:
                score += 28
                notes.append(f"Sharp illumination shift ({b_delta:.0f} vs learned baseline {st['brightness']:.0f}).")
            if st["blur"] > 60.0 and blur_score < st["blur"] * 0.42:
                score += 24
                notes.append(f"Sudden sharpness drop ({blur_score:.0f} vs baseline {st['blur']:.0f}) — possible defocus/smudge.")
            p_delta = person_count - st["persons"]
            if p_delta >= 2.2:
                score += 26
                notes.append(f"Unusual occupancy surge ({person_count} vs typical {st['persons']:.1f}).")
            s_ratio = avg_speed / max(0.02, st["speed"])
            if avg_speed >= 0.14 and s_ratio >= 2.8:
                score += 24
                notes.append(f"Movement velocity {s_ratio:.1f}x faster than camera baseline.")

        # Adapt slowly so anomalies don't immediately overwrite the baseline
        eff_alpha = 0.25 if n < 10 else (self.alpha * 0.35 if score >= 25 else self.alpha)
        st["brightness"] = (1 - eff_alpha) * st["brightness"] + eff_alpha * brightness
        st["blur"] = (1 - eff_alpha) * st["blur"] + eff_alpha * blur_score
        st["persons"] = (1 - eff_alpha) * st["persons"] + eff_alpha * float(person_count)
        st["speed"] = (1 - eff_alpha) * st["speed"] + eff_alpha * avg_speed
        st["samples"] = n + 1

        return min(100, score), notes


global_threat_correlator = ThreatChainCorrelator(window_seconds=90.0)
global_camera_baseline = CameraBaselineModel()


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
    std_val = float(gray.std())
    blur_score = float(cv2.Laplacian(gray, cv2.CV_64F).var())
    glare_pct = float((gray > 248).mean() * 100.0)
    dark_pct = float((gray < 15).mean() * 100.0)

    if dark_pct > 92.0 or brightness < 12.0:
        return CameraIntegrity(
            round(brightness, 1), round(blur_score, 1), round(glare_pct, 1),
            "OBSTRUCTED_DARK",
            "Frame is nearly completely black/covered — possible lens obstruction, power cut, or total darkness.",
        )
    # Require BOTH extreme washout AND low detail so bright sunlit indoor walls/windows don't trigger false tampering
    if (glare_pct > 75.0 and (blur_score < 60.0 or std_val < 35.0)) or glare_pct > 86.0:
        return CameraIntegrity(
            round(brightness, 1), round(blur_score, 1), round(glare_pct, 1),
            "OVEREXPOSED_GLARE",
            "Severe blinding washout detected — possible flashlight/laser blinding or extreme direct glare.",
        )
    if blur_score < 22.0:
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
    camera_code: str = "",
    threat_chains: Optional[List[dict]] = None,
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
    elif act == "THEFT_SNATCH_AND_RUN":
        real_score += 65
        false_alarm -= 20
        ev_for.append("Object/bag displaced from its original owner by a different subject moving rapidly (grab-and-run theft signature).")
    elif act == "OBJECT_DISPLACEMENT_THEFT":
        real_score += 50
        false_alarm -= 12
        ev_for.append("Object/bag moved away from its original resting location by a different subject.")
    elif act == "PICKPOCKET_PROXIMITY":
        real_score += 48
        ev_for.append("Subject's hand reached directly into another person's torso/pocket region at close range.")
    elif act == "CONCEALMENT_SUSPECTED":
        real_score += 42
        ev_for.append("Hand held near waist/pocket while performing left-right glance scanning (concealment/draw indicator).")
    elif act == "BREAK_IN_PRYING":
        real_score += 56
        false_alarm -= 15
        ev_for.append("Crouched/low posture with repeated wrist motion inside a restricted/monitored zone edge (forced entry cue).")
    elif act == "SURRENDER_OR_HOLDUP":
        real_score += 60
        false_alarm -= 18
        ev_for.append("Both hands raised high above shoulders/head in the presence of another person (holdup/surrender cue).")
    elif act == "FLEEING_SCENE":
        real_score += 42
        distraction += 18
        ev_for.append("Sudden acceleration spike (>3x personal baseline speed) away from scene/subjects.")
    elif act == "PROLONGED_CASING":
        real_score += 40
        distraction += 14
        recon_flags.append("Extended dwell paired with repeated left-right head scanning (target casing behavior).")
        ev_for.append("Subject remained in area while repeatedly scanning surroundings.")
    elif act == "FIRE_OR_SMOKE_DETECTED":
        real_score += 68
        false_alarm -= 22
        ev_for.append("Fire/smoke hazard visually detected on camera feed.")
    elif act == "MASKED_SUSPECT_DETECTED":
        real_score += 54
        false_alarm -= 14
        ev_for.append("Face concealment/mask/balaclava detected on subject.")
    elif act == "RAPID_COLLAPSE":
        real_score += 62
        false_alarm -= 18
        ev_for.append("Sudden vertical height collapse into horizontal posture — high-urgency medical emergency or assault.")
    elif act == "ALTERCATION_SUSPECTED":
        real_score += 56
        false_alarm -= 15
        ev_for.append("Multiple subjects in close proximity exhibiting agitated wrist/arm motion or sudden posture shifts.")
    elif act == "TAILGATING_SUSPECTED":
        real_score += 48
        false_alarm -= 10
        ev_for.append(f"Multiple subjects entered {zone_sensitivity} zone '{'restricted area'}' back-to-back within tailgate window.")
    elif act == "CAMERA_TAMPERING":
        real_score += 46
        distraction += 48
        distraction_flags.append("Live camera feed tampering / obstruction / blinding / freeze detected — possible blind-spot creation.")
        ev_for.append("Degraded or frozen feed may mask unauthorized intrusion.")
    elif act == "SUSPICIOUS_RECONNAISSANCE":
        real_score += 36 if zone_sensitivity in ("CRITICAL", "RESTRICTED") else 24
        distraction += 18
        recon_flags.append("Subject performed repeated left-right scanning transitions consistent with surveillance/camera reconnaissance.")
        ev_for.append("Sustained head-scanning pattern detected by temporal pose tracking.")
    elif act == "CROWD_GATHERING":
        if zone_sensitivity in ("CRITICAL", "RESTRICTED"):
            real_score += 40
            ev_for.append("Unusual crowd clustering inside a sensitive zone.")
        else:
            real_score += 20
            distraction += 22
            distraction_flags.append("Crowd clustering in open view can create cover or split sentry attention.")
    elif act == "PERSON_DOWN":
        if dwell_seconds >= 2.5:
            real_score += 50
            false_alarm -= 15
            ev_for.append(f"Horizontal/collapsed posture persisted for {dwell_seconds:.1f}s — potential medical emergency or assault.")
        else:
            false_alarm += 22
            ev_against.append("Brief horizontal posture could be bending down, tying shoes, or camera-angle distortion.")
    elif act == "PHONE_RECORDING_SUSPECTED":
        has_filming_stance = any(t.get("front_recording_stance") for t in persons)
        if has_phone_object and has_filming_stance:
            real_score += 40 if zone_sensitivity in ("CRITICAL", "RESTRICTED") else 22
            false_alarm -= 10
            ev_for.append("Confirmed mobile phone held in front-of-body filming/recording stance.")
        elif has_phone_object:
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

    # 4. Reconnaissance / scanning pattern detection (real temporal counter + timeline fallback)
    max_scans = max((int(p.get("head_scan_transitions", 0)) for p in persons), default=0)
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
    if max_scans >= 3:
        recon_flags.append(f"Temporal head-pose tracker counted {max_scans} left-right scanning transitions in the last 15s (strong reconnaissance cue).")
        distraction += 18
        real_score += 16
    elif len(yaw_hist) >= 2 and persons:
        recon_flags.append("Repeated left-right head scanning observed across recent frames (possible situational/camera reconnaissance).")
        distraction += 12
        real_score += 10

    # 5. Cross-camera transit escalation
    if cameras_count >= 2:
        real_score += 18
        false_alarm -= 12
        ev_for.append(f"Entity tracked continuously across {cameras_count} separate cameras (persistent transit).")

    # 5b. Multi-stage threat chain correlation & adaptive camera baseline anomaly
    chains_out: List[dict] = list(threat_chains or [])
    if camera_code and not chains_out and act:
        corr = global_threat_correlator.record_and_correlate(camera_code, act)
        chains_out = [
            {
                "chain_type": m.chain_type,
                "severity": m.severity,
                "confidence": m.confidence,
                "events_involved": m.events_involved,
                "summary": m.summary,
            }
            for m in corr
        ]
    for ch in chains_out:
        boost = 28 if ch.get("severity") == "CRITICAL" else 18
        real_score += boost
        false_alarm -= 18
        ev_for.append(f"Attack chain [{ch.get('chain_type')}]: {ch.get('summary')}")
        if ch.get("chain_type") == "COORDINATED_BLINDSPOT_ATTACK":
            distraction += 25
            distraction_flags.append(ch.get("summary", ""))

    scene_anomaly_score = 0
    if camera_code and cam_int.status not in ("NO_FRAME", "DECODE_ERROR"):
        avg_spd = (
            sum(float(p.get("speed_norm", 0.0)) for p in persons) / max(1, len(persons))
            if persons
            else 0.0
        )
        scene_anomaly_score, b_notes = global_camera_baseline.update_and_score(
            camera_code,
            brightness=cam_int.brightness,
            blur_score=cam_int.blur_score,
            person_count=len(persons),
            avg_speed=avg_spd,
        )
        if scene_anomaly_score >= 25:
            real_score += min(20, int(scene_anomaly_score * 0.3))
            ev_for.extend(b_notes)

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
        scene_anomaly_score=scene_anomaly_score,
        evidence_for_threat=ev_for,
        evidence_against_threat=ev_against,
        distraction_flags=distraction_flags,
        recon_flags=recon_flags,
        threat_chains=chains_out,
        camera_integrity=cam_int,
    )
