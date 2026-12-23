import math
import time
import threading
from collections import Counter, deque
from dataclasses import dataclass, field
from typing import Deque, Dict, List, Optional, Tuple
import numpy as np
from deep_sort_realtime.deepsort_tracker import DeepSort

from app.ai.detector import Detection, VEHICLE_CLASSES, analyze_pose_details, box_iou


@dataclass
class TrackState:
    local_track_id: str
    global_track_id: str
    camera_code: str
    object_class: str
    confidence: float
    bbox_xyxy: Tuple[float, float, float, float]
    center_norm: Tuple[float, float]
    foot_norm: Tuple[float, float]
    speed_norm: float
    movement_dir: str
    dwell_seconds: float
    tortuosity: float
    first_seen_ts: float
    last_seen_ts: float
    zone_name: Optional[str] = None
    zone_sensitivity: Optional[str] = None
    posture: str = "UPRIGHT"
    head_yaw: str = "FORWARD"
    hand_near_ear: bool = False
    front_recording_stance: bool = False
    wrist_near_waist: bool = False
    torso_angle_deg: float = 90.0
    knee_angle_deg: float = 180.0
    behavior_label: str = "STANDING"
    keypoints: Optional[np.ndarray] = None
    baseline_shoulder_y: Optional[float] = None
    has_phone: bool = False
    has_phone_object: bool = False
    has_bag: bool = False
    has_weapon: bool = False
    owner_track_id: Optional[str] = None
    original_owner_id: Optional[str] = None
    anchor_center_norm: Optional[Tuple[float, float]] = None
    posture_since_ts: float = 0.0
    posture_dwell_seconds: float = 0.0
    baseline_speed_norm: float = 0.02
    high_speed_streak: int = 0
    head_scan_transitions: int = 0
    wrist_speed_norm: float = 0.0
    fall_velocity: float = 0.0
    posture_changes_count: int = 0
    frame_w: int = 640
    frame_h: int = 480
    cameras_visited: List[str] = field(default_factory=list)
    trajectory: Deque[Tuple[float, float, float]] = field(default_factory=lambda: deque(maxlen=180))
    area_history: Deque[float] = field(default_factory=lambda: deque(maxlen=24))
    height_history: Deque[Tuple[float, float]] = field(default_factory=lambda: deque(maxlen=24))
    posture_history: Deque[str] = field(default_factory=lambda: deque(maxlen=7))
    posture_change_ts: Deque[float] = field(default_factory=lambda: deque(maxlen=30))
    yaw_history: Deque[Tuple[str, float]] = field(default_factory=lambda: deque(maxlen=60))
    wrist_history: Deque[Tuple[Tuple[float, float], Tuple[float, float], float, float]] = field(default_factory=lambda: deque(maxlen=12))


@dataclass
class ReIDEntry:
    global_track_id: str
    object_class: str
    embedding: np.ndarray
    last_camera: str
    last_seen_ts: float
    cameras_visited: List[str]


class CrossCameraReID:
    def __init__(self, similarity_threshold: float = 0.78, gallery_ttl_sec: float = 120.0):
        self.similarity_threshold = similarity_threshold
        self.gallery_ttl_sec = gallery_ttl_sec
        self._lock = threading.Lock()
        self._local_to_global: Dict[Tuple[str, str], str] = {}
        self._gallery: Dict[str, ReIDEntry] = {}
        self._counters = {"person": 0, "vehicle": 0, "object": 0}
        self.transit_events: Deque[dict] = deque(maxlen=100)

    def _next_global_id(self, object_class: str) -> str:
        if object_class == "person":
            self._counters["person"] += 1
            return f"GLB-P-{self._counters['person']:03d}"
        if object_class in VEHICLE_CLASSES:
            self._counters["vehicle"] += 1
            return f"GLB-V-{self._counters['vehicle']:03d}"
        self._counters["object"] += 1
        return f"GLB-O-{self._counters['object']:03d}"

    @staticmethod
    def _class_compatible(cls_a: str, cls_b: str) -> bool:
        if cls_a == cls_b:
            return True
        if cls_a in VEHICLE_CLASSES and cls_b in VEHICLE_CLASSES:
            return True
        return False

    def resolve(
        self,
        camera_code: str,
        local_track_id: str,
        object_class: str,
        embedding: Optional[np.ndarray],
        now_ts: float,
    ) -> Tuple[str, List[str]]:
        key = (camera_code, local_track_id)
        with self._lock:
            stale_keys = [
                gid for gid, entry in self._gallery.items()
                if (now_ts - entry.last_seen_ts) > self.gallery_ttl_sec
            ]
            for gid in stale_keys:
                self._gallery.pop(gid, None)

            if key in self._local_to_global:
                gid = self._local_to_global[key]
                entry = self._gallery.get(gid)
                if entry is not None:
                    entry.last_seen_ts = now_ts
                    if camera_code not in entry.cameras_visited:
                        prev_cam = entry.last_camera
                        entry.cameras_visited.append(camera_code)
                        self.transit_events.appendleft(
                            {
                                "global_track_id": gid,
                                "object_class": object_class,
                                "from_camera": prev_cam,
                                "to_camera": camera_code,
                                "timestamp": now_ts,
                            }
                        )
                    entry.last_camera = camera_code
                    if embedding is not None and entry.embedding.shape == embedding.shape and np.linalg.norm(embedding) > 1e-6:
                        blended = 0.75 * entry.embedding + 0.25 * embedding
                        norm = float(np.linalg.norm(blended))
                        if norm > 1e-6:
                            entry.embedding = blended / norm
                    return gid, list(entry.cameras_visited)

            best_gid: Optional[str] = None
            best_sim = -1.0
            if embedding is not None and np.linalg.norm(embedding) > 1e-6:
                for gid, entry in self._gallery.items():
                    if entry.last_camera == camera_code:
                        continue
                    if not self._class_compatible(entry.object_class, object_class):
                        continue
                    if entry.embedding.shape != embedding.shape:
                        continue
                    sim = float(np.dot(embedding, entry.embedding))
                    if sim >= self.similarity_threshold and sim > best_sim:
                        best_sim = sim
                        best_gid = gid

            if best_gid is not None:
                entry = self._gallery[best_gid]
                prev_cam = entry.last_camera
                self._local_to_global[key] = best_gid
                entry.last_seen_ts = now_ts
                entry.last_camera = camera_code
                if camera_code not in entry.cameras_visited:
                    entry.cameras_visited.append(camera_code)
                    self.transit_events.appendleft(
                        {
                            "global_track_id": best_gid,
                            "object_class": object_class,
                            "from_camera": prev_cam,
                            "to_camera": camera_code,
                            "similarity": round(best_sim, 3),
                            "timestamp": now_ts,
                        }
                    )
                return best_gid, list(entry.cameras_visited)

            new_gid = self._next_global_id(object_class)
            emb = embedding if embedding is not None else np.zeros(132, dtype=np.float32)
            self._local_to_global[key] = new_gid
            self._gallery[new_gid] = ReIDEntry(
                global_track_id=new_gid,
                object_class=object_class,
                embedding=emb.copy(),
                last_camera=camera_code,
                last_seen_ts=now_ts,
                cameras_visited=[camera_code],
            )
            return new_gid, [camera_code]

    def get_recent_transits(self, limit: int = 20) -> List[dict]:
        with self._lock:
            return list(self.transit_events)[:limit]


class CameraTracker:
    """
    Wraps DeepSORT with EMA keypoint smoothing, posture majority voting,
    and approach/retreat/lateral movement direction tracking.
    """

    def __init__(self, camera_code: str, reid: CrossCameraReID):
        self.camera_code = camera_code
        self.reid = reid
        self.tracker = DeepSort(
            max_age=28,
            n_init=2,
            nms_max_overlap=0.75,
            max_cosine_distance=0.35,
            nn_budget=100,
            embedder=None,
        )
        self.tracks: Dict[str, TrackState] = {}

    def update(
        self,
        detections: List[Detection],
        frame_shape: Tuple[int, int],
        now_ts: Optional[float] = None,
    ) -> List[TrackState]:
        ts = now_ts if now_ts is not None else time.time()
        h_img, w_img = frame_shape[:2]

        raw_dets = []
        embeds = []
        for det in detections:
            raw_dets.append(([det.bbox_ltwh[0], det.bbox_ltwh[1], det.bbox_ltwh[2], det.bbox_ltwh[3]], det.confidence, det.class_name))
            embeds.append(det.embedding)

        ds_tracks = self.tracker.update_tracks(raw_dets, embeds=embeds)

        active_states: List[TrackState] = []
        seen_ids = set()

        for trk in ds_tracks:
            if not trk.is_confirmed() or trk.time_since_update > 1:
                continue

            local_id = str(trk.track_id)
            seen_ids.add(local_id)
            ltrb = trk.to_ltrb()
            x1, y1, x2, y2 = [float(v) for v in ltrb]
            x1 = max(0.0, min(float(w_img - 1), x1))
            x2 = max(x1 + 1.0, min(float(w_img), x2))
            y1 = max(0.0, min(float(h_img - 1), y1))
            y2 = max(y1 + 1.0, min(float(h_img), y2))

            cx = ((x1 + x2) * 0.5) / max(1.0, float(w_img))
            cy = ((y1 + y2) * 0.5) / max(1.0, float(h_img))
            fx = ((x1 + x2) * 0.5) / max(1.0, float(w_img))
            fy = y2 / max(1.0, float(h_img))
            area_norm = ((x2 - x1) * (y2 - y1)) / max(1.0, float(w_img * h_img))

            cls_name = trk.get_det_class() or "person"
            conf = float(trk.get_det_conf() or 0.75)

            # Class-aware IoU + normalized center distance matching prevents bag/phone from stealing person embeddings
            best_det: Optional[Detection] = None
            best_match_score = -1.0
            trk_diag = max(1.0, math.hypot(x2 - x1, y2 - y1))
            trk_cx, trk_cy = (x1 + x2) * 0.5, (y1 + y2) * 0.5
            for det in detections:
                if not CrossCameraReID._class_compatible(det.class_name, cls_name):
                    continue
                iou = box_iou((x1, y1, x2, y2), det.bbox_xyxy)
                dcx = (det.bbox_xyxy[0] + det.bbox_xyxy[2]) * 0.5
                dcy = (det.bbox_xyxy[1] + det.bbox_xyxy[3]) * 0.5
                norm_d = math.hypot(dcx - trk_cx, dcy - trk_cy) / trk_diag
                score = (0.70 * iou) + (0.30 * max(0.0, 1.0 - norm_d))
                if (iou >= 0.15 or norm_d < 0.6) and score > best_match_score:
                    best_match_score = score
                    best_det = det

            best_emb = best_det.embedding if best_det else None
            raw_kpt = best_det.keypoints if (best_det and best_det.class_name == "person") else None
            raw_posture = best_det.posture if (best_det and best_det.class_name == "person") else "UPRIGHT"
            head_yaw = best_det.head_yaw if (best_det and best_det.class_name == "person") else "FORWARD"
            hand_near_ear = best_det.hand_near_ear if (best_det and best_det.class_name == "person") else False
            front_rec = best_det.front_recording_stance if (best_det and best_det.class_name == "person") else False
            w_waist = best_det.wrist_near_waist if (best_det and best_det.class_name == "person") else False
            torso_ang = best_det.torso_angle_deg if (best_det and best_det.class_name == "person") else 90.0
            knee_ang = best_det.knee_angle_deg if (best_det and best_det.class_name == "person") else 180.0
            height_norm = (y2 - y1) / max(1.0, float(h_img))

            global_id, cameras_visited = self.reid.resolve(
                camera_code=self.camera_code,
                local_track_id=local_id,
                object_class=cls_name,
                embedding=best_emb,
                now_ts=ts,
            )

            prev = self.tracks.get(local_id)
            if prev is None:
                state = TrackState(
                    local_track_id=local_id,
                    global_track_id=global_id,
                    camera_code=self.camera_code,
                    object_class=cls_name,
                    confidence=conf,
                    bbox_xyxy=(x1, y1, x2, y2),
                    center_norm=(cx, cy),
                    foot_norm=(fx, fy),
                    speed_norm=0.0,
                    movement_dir="STATIONARY",
                    dwell_seconds=0.0,
                    tortuosity=1.0,
                    first_seen_ts=ts,
                    last_seen_ts=ts,
                    posture=raw_posture,
                    head_yaw=head_yaw,
                    hand_near_ear=hand_near_ear,
                    front_recording_stance=front_rec,
                    wrist_near_waist=w_waist,
                    torso_angle_deg=torso_ang,
                    knee_angle_deg=knee_ang,
                    anchor_center_norm=(cx, cy),
                    posture_since_ts=ts,
                    posture_dwell_seconds=0.0,
                    frame_w=w_img,
                    frame_h=h_img,
                    keypoints=raw_kpt,
                    cameras_visited=cameras_visited,
                )
                if raw_kpt is not None and raw_kpt[5][2] > 0.4 and raw_kpt[6][2] > 0.4:
                    state.baseline_shoulder_y = ((raw_kpt[5][1] + raw_kpt[6][1]) * 0.5) / max(1.0, float(h_img))
                state.posture_history.append(raw_posture)
                state.trajectory.append((cx, cy, ts))
                state.area_history.append(area_norm)
                state.height_history.append((height_norm, ts))
                if head_yaw in ("LOOKING_LEFT", "LOOKING_RIGHT"):
                    state.yaw_history.append((head_yaw, ts))
                self.tracks[local_id] = state
            else:
                state = prev
                prev_posture = state.posture
                state.global_track_id = global_id
                state.object_class = cls_name
                state.confidence = conf
                state.bbox_xyxy = (x1, y1, x2, y2)
                state.center_norm = (cx, cy)
                state.foot_norm = (fx, fy)
                state.last_seen_ts = ts
                state.dwell_seconds = ts - state.first_seen_ts
                state.head_yaw = head_yaw
                state.front_recording_stance = front_rec
                state.wrist_near_waist = w_waist
                state.torso_angle_deg = torso_ang
                state.knee_angle_deg = knee_ang
                state.frame_w = w_img
                state.frame_h = h_img
                state.cameras_visited = cameras_visited
                if state.anchor_center_norm is None:
                    state.anchor_center_norm = (cx, cy)

                # EMA keypoint smoothing eliminates single-frame jitter
                if raw_kpt is not None:
                    if state.keypoints is not None:
                        smoothed = state.keypoints.copy()
                        valid_mask = (raw_kpt[:, 2] > 0.30) & (state.keypoints[:, 2] > 0.30)
                        smoothed[valid_mask, :2] = 0.65 * raw_kpt[valid_mask, :2] + 0.35 * state.keypoints[valid_mask, :2]
                        smoothed[:, 2] = raw_kpt[:, 2]
                        state.keypoints = smoothed
                    else:
                        state.keypoints = raw_kpt

                    if state.baseline_shoulder_y is None and raw_kpt[5][2] > 0.4 and raw_kpt[6][2] > 0.4:
                        state.baseline_shoulder_y = ((raw_kpt[5][1] + raw_kpt[6][1]) * 0.5) / max(1.0, float(h_img))

                    p_info = analyze_pose_details(
                        state.keypoints, (x1, y1, x2, y2), state.baseline_shoulder_y, h_img
                    )
                    raw_posture = p_info["posture"]
                    state.head_yaw = p_info["head_yaw"]
                    state.hand_near_ear = p_info["hand_near_ear"]
                    state.front_recording_stance = p_info["front_recording_stance"]
                    state.wrist_near_waist = p_info["wrist_near_waist"]
                    state.torso_angle_deg = p_info["torso_angle_deg"]
                    state.knee_angle_deg = p_info["knee_angle_deg"]

                    # Track normalized wrist velocity (shoulder-span units per second) for agitation/strike detection
                    sh_span = (
                        max(16.0, abs(float(state.keypoints[5][0] - state.keypoints[6][0])))
                        if (state.keypoints[5][2] > 0.35 and state.keypoints[6][2] > 0.35)
                        else max(24.0, (x2 - x1) * 0.45)
                    )
                    lw = (float(state.keypoints[9][0]), float(state.keypoints[9][1])) if state.keypoints[9][2] > 0.32 else (-1.0, -1.0)
                    rw = (float(state.keypoints[10][0]), float(state.keypoints[10][1])) if state.keypoints[10][2] > 0.32 else (-1.0, -1.0)
                    state.wrist_history.append((lw, rw, sh_span, ts))
                    if len(state.wrist_history) >= 3:
                        plw, prw, pspan, pts_w = state.wrist_history[-3]
                        dtw = max(0.05, ts - pts_w)
                        speeds = []
                        if lw[0] >= 0 and plw[0] >= 0:
                            speeds.append(math.hypot(lw[0] - plw[0], lw[1] - plw[1]) / max(16.0, pspan) / dtw)
                        if rw[0] >= 0 and prw[0] >= 0:
                            speeds.append(math.hypot(rw[0] - prw[0], rw[1] - prw[1]) / max(16.0, pspan) / dtw)
                        state.wrist_speed_norm = max(speeds) if speeds else 0.0

                # Track real left<->right head-scan transitions in last 15s (reconnaissance indicator)
                if state.head_yaw in ("LOOKING_LEFT", "LOOKING_RIGHT"):
                    state.yaw_history.append((state.head_yaw, ts))
                recent_yaws = [y for y, yt in state.yaw_history if (ts - yt) <= 15.0]
                transitions = 0
                for yi in range(1, len(recent_yaws)):
                    if recent_yaws[yi] != recent_yaws[yi - 1]:
                        transitions += 1
                state.head_scan_transitions = transitions

                # Majority vote over last 7 frames for rock-solid posture stability
                state.posture_history.append(raw_posture)
                most_common, count = Counter(state.posture_history).most_common(1)[0]
                if count >= 2 or len(state.posture_history) < 3:
                    state.posture = most_common
                if state.posture != prev_posture:
                    state.posture_change_ts.append(ts)
                    state.posture_since_ts = ts
                    state.posture_dwell_seconds = 0.0
                else:
                    if state.posture_since_ts <= 0.0:
                        state.posture_since_ts = ts
                    state.posture_dwell_seconds = ts - state.posture_since_ts
                state.posture_changes_count = sum(1 for pt in state.posture_change_ts if (ts - pt) <= 10.0)

                state.trajectory.append((cx, cy, ts))
                state.area_history.append(area_norm)
                state.height_history.append((height_norm, ts))

                # Fall velocity: sudden normalized height collapse within ~1.5s
                h_hist = [(hn, ht) for hn, ht in state.height_history if (ts - ht) <= 1.8]
                if len(h_hist) >= 3:
                    max_h = max(hn for hn, _ in h_hist)
                    drop = max_h - height_norm
                    dt_h = max(0.15, ts - h_hist[0][1])
                    state.fall_velocity = max(0.0, drop / dt_h)
                else:
                    state.fall_velocity = 0.0

                pts = list(state.trajectory)
                if len(pts) >= 3:
                    ref_idx = max(0, len(pts) - 8)
                    rx, ry, rts = pts[ref_idx]
                    dt = max(0.05, ts - rts)
                    dx = cx - rx
                    dy = cy - ry
                    dist = float(np.hypot(dx, dy))
                    state.speed_norm = dist / dt
                    if state.speed_norm >= 0.24:
                        state.high_speed_streak += 1
                    else:
                        state.high_speed_streak = 0
                    # Slowly adapt personal baseline speed when not sprinting
                    if state.speed_norm < 0.18:
                        state.baseline_speed_norm = 0.92 * state.baseline_speed_norm + 0.08 * state.speed_norm

                    # Direction & depth motion (approaching / moving away / left / right)
                    areas = list(state.area_history)
                    area_delta = (areas[-1] - areas[0]) / max(0.01, areas[0]) if len(areas) >= 6 else 0.0
                    if state.speed_norm < 0.03 and abs(area_delta) < 0.16:
                        state.movement_dir = "STATIONARY"
                    elif area_delta > 0.20:
                        state.movement_dir = "APPROACHING"
                    elif area_delta < -0.20:
                        state.movement_dir = "MOVING_AWAY"
                    elif abs(dx) >= abs(dy):
                        state.movement_dir = "MOVING_RIGHT" if dx > 0 else "MOVING_LEFT"
                    else:
                        state.movement_dir = "MOVING_CLOSER" if dy > 0 else "MOVING_BACK"

                    # Compute tortuosity ONLY over the last 15 seconds with a wider deadzone
                    # so seated breathing/shifting NEVER triggers false PACING_ERRATIC!
                    win_pts = [p for p in pts if (ts - p[2]) <= 15.0]
                    total_path = 0.0
                    for i in range(1, len(win_pts)):
                        step = float(np.hypot(win_pts[i][0] - win_pts[i - 1][0], win_pts[i][1] - win_pts[i - 1][1]))
                        if step > 0.022:
                            total_path += step
                    net_disp = (
                        float(np.hypot(win_pts[-1][0] - win_pts[0][0], win_pts[-1][1] - win_pts[0][1]))
                        if len(win_pts) >= 2
                        else 0.0
                    )
                    state.tortuosity = (total_path / max(0.08, net_disp)) if total_path >= 0.35 else 1.0

            active_states.append(state)

        expired = [
            tid for tid, st in self.tracks.items()
            if tid not in seen_ids and (ts - st.last_seen_ts) > 5.0
        ]
        for tid in expired:
            self.tracks.pop(tid, None)

        return active_states
