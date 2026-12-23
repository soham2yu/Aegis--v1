import math
import time
from dataclasses import dataclass
from typing import Dict, List, Optional, Tuple
import cv2
import numpy as np

from app.ai.detector import UNATTENDED_CANDIDATE_CLASSES, WEAPON_CLASSES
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
    if trk.has_phone_object and trk.front_recording_stance:
        extras.append("holding a confirmed mobile phone in filming/recording stance")
    elif trk.has_phone_object:
        extras.append("holding a confirmed mobile phone")
    elif trk.hand_near_ear:
        extras.append("hand near face/ear (unconfirmed phone — could be resting/scratching)")
    if trk.head_scan_transitions >= 2:
        extras.append(f"scanning left/right ({trk.head_scan_transitions}x)")
    if trk.wrist_speed_norm >= settings.altercation_wrist_speed_threshold:
        extras.append("making rapid agitated hand movements")
    if trk.fall_velocity >= settings.rapid_collapse_drop_norm and trk.posture == "PERSON_DOWN":
        extras.append("rapid vertical collapse detected")
    if trk.has_bag:
        extras.append("carrying a bag")
    if trk.has_weapon:
        extras.append("carrying a weapon-class object")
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
        self._zone_recent_entries: Dict[Tuple[str, str], List[Tuple[str, float, str]]] = {}
        self._crowd_start_ts: Dict[str, float] = {}
        self._altercation_start_ts: Dict[Tuple[str, str, str], float] = {}
        self._bag_owners: Dict[Tuple[str, str], str] = {}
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
        weapons = [t for t in tracks if t.object_class in WEAPON_CLASSES]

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
                    # Track recent zone entries for tailgating detection
                    if trk.object_class == "person" and sensitivity in ("CRITICAL", "RESTRICTED"):
                        z_hist_key = (camera_code, zone_name)
                        hist = self._zone_recent_entries.setdefault(z_hist_key, [])
                        hist[:] = [(gid, et, mdir) for gid, et, mdir in hist if (ts - et) <= settings.tailgate_window_seconds]
                        hist.append((trk.global_track_id, ts, trk.movement_dir))
                        unique_entrants = {gid for gid, _, _ in hist}
                        if len(unique_entrants) >= 2 and self._can_emit(camera_code, zone_name, "TAILGATING_SUSPECTED", ts):
                            entrants_txt = ", ".join(sorted(unique_entrants))
                            events.append(
                                ActivityEvent(
                                    camera_code=camera_code,
                                    global_track_id=trk.global_track_id,
                                    local_track_id=trk.local_track_id,
                                    object_class="person",
                                    zone_name=zone_name,
                                    zone_sensitivity=sensitivity,
                                    activity_type="TAILGATING_SUSPECTED",
                                    confidence=trk.confidence,
                                    dwell_seconds=0.0,
                                    speed_norm=trk.speed_norm,
                                    cameras_count=len(trk.cameras_visited),
                                    description=f"Tailgating suspected: {len(unique_entrants)} subjects ({entrants_txt}) entered {sensitivity} zone '{zone_name}' within {settings.tailgate_window_seconds:.1f}s.",
                                    bbox_xyxy=trk.bbox_xyxy,
                                )
                            )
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
                elif trk.head_scan_transitions >= settings.recon_scan_transitions and trk.dwell_seconds >= 3.0:
                    trk.behavior_label = "RECON_SCANNING"
                elif trk.dwell_seconds >= settings.loiter_seconds_threshold and trk.tortuosity >= 2.6 and trk.speed_norm >= 0.045:
                    trk.behavior_label = "PACING_ERRATIC"
                elif matched_zone is not None and zone_dwell >= settings.loiter_seconds_threshold and trk.speed_norm < 0.04:
                    trk.behavior_label = "LOITERING"
                elif trk.speed_norm >= 0.035 or trk.movement_dir != "STATIONARY":
                    trk.behavior_label = "WALKING"
                else:
                    trk.behavior_label = "STANDING"

                if trk.posture == "PERSON_DOWN" and trk.fall_velocity >= settings.rapid_collapse_drop_norm:
                    if self._can_emit(camera_code, trk.global_track_id, "RAPID_COLLAPSE", ts):
                        events.append(
                            ActivityEvent(
                                camera_code=camera_code,
                                global_track_id=trk.global_track_id,
                                local_track_id=trk.local_track_id,
                                object_class=trk.object_class,
                                zone_name=zone_name,
                                zone_sensitivity="CRITICAL" if matched_zone else "MONITORED",
                                activity_type="RAPID_COLLAPSE",
                                confidence=trk.confidence,
                                dwell_seconds=zone_dwell,
                                speed_norm=trk.speed_norm,
                                cameras_count=len(trk.cameras_visited),
                                description=f"Rapid vertical collapse / fall detected for {trk.global_track_id} on {camera_code} (drop velocity {trk.fall_velocity:.2f}/s).",
                                bbox_xyxy=trk.bbox_xyxy,
                            )
                        )
                elif trk.posture == "PERSON_DOWN" and trk.posture_dwell_seconds >= 1.5:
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
                                dwell_seconds=trk.posture_dwell_seconds,
                                speed_norm=trk.speed_norm,
                                cameras_count=len(trk.cameras_visited),
                                description=f"Collapsed/fallen person detected ({trk.global_track_id}) on {camera_code} in '{zone_name}'.",
                                bbox_xyxy=trk.bbox_xyxy,
                            )
                        )

                elif trk.posture == "CROUCHING" and max(trk.posture_dwell_seconds, trk.dwell_seconds if trk.posture_since_ts <= 0 else 0.0) >= 1.6:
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
                                dwell_seconds=max(trk.posture_dwell_seconds, zone_dwell),
                                speed_norm=trk.speed_norm,
                                cameras_count=len(trk.cameras_visited),
                                description=f"Crouching / ducking posture observed for {trk.global_track_id} on {camera_code} (knee angle {trk.knee_angle_deg:.0f} deg).",
                                bbox_xyxy=trk.bbox_xyxy,
                            )
                        )

                elif trk.posture == "HANDS_RAISED" and len(persons) >= 2 and trk.posture_dwell_seconds >= 1.5:
                    if self._can_emit(camera_code, trk.global_track_id, "SURRENDER_OR_HOLDUP", ts):
                        events.append(
                            ActivityEvent(
                                camera_code=camera_code,
                                global_track_id=trk.global_track_id,
                                local_track_id=trk.local_track_id,
                                object_class=trk.object_class,
                                zone_name=zone_name,
                                zone_sensitivity="CRITICAL" if matched_zone else "RESTRICTED",
                                activity_type="SURRENDER_OR_HOLDUP",
                                confidence=trk.confidence,
                                dwell_seconds=trk.posture_dwell_seconds,
                                speed_norm=trk.speed_norm,
                                cameras_count=len(trk.cameras_visited),
                                description=f"Possible holdup/surrender: {trk.global_track_id} holding both hands high above shoulders while another person is present on {camera_code}.",
                                bbox_xyxy=trk.bbox_xyxy,
                            )
                        )

                elif trk.posture in ("HANDS_RAISED", "ARM_EXTENDED") and trk.posture_dwell_seconds >= 2.2:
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
                                dwell_seconds=trk.posture_dwell_seconds,
                                speed_norm=trk.speed_norm,
                                cameras_count=len(trk.cameras_visited),
                                description=f"Sustained upper-body gesture ({trk.posture.replace('_', ' ').lower()}, {trk.posture_dwell_seconds:.1f}s) by {trk.global_track_id} on {camera_code}.",
                                bbox_xyxy=trk.bbox_xyxy,
                            )
                        )

                # Concealment cue: hand near waist/pocket + glance scanning (theft/shoplifting/weapon-draw behavior)
                if trk.wrist_near_waist and trk.head_scan_transitions >= 1 and trk.dwell_seconds >= 3.0:
                    if self._can_emit(camera_code, trk.global_track_id, "CONCEALMENT_SUSPECTED", ts):
                        events.append(
                            ActivityEvent(
                                camera_code=camera_code,
                                global_track_id=trk.global_track_id,
                                local_track_id=trk.local_track_id,
                                object_class=trk.object_class,
                                zone_name=zone_name,
                                zone_sensitivity=sensitivity,
                                activity_type="CONCEALMENT_SUSPECTED",
                                confidence=trk.confidence,
                                dwell_seconds=zone_dwell,
                                speed_norm=trk.speed_norm,
                                cameras_count=len(trk.cameras_visited),
                                description=f"Potential item concealment/pocket-draw: {trk.global_track_id} keeping hand at waist/pocket while scanning left-right ({trk.head_scan_transitions}x).",
                                bbox_xyxy=trk.bbox_xyxy,
                            )
                        )

                # Break-in / prying cue: crouching/leaning near restricted zone with repeated rhythmic wrist motion
                if (
                    trk.posture in ("CROUCHING", "LEANING_LOW")
                    and trk.wrist_speed_norm >= 1.15
                    and trk.dwell_seconds >= 2.5
                    and matched_zone is not None
                ):
                    if self._can_emit(camera_code, trk.global_track_id, "BREAK_IN_PRYING", ts):
                        events.append(
                            ActivityEvent(
                                camera_code=camera_code,
                                global_track_id=trk.global_track_id,
                                local_track_id=trk.local_track_id,
                                object_class=trk.object_class,
                                zone_name=zone_name,
                                zone_sensitivity="CRITICAL" if sensitivity == "CRITICAL" else "RESTRICTED",
                                activity_type="BREAK_IN_PRYING",
                                confidence=trk.confidence,
                                dwell_seconds=zone_dwell,
                                speed_norm=trk.speed_norm,
                                cameras_count=len(trk.cameras_visited),
                                description=f"Forced entry / prying motion suspected for {trk.global_track_id} at '{zone_name}' (crouched/low + rapid wrist activity).",
                                bbox_xyxy=trk.bbox_xyxy,
                            )
                        )

                # Prolonged casing: extended dwell + head scanning + bag/phone or zone proximity
                if (
                    trk.dwell_seconds >= 12.0
                    and trk.head_scan_transitions >= 2
                    and (matched_zone is not None or trk.has_bag or trk.has_phone_object)
                ):
                    if self._can_emit(camera_code, trk.global_track_id, "PROLONGED_CASING", ts):
                        events.append(
                            ActivityEvent(
                                camera_code=camera_code,
                                global_track_id=trk.global_track_id,
                                local_track_id=trk.local_track_id,
                                object_class=trk.object_class,
                                zone_name=zone_name,
                                zone_sensitivity=sensitivity,
                                activity_type="PROLONGED_CASING",
                                confidence=trk.confidence,
                                dwell_seconds=zone_dwell,
                                speed_norm=trk.speed_norm,
                                cameras_count=len(trk.cameras_visited),
                                description=f"Prolonged target casing by {trk.global_track_id} on {camera_code} ({trk.dwell_seconds:.0f}s dwell, {trk.head_scan_transitions}x scanning).",
                                bbox_xyxy=trk.bbox_xyxy,
                            )
                        )

                if trk.has_weapon and self._can_emit(camera_code, trk.global_track_id, "WEAPON_DETECTED", ts):
                    near_wp = [w.object_class for w in weapons if _boxes_close_or_overlap(trk.bbox_xyxy, w.bbox_xyxy)]
                    wp_label = ", ".join(sorted(set(near_wp))) or "weapon"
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
                            description=f"Weapon-class object ({wp_label}) detected near {trk.global_track_id} on {camera_code}!",
                            bbox_xyxy=trk.bbox_xyxy,
                        )
                    )

                if trk.has_phone_object and trk.dwell_seconds >= 1.5 and self._can_emit(camera_code, trk.global_track_id, "PHONE_RECORDING_SUSPECTED", ts):
                    stance_note = " in front filming/recording stance" if trk.front_recording_stance else " (verify authorized use or recording)"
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
                            description=f"Confirmed mobile phone held by {trk.global_track_id} on {camera_code}{stance_note}.",
                            bbox_xyxy=trk.bbox_xyxy,
                        )
                    )

                if (
                    trk.head_scan_transitions >= settings.recon_scan_transitions
                    and trk.dwell_seconds >= 3.5
                    and (matched_zone is not None or trk.has_phone_object or trk.has_bag or trk.head_scan_transitions >= settings.recon_scan_transitions + 1)
                ):
                    if self._can_emit(camera_code, trk.global_track_id, "SUSPICIOUS_RECONNAISSANCE", ts):
                        events.append(
                            ActivityEvent(
                                camera_code=camera_code,
                                global_track_id=trk.global_track_id,
                                local_track_id=trk.local_track_id,
                                object_class=trk.object_class,
                                zone_name=zone_name,
                                zone_sensitivity=sensitivity,
                                activity_type="SUSPICIOUS_RECONNAISSANCE",
                                confidence=trk.confidence,
                                dwell_seconds=zone_dwell,
                                speed_norm=trk.speed_norm,
                                cameras_count=len(trk.cameras_visited),
                                description=f"Repeated left-right scanning ({trk.head_scan_transitions}x) by {trk.global_track_id} on {camera_code} — possible reconnaissance.",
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
                nearest_person = min(
                    persons,
                    key=lambda p: math.hypot(p.center_norm[0] - trk.center_norm[0], p.center_norm[1] - trk.center_norm[1]),
                    default=None,
                )
                nearest_person_dist = (
                    math.hypot(nearest_person.center_norm[0] - trk.center_norm[0], nearest_person.center_norm[1] - trk.center_norm[1])
                    if nearest_person is not None
                    else 999.0
                )
                bkey = (camera_code, trk.global_track_id)
                if nearest_person is not None and nearest_person_dist <= settings.unattended_owner_distance_norm * 0.9:
                    if bkey not in self._bag_owners:
                        self._bag_owners[bkey] = nearest_person.global_track_id
                        trk.original_owner_id = nearest_person.global_track_id
                    trk.owner_track_id = self._bag_owners[bkey]
                elif bkey in self._bag_owners:
                    trk.owner_track_id = self._bag_owners[bkey]
                    trk.original_owner_id = self._bag_owners[bkey]

                # Theft detection: bag/item displaced from its resting anchor with a DIFFERENT person or rapidly moving!
                anchor = trk.anchor_center_norm or trk.center_norm
                anchor_disp = math.hypot(trk.center_norm[0] - anchor[0], trk.center_norm[1] - anchor[1])
                orig_owner = self._bag_owners.get(bkey)
                if (
                    anchor_disp >= settings.theft_displacement_norm
                    and nearest_person is not None
                    and nearest_person_dist <= 0.16
                    and orig_owner is not None
                    and nearest_person.global_track_id != orig_owner
                ):
                    is_snatch = nearest_person.speed_norm >= 0.16 or trk.speed_norm >= 0.12
                    ev_type = "THEFT_SNATCH_AND_RUN" if is_snatch else "OBJECT_DISPLACEMENT_THEFT"
                    if self._can_emit(camera_code, trk.global_track_id, ev_type, ts):
                        events.append(
                            ActivityEvent(
                                camera_code=camera_code,
                                global_track_id=nearest_person.global_track_id,
                                local_track_id=nearest_person.local_track_id,
                                object_class=trk.object_class,
                                zone_name=zone_name,
                                zone_sensitivity="CRITICAL" if is_snatch else "RESTRICTED",
                                activity_type=ev_type,
                                confidence=min(trk.confidence, nearest_person.confidence),
                                dwell_seconds=trk.dwell_seconds,
                                speed_norm=max(trk.speed_norm, nearest_person.speed_norm),
                                cameras_count=len(nearest_person.cameras_visited),
                                description=(
                                    f"Possible theft ({ev_type.replace('_', ' ').lower()}): {nearest_person.global_track_id} "
                                    f"moved {trk.object_class} {trk.global_track_id} (original owner: {orig_owner}) "
                                    f"by {anchor_disp:.0%} of frame!"
                                ),
                                bbox_xyxy=nearest_person.bbox_xyxy,
                            )
                        )

                if trk.dwell_seconds >= settings.unattended_seconds_threshold and displacement < 0.04 and nearest_person_dist > settings.unattended_owner_distance_norm:
                    if self._can_emit(camera_code, trk.global_track_id, "UNATTENDED_OBJECT", ts):
                        owner_note = f" (last seen with {trk.owner_track_id})" if trk.owner_track_id else ""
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
                                description=f"Unattended {trk.object_class} ({trk.global_track_id}) left stationary for {trk.dwell_seconds:.1f}s{owner_note}.",
                                bbox_xyxy=trk.bbox_xyxy,
                            )
                        )

            # Sustained sprint (requires >=2 consecutive high-speed frames to prevent single-frame webcam false alarms)
            if (
                trk.object_class == "person"
                and trk.speed_norm >= settings.sprint_speed_norm_threshold
                and trk.dwell_seconds >= 1.5
                and (trk.high_speed_streak >= 2 or trk.baseline_speed_norm <= 0.02 and trk.speed_norm >= 0.35)
            ):
                is_flee = trk.baseline_speed_norm > 0.0 and (trk.speed_norm / max(0.03, trk.baseline_speed_norm)) >= 3.2 and (matched_zone is not None or len(persons) >= 2 or trk.has_bag)
                act_s = "FLEEING_SCENE" if is_flee else "UNUSUAL_MOVEMENT"
                if self._can_emit(camera_code, trk.global_track_id, act_s, ts):
                    events.append(
                        ActivityEvent(
                            camera_code=camera_code,
                            global_track_id=trk.global_track_id,
                            local_track_id=trk.local_track_id,
                            object_class=trk.object_class,
                            zone_name=zone_name,
                            zone_sensitivity="RESTRICTED" if is_flee else sensitivity,
                            activity_type=act_s,
                            confidence=trk.confidence,
                            dwell_seconds=zone_dwell,
                            speed_norm=trk.speed_norm,
                            cameras_count=len(trk.cameras_visited),
                            description=(
                                f"Sudden fleeing/flight detected for {trk.global_track_id} on {camera_code} (speed {trk.speed_norm:.2f} vs baseline {trk.baseline_speed_norm:.2f})."
                                if is_flee
                                else f"Rapid sustained movement / sprint detected for {trk.global_track_id} on {camera_code}."
                            ),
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

        # Multi-person behavioral analytics: altercation/confrontation & crowd gathering
        if len(persons) >= 2:
            active_pairs = set()
            for i in range(len(persons)):
                for j in range(i + 1, len(persons)):
                    pa, pb = persons[i], persons[j]
                    dist = math.hypot(pa.center_norm[0] - pb.center_norm[0], pa.center_norm[1] - pb.center_norm[1])
                    agitated = (
                        pa.wrist_speed_norm >= settings.altercation_wrist_speed_threshold
                        or pb.wrist_speed_norm >= settings.altercation_wrist_speed_threshold
                        or pa.posture in ("ARM_EXTENDED", "HANDS_RAISED")
                        or pb.posture in ("ARM_EXTENDED", "HANDS_RAISED")
                        or pa.posture_changes_count >= 4
                        or pb.posture_changes_count >= 4
                    )
                    if dist <= settings.altercation_dist_norm and agitated:
                        pkey = (camera_code, *sorted((pa.global_track_id, pb.global_track_id)))
                        active_pairs.add(pkey)
                        start = self._altercation_start_ts.setdefault(pkey, ts)
                        if (ts - start) >= 1.2 and self._can_emit(camera_code, f"{pkey[1]}+{pkey[2]}", "ALTERCATION_SUSPECTED", ts):
                            zone_n = pa.zone_name or pb.zone_name or "Active Field of View"
                            sens = pa.zone_sensitivity or pb.zone_sensitivity or "MONITORED"
                            ux1 = min(pa.bbox_xyxy[0], pb.bbox_xyxy[0])
                            uy1 = min(pa.bbox_xyxy[1], pb.bbox_xyxy[1])
                            ux2 = max(pa.bbox_xyxy[2], pb.bbox_xyxy[2])
                            uy2 = max(pa.bbox_xyxy[3], pb.bbox_xyxy[3])
                            events.append(
                                ActivityEvent(
                                    camera_code=camera_code,
                                    global_track_id=f"{pa.global_track_id},{pb.global_track_id}",
                                    local_track_id=pa.local_track_id,
                                    object_class="person",
                                    zone_name=zone_n,
                                    zone_sensitivity=sens,
                                    activity_type="ALTERCATION_SUSPECTED",
                                    confidence=max(pa.confidence, pb.confidence),
                                    dwell_seconds=ts - start,
                                    speed_norm=max(pa.speed_norm, pb.speed_norm),
                                    cameras_count=max(len(pa.cameras_visited), len(pb.cameras_visited)),
                                    description=f"Potential physical altercation/confrontation between {pa.global_track_id} and {pb.global_track_id} on {camera_code} (close proximity + agitated motion).",
                                    bbox_xyxy=(ux1, uy1, ux2, uy2),
                                )
                            )
                    # Pickpocket proximity check: one subject's wrist reaches inside another subject's torso/hip area
                    if dist <= settings.pickpocket_dist_norm and pa.object_class == "person" and pb.object_class == "person":
                        pair_key = "-".join(sorted((pa.global_track_id, pb.global_track_id)))
                        for actor, victim in ((pa, pb), (pb, pa)):
                            if actor.keypoints is None:
                                continue
                            vx1, vy1, vx2, vy2 = victim.bbox_xyxy
                            v_top = vy1 + 0.30 * (vy2 - vy1)
                            v_bot = vy1 + 0.80 * (vy2 - vy1)
                            reached_in = False
                            for w_idx in (9, 10):
                                if actor.keypoints[w_idx][2] > 0.35:
                                    wx, wy = float(actor.keypoints[w_idx][0]), float(actor.keypoints[w_idx][1])
                                    if (vx1 + 0.05 * (vx2 - vx1)) <= wx <= (vx2 - 0.05 * (vx2 - vx1)) and v_top <= wy <= v_bot:
                                        reached_in = True
                                        break
                            if reached_in and self._can_emit(camera_code, pair_key, "PICKPOCKET_PROXIMITY", ts):
                                events.append(
                                    ActivityEvent(
                                        camera_code=camera_code,
                                        global_track_id=actor.global_track_id,
                                        local_track_id=actor.local_track_id,
                                        object_class="person",
                                        zone_name=actor.zone_name or victim.zone_name or "Active Field of View",
                                        zone_sensitivity=actor.zone_sensitivity or victim.zone_sensitivity or "RESTRICTED",
                                        activity_type="PICKPOCKET_PROXIMITY",
                                        confidence=min(actor.confidence, victim.confidence),
                                        dwell_seconds=min(actor.dwell_seconds, victim.dwell_seconds),
                                        speed_norm=actor.speed_norm,
                                        cameras_count=len(actor.cameras_visited),
                                        description=f"One person's hand moved close to another person's body or pocket on {camera_code} ({actor.global_track_id} near {victim.global_track_id}).",
                                        bbox_xyxy=actor.bbox_xyxy,
                                    )
                                )
                                break
            for k in list(self._altercation_start_ts.keys()):
                if k[0] == camera_code and k not in active_pairs:
                    self._altercation_start_ts.pop(k, None)

        if len(persons) >= settings.crowd_min_count:
            # Find densest cluster center
            cluster_members: List[TrackState] = []
            for p in persons:
                neighbors = [
                    q for q in persons
                    if math.hypot(p.center_norm[0] - q.center_norm[0], p.center_norm[1] - q.center_norm[1]) <= settings.crowd_radius_norm
                ]
                if len(neighbors) > len(cluster_members):
                    cluster_members = neighbors
            if len(cluster_members) >= settings.crowd_min_count:
                c_start = self._crowd_start_ts.setdefault(camera_code, ts)
                c_dwell = ts - c_start
                if c_dwell >= settings.crowd_seconds_threshold and self._can_emit(camera_code, "CROWD", "CROWD_GATHERING", ts):
                    lead = cluster_members[0]
                    sens = lead.zone_sensitivity or "MONITORED"
                    zone_n = lead.zone_name or "Active Field of View"
                    ids_txt = ", ".join(m.global_track_id for m in cluster_members[:4])
                    events.append(
                        ActivityEvent(
                            camera_code=camera_code,
                            global_track_id=f"CROWD-{len(cluster_members)}",
                            local_track_id=lead.local_track_id,
                            object_class="person",
                            zone_name=zone_n,
                            zone_sensitivity=sens,
                            activity_type="CROWD_GATHERING",
                            confidence=sum(m.confidence for m in cluster_members) / len(cluster_members),
                            dwell_seconds=c_dwell,
                            speed_norm=max(m.speed_norm for m in cluster_members),
                            cameras_count=1,
                            description=f"Crowd gathering of {len(cluster_members)} people ({ids_txt}) clustering in '{zone_n}' on {camera_code} for {c_dwell:.1f}s.",
                            bbox_xyxy=lead.bbox_xyxy,
                        )
                    )
            else:
                self._crowd_start_ts.pop(camera_code, None)
        else:
            self._crowd_start_ts.pop(camera_code, None)

        return events
