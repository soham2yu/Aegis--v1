import math
import time
from dataclasses import dataclass
from typing import Dict, List, Optional, Tuple
import cv2
import numpy as np

from app.ai.detector import UNATTENDED_CANDIDATE_CLASSES
from app.ai.tracker import TrackState
from app.config import settings


@dataclass
class ActivityEvent:
    camera_code: str
    global_track_id: str
    local_track_id: str
    object_class: str
    zone_name: str
    zone_sensitivity: str
    activity_type: str
    confidence: float
    dwell_seconds: float
    speed_norm: float
    cameras_count: int
    description: str
    bbox_xyxy: Tuple[float, float, float, float]


def point_in_polygon(pt: Tuple[float, float], polygon: List[List[float]]) -> bool:
    if len(polygon) < 3:
        return False
    poly_np = np.array(polygon, dtype=np.float32)
    return cv2.pointPolygonTest(poly_np, (float(pt[0]), float(pt[1])), False) >= 0


def _boxes_close_or_overlap(box_a: Tuple[float, float, float, float], box_b: Tuple[float, float, float, float], pad_px: float = 40.0) -> bool:
    ax1, ay1, ax2, ay2 = box_a
    bx1, by1, bx2, by2 = box_b
    return not (ax2 + pad_px < bx1 or bx2 + pad_px < ax1 or ay2 + pad_px < by1 or by2 + pad_px < ay1)


def describe_track_plain_english(trk: TrackState) -> str:
    """Produces a crisp plain-English description of what a person/object is doing right now."""
    if trk.object_class != "person":
        motion = "moving" if trk.speed_norm >= 0.03 else "stationary"
        loc = f"inside {trk.zone_name}" if trk.zone_name else "in camera view"
        return f"{trk.object_class.title()} ({trk.global_track_id}) is {motion} {loc} ({trk.dwell_seconds:.0f}s)."

    posture_phrase = {
        "UPRIGHT": "standing/seated upright",
        "CROUCHING": "crouching/ducking low",
        "PERSON_DOWN": "fallen/lying down",
        "HANDS_RAISED": "holding both hands raised",
        "HAND_RAISED": "raising a hand",
        "ARM_EXTENDED": "extending an arm outward",
        "LEANING_LOW": "leaning forward closely",
    }.get(trk.posture, "visible")

    motion_phrase = {
        "STATIONARY": "staying stationary",
        "APPROACHING": "moving closer toward the camera",
        "MOVING_AWAY": "moving away from the camera",
        "MOVING_LEFT": "moving left",
        "MOVING_RIGHT": "moving right",
        "MOVING_CLOSER": "stepping forward",
        "MOVING_BACK": "stepping back",
    }.get(trk.movement_dir, "moving")

    extras = []
    if trk.head_yaw == "LOOKING_LEFT":
        extras.append("looking to the left")
    elif trk.head_yaw == "LOOKING_RIGHT":
        extras.append("looking to the right")
    if trk.has_phone_object:
        extras.append("holding a confirmed mobile phone")
    elif trk.hand_near_ear:
        extras.append("hand near face/ear (unconfirmed phone — could be resting/scratching)")
    if trk.has_bag:
        extras.append("carrying a bag")
    if trk.has_weapon:
        extras.append("carrying a sharp object")
    if trk.zone_name:
        extras.append(f"inside {trk.zone_name}")

    extra_str = (", " + " and ".join(extras)) if extras else ""
    return (
        f"Person {trk.global_track_id} is {posture_phrase}, {motion_phrase}{extra_str} "
        f"(observed {trk.dwell_seconds:.0f}s, {trk.confidence:.0%} conf)."
    )


class SuspiciousActivityAnalyzer:
    def __init__(self):
        self._zone_entry_times: Dict[Tuple[str, str, str], float] = {}
        self._last_alert_ts: Dict[Tuple[str, str, str], float] = {}
        self._last_behavior_log_ts: Dict[Tuple[str, str], float] = {}

    def _can_emit(self, camera_code: str, global_id: str, activity_type: str, now_ts: float) -> bool:
        key = (camera_code, global_id, activity_type)
        last = self._last_alert_ts.get(key, 0.0)
        if (now_ts - last) >= settings.alert_cooldown_seconds:
            self._last_alert_ts[key] = now_ts
            return True
        return False

    def should_log_behavior(self, camera_code: str, global_id: str, now_ts: float) -> bool:
        key = (camera_code, global_id)
        last = self._last_behavior_log_ts.get(key, 0.0)
        if (now_ts - last) >= settings.behavior_log_interval_seconds:
            self._last_behavior_log_ts[key] = now_ts
            return True
        return False

    def analyze(
        self,
        camera_code: str,
        tracks: List[TrackState],
        zones: List[dict],
        now_ts: Optional[float] = None,
    ) -> List[ActivityEvent]:
        ts = now_ts if now_ts is not None else time.time()
        events: List[ActivityEvent] = []

        persons = [t for t in tracks if t.object_class == "person"]
        phones = [t for t in tracks if t.object_class == "cell phone"]
        bags = [t for t in tracks if t.object_class in UNATTENDED_CANDIDATE_CLASSES]
        weapons = [t for t in tracks if t.object_class == "knife"]

        for trk in tracks:
            matched_zone = None
            for z in zones:
                poly = z.get("polygon", [])
                if point_in_polygon(trk.foot_norm, poly) or point_in_polygon(trk.center_norm, poly):
                    matched_zone = z
                    break

            if matched_zone:
                zone_name = matched_zone["name"]
                sensitivity = matched_zone.get("sensitivity", "RESTRICTED")
                trk.zone_name = zone_name
                trk.zone_sensitivity = sensitivity
                zkey = (camera_code, trk.global_track_id, zone_name)
                if zkey not in self._zone_entry_times:
                    self._zone_entry_times[zkey] = ts
                zone_dwell = ts - self._zone_entry_times[zkey]
            else:
                zone_name = "Active Field of View"
                sensitivity = "OPEN_PERIMETER"
                trk.zone_name = None
                trk.zone_sensitivity = None
                zone_dwell = trk.dwell_seconds

            if trk.object_class == "person":
                trk.has_phone_object = any(_boxes_close_or_overlap(trk.bbox_xyxy, ph.bbox_xyxy) for ph in phones)
                trk.has_phone = trk.has_phone_object
                trk.has_bag = any(_boxes_close_or_overlap(trk.bbox_xyxy, bg.bbox_xyxy) for bg in bags)
                trk.has_weapon = any(_boxes_close_or_overlap(trk.bbox_xyxy, wp.bbox_xyxy) for wp in weapons)

                if trk.posture in ("PERSON_DOWN", "CROUCHING", "HANDS_RAISED", "HAND_RAISED", "ARM_EXTENDED", "LEANING_LOW"):
                    trk.behavior_label = trk.posture
                elif trk.speed_norm >= settings.sprint_speed_norm_threshold:
                    trk.behavior_label = "SPRINTING"
                elif trk.dwell_seconds >= settings.loiter_seconds_threshold and trk.tortuosity >= 2.2 and trk.speed_norm >= 0.025:
                    trk.behavior_label = "PACING_ERRATIC"
                elif matched_zone is not None and zone_dwell >= settings.loiter_seconds_threshold and trk.speed_norm < 0.04:
                    trk.behavior_label = "LOITERING"
                elif trk.speed_norm >= 0.035 or trk.movement_dir != "STATIONARY":
                    trk.behavior_label = "WALKING"
                else:
                    trk.behavior_label = "STANDING"

                if trk.posture == "PERSON_DOWN" and trk.dwell_seconds >= 1.5:
                    if self._can_emit(camera_code, trk.global_track_id, "PERSON_DOWN", ts):
                        events.append(
                            ActivityEvent(
                                camera_code=camera_code,
                                global_track_id=trk.global_track_id,
                                local_track_id=trk.local_track_id,
                                object_class=trk.object_class,
                                zone_name=zone_name,
                                zone_sensitivity="CRITICAL" if matched_zone else "MONITORED",
                                activity_type="PERSON_DOWN",
                                confidence=trk.confidence,
                                dwell_seconds=zone_dwell,
                                speed_norm=trk.speed_norm,
                                cameras_count=len(trk.cameras_visited),
                                description=f"Collapsed/fallen person detected ({trk.global_track_id}) on {camera_code} in '{zone_name}'.",
                                bbox_xyxy=trk.bbox_xyxy,
                            )
                        )

                elif trk.posture == "CROUCHING" and trk.dwell_seconds >= 1.6:
                    if self._can_emit(camera_code, trk.global_track_id, "CROUCHING_STEALTH", ts):
                        events.append(
                            ActivityEvent(
                                camera_code=camera_code,
                                global_track_id=trk.global_track_id,
                                local_track_id=trk.local_track_id,
                                object_class=trk.object_class,
                                zone_name=zone_name,
                                zone_sensitivity=sensitivity,
                                activity_type="CROUCHING_STEALTH",
                                confidence=trk.confidence,
                                dwell_seconds=zone_dwell,
                                speed_norm=trk.speed_norm,
                                cameras_count=len(trk.cameras_visited),
                                description=f"Crouching / ducking posture observed for {trk.global_track_id} on {camera_code}.",
                                bbox_xyxy=trk.bbox_xyxy,
                            )
                        )

                elif trk.posture in ("HANDS_RAISED", "ARM_EXTENDED") and trk.dwell_seconds >= 1.4:
                    if self._can_emit(camera_code, trk.global_track_id, trk.posture, ts):
                        events.append(
                            ActivityEvent(
                                camera_code=camera_code,
                                global_track_id=trk.global_track_id,
                                local_track_id=trk.local_track_id,
                                object_class=trk.object_class,
                                zone_name=zone_name,
                                zone_sensitivity=sensitivity,
                                activity_type=trk.posture,
                                confidence=trk.confidence,
                                dwell_seconds=zone_dwell,
                                speed_norm=trk.speed_norm,
                                cameras_count=len(trk.cameras_visited),
                                description=f"Upper-body gesture ({trk.posture.replace('_', ' ').lower()}) by {trk.global_track_id} on {camera_code}.",
                                bbox_xyxy=trk.bbox_xyxy,
                            )
                        )

                if trk.has_weapon and self._can_emit(camera_code, trk.global_track_id, "WEAPON_DETECTED", ts):
                    events.append(
                        ActivityEvent(
                            camera_code=camera_code,
                            global_track_id=trk.global_track_id,
                            local_track_id=trk.local_track_id,
                            object_class=trk.object_class,
                            zone_name=zone_name,
                            zone_sensitivity="CRITICAL",
                            activity_type="WEAPON_DETECTED",
                            confidence=trk.confidence,
                            dwell_seconds=zone_dwell,
                            speed_norm=trk.speed_norm,
                            cameras_count=len(trk.cameras_visited),
                            description=f"Sharp weapon object detected near {trk.global_track_id} on {camera_code}!",
                            bbox_xyxy=trk.bbox_xyxy,
                        )
                    )

                if trk.has_phone_object and trk.dwell_seconds >= 1.8 and self._can_emit(camera_code, trk.global_track_id, "PHONE_RECORDING_SUSPECTED", ts):
                    events.append(
                        ActivityEvent(
                            camera_code=camera_code,
                            global_track_id=trk.global_track_id,
                            local_track_id=trk.local_track_id,
                            object_class=trk.object_class,
                            zone_name=zone_name,
                            zone_sensitivity=sensitivity,
                            activity_type="PHONE_RECORDING_SUSPECTED",
                            confidence=trk.confidence,
                            dwell_seconds=zone_dwell,
                            speed_norm=trk.speed_norm,
                            cameras_count=len(trk.cameras_visited),
                            description=f"Confirmed mobile phone object held by {trk.global_track_id} on {camera_code} (check whether authorized use or recording).",
                            bbox_xyxy=trk.bbox_xyxy,
                        )
                    )

            if matched_zone and sensitivity in ("CRITICAL", "RESTRICTED") and trk.object_class in ("person", "car", "truck", "motorcycle"):
                act_type = "PERIMETER_BREACH" if sensitivity == "CRITICAL" else "UNAUTHORIZED_ENTRY"
                if self._can_emit(camera_code, trk.global_track_id, act_type, ts):
                    events.append(
                        ActivityEvent(
                            camera_code=camera_code,
                            global_track_id=trk.global_track_id,
                            local_track_id=trk.local_track_id,
                            object_class=trk.object_class,
                            zone_name=zone_name,
                            zone_sensitivity=sensitivity,
                            activity_type=act_type,
                            confidence=trk.confidence,
                            dwell_seconds=zone_dwell,
                            speed_norm=trk.speed_norm,
                            cameras_count=len(trk.cameras_visited),
                            description=f"{trk.object_class.upper()} ({trk.global_track_id}) entered {sensitivity} zone '{zone_name}' on {camera_code}.",
                            bbox_xyxy=trk.bbox_xyxy,
                        )
                    )

            if trk.object_class in UNATTENDED_CANDIDATE_CLASSES:
                pts = list(trk.trajectory)
                displacement = math.hypot(pts[-1][0] - pts[0][0], pts[-1][1] - pts[0][1]) if len(pts) >= 2 else 0.0
                nearest_person_dist = min(
                    (math.hypot(p.center_norm[0] - trk.center_norm[0], p.center_norm[1] - trk.center_norm[1]) for p in persons),
                    default=999.0,
                )
                if trk.dwell_seconds >= settings.unattended_seconds_threshold and displacement < 0.04 and nearest_person_dist > settings.unattended_owner_distance_norm:
                    if self._can_emit(camera_code, trk.global_track_id, "UNATTENDED_OBJECT", ts):
                        events.append(
                            ActivityEvent(
                                camera_code=camera_code,
                                global_track_id=trk.global_track_id,
                                local_track_id=trk.local_track_id,
                                object_class=trk.object_class,
                                zone_name=zone_name,
                                zone_sensitivity=sensitivity if matched_zone else "MONITORED",
                                activity_type="UNATTENDED_OBJECT",
                                confidence=trk.confidence,
                                dwell_seconds=trk.dwell_seconds,
                                speed_norm=trk.speed_norm,
                                cameras_count=len(trk.cameras_visited),
                                description=f"Unattended {trk.object_class} ({trk.global_track_id}) left stationary for {trk.dwell_seconds:.1f}s.",
                                bbox_xyxy=trk.bbox_xyxy,
                            )
                        )

            if trk.object_class == "person" and trk.speed_norm >= settings.sprint_speed_norm_threshold and trk.dwell_seconds >= 1.2:
                if self._can_emit(camera_code, trk.global_track_id, "UNUSUAL_MOVEMENT", ts):
                    events.append(
                        ActivityEvent(
                            camera_code=camera_code,
                            global_track_id=trk.global_track_id,
                            local_track_id=trk.local_track_id,
                            object_class=trk.object_class,
                            zone_name=zone_name,
                            zone_sensitivity=sensitivity,
                            activity_type="UNUSUAL_MOVEMENT",
                            confidence=trk.confidence,
                            dwell_seconds=zone_dwell,
                            speed_norm=trk.speed_norm,
                            cameras_count=len(trk.cameras_visited),
                            description=f"Rapid movement / sprint detected for {trk.global_track_id} on {camera_code}.",
                            bbox_xyxy=trk.bbox_xyxy,
                        )
                    )

            if trk.object_class == "person" and zone_dwell >= settings.loiter_seconds_threshold and matched_zone is not None:
                if self._can_emit(camera_code, trk.global_track_id, "LOITERING", ts):
                    events.append(
                        ActivityEvent(
                            camera_code=camera_code,
                            global_track_id=trk.global_track_id,
                            local_track_id=trk.local_track_id,
                            object_class=trk.object_class,
                            zone_name=zone_name,
                            zone_sensitivity=sensitivity,
                            activity_type="LOITERING",
                            confidence=trk.confidence,
                            dwell_seconds=zone_dwell,
                            speed_norm=trk.speed_norm,
                            cameras_count=len(trk.cameras_visited),
                            description=f"Loitering / pacing detected for {trk.global_track_id} in '{zone_name}' ({zone_dwell:.0f}s).",
                            bbox_xyxy=trk.bbox_xyxy,
                        )
                    )

            if len(trk.cameras_visited) >= 2 and matched_zone is not None:
                if self._can_emit(camera_code, trk.global_track_id, "CROSS_CAMERA_EVASION", ts):
                    route = " -> ".join(trk.cameras_visited)
                    events.append(
                        ActivityEvent(
                            camera_code=camera_code,
                            global_track_id=trk.global_track_id,
                            local_track_id=trk.local_track_id,
                            object_class=trk.object_class,
                            zone_name=zone_name,
                            zone_sensitivity=sensitivity,
                            activity_type="CROSS_CAMERA_EVASION",
                            confidence=trk.confidence,
                            dwell_seconds=zone_dwell,
                            speed_norm=trk.speed_norm,
                            cameras_count=len(trk.cameras_visited),
                            description=f"Cross-camera tracked entity {trk.global_track_id} ({route}) entered '{zone_name}'.",
                            bbox_xyxy=trk.bbox_xyxy,
                        )
                    )

        return events
