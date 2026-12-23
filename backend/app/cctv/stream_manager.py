import asyncio
import base64
import json
import logging
import os
import queue
import time
from collections import deque
from dataclasses import dataclass, field
from pathlib import Path
from threading import Lock, Thread
from typing import Callable, Deque, Dict, List, Optional, Tuple

import cv2
import httpx
import numpy as np

from app.ai.activity_analyzer import (
    ActivityEvent,
    SuspiciousActivityAnalyzer,
    describe_track_plain_english,
)
from app.ai.detector import SKELETON_EDGES, Detection, YoloDetector
from app.ai.risk_engine import assess_risk
from app.ai.tracker import CameraTracker, CrossCameraReID, TrackState
from app.config import settings

logger = logging.getLogger("aegis.cctv")

os.environ.setdefault("OPENCV_FFMPEG_CAPTURE_OPTIONS", "rtsp_transport;tcp")


class SnapshotHttpCapture:
    """Fallback capture for phone IP Webcam `/shot.jpg` snapshot endpoints."""

    def __init__(self, url: str):
        self.url = url
        self._client = httpx.Client(timeout=3.0)
        self._opened = True

    def isOpened(self) -> bool:
        return self._opened

    def read(self) -> Tuple[bool, Optional[np.ndarray]]:
        try:
            r = self._client.get(self.url)
            if r.status_code != 200:
                return False, None
            arr = np.frombuffer(r.content, dtype=np.uint8)
            frame = cv2.imdecode(arr, cv2.IMREAD_COLOR)
            return (frame is not None), frame
        except Exception:
            return False, None

    def release(self):
        self._opened = False
        try:
            self._client.close()
        except Exception:
            pass


def normalize_phone_candidates(uri: str) -> List[str]:
    raw = uri.strip()
    if not raw:
        return []
    if not raw.startswith(("http://", "https://", "rtsp://")):
        raw = f"http://{raw}"

    candidates = [raw]
    base = raw.rstrip("/")
    if not any(base.endswith(suf) for suf in ("/video", "/videofeed", "/mjpeg", "/shot.jpg", ".sdp")):
        candidates.extend([
            f"{base}/video",
            f"{base}/videofeed",
            f"{base}/mjpeg",
            f"{base}/shot.jpg",
        ])
    return list(dict.fromkeys(candidates))


def open_real_capture(source_type: str, source_uri: str) -> Tuple[Optional[object], str, Optional[str]]:
    if source_type == "webcam":
        idx = int(source_uri) if source_uri.strip().isdigit() else 0
        backend = cv2.CAP_DSHOW if os.name == "nt" else cv2.CAP_ANY
        cap = cv2.VideoCapture(idx, backend)
        if not cap.isOpened():
            cap = cv2.VideoCapture(idx)
        if cap.isOpened():
            cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)
            ok, frame = cap.read()
            if ok and frame is not None:
                return cap, str(idx), None
            cap.release()
        return None, str(idx), f"Unable to read frames from webcam index {idx}. Ensure camera is not in use by another app."

    if source_type == "phone_ip":
        candidates = normalize_phone_candidates(source_uri)
        for cand in candidates:
            if cand.endswith("/shot.jpg"):
                snap = SnapshotHttpCapture(cand)
                ok, frame = snap.read()
                if ok and frame is not None:
                    return snap, cand, None
                snap.release()
            else:
                cap = cv2.VideoCapture(cand)
                if cap.isOpened():
                    cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)
                    ok, frame = cap.read()
                    if ok and frame is not None:
                        return cap, cand, None
                    cap.release()
        return None, source_uri, (
            f"Could not connect to Phone Camera at '{source_uri}'. Verify both devices are on the same Wi-Fi "
            f"and IP Webcam / DroidCam is running (e.g. http://<phone-ip>:8080/video)."
        )

    if source_type == "rtsp":
        cap = cv2.VideoCapture(source_uri, cv2.CAP_FFMPEG)
        if not cap.isOpened():
            cap = cv2.VideoCapture(source_uri)
        if cap.isOpened():
            cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)
            ok, frame = cap.read()
            if ok and frame is not None:
                return cap, source_uri, None
            cap.release()
        return None, source_uri, f"RTSP/IP CCTV stream unreachable at '{source_uri}'."

    if source_type == "video_file":
        cap = cv2.VideoCapture(source_uri)
        if cap.isOpened():
            ok, frame = cap.read()
            if ok and frame is not None:
                cap.set(cv2.CAP_PROP_POS_FRAMES, 0)
                return cap, source_uri, None
            cap.release()
        return None, source_uri, f"Unable to decode video file '{source_uri}'."

    return None, source_uri, f"Unsupported camera source type: {source_type}"


def test_camera_connection(source_type: str, source_uri: str) -> dict:
    cap, resolved_uri, err = open_real_capture(source_type, source_uri)
    if cap is None:
        return {"ok": False, "resolved_uri": resolved_uri, "error": err}

    ok, frame = cap.read()
    cap.release()
    if not ok or frame is None:
        return {"ok": False, "resolved_uri": resolved_uri, "error": "Camera opened but returned empty frame."}

    h, w = frame.shape[:2]
    preview = cv2.resize(frame, (480, max(240, int(480 * h / max(1, w)))))
    ok_jpg, buf = cv2.imencode(".jpg", preview, [int(cv2.IMWRITE_JPEG_QUALITY), 80])
    return {
        "ok": True,
        "resolved_uri": resolved_uri,
        "resolution": f"{w}x{h}",
        "preview_b64": base64.b64encode(buf.tobytes()).decode("ascii") if ok_jpg else None,
    }


@dataclass
class CameraWorkerState:
    camera_code: str
    name: str
    sector: str
    source_type: str
    source_uri: str
    night_vision_enhance: bool
    zones: List[dict]
    status: str = "CONNECTING"
    error_message: Optional[str] = None
    current_fps: float = 0.0
    ai_fps: float = 0.0
    night_mode: bool = False
    active_tracks: List[dict] = field(default_factory=list)
    live_summary: str = "Area clear. Monitoring camera feed..."
    live_summary_lines: List[str] = field(default_factory=list)
    latest_jpeg: Optional[bytes] = None
    latest_clean_jpeg: Optional[bytes] = None
    frame_seq: int = 0
    raw_frame: Optional[np.ndarray] = None
    raw_seq: int = 0
    latest_track_states: List[TrackState] = field(default_factory=list)
    latest_events: List[ActivityEvent] = field(default_factory=list)
    latest_events_ts: float = 0.0
    frame_buffer: Deque[np.ndarray] = field(default_factory=lambda: deque(maxlen=60))
    uplink_queue: Optional[queue.Queue] = None
    state_lock: Lock = field(default_factory=Lock)


class CctvPipelineManager:
    """
    Decoupled real-time CCTV pipeline:
    - Capture & render thread runs at ~20 FPS so dashboard video is smooth and lag-free.
    - AI thread continuously pulls only the newest frame for YOLOv8 + Pose + DeepSORT + Behavior.
    """

    def __init__(
        self,
        detector: YoloDetector,
        on_incident_callback: Callable,
        on_behavior_callback: Optional[Callable] = None,
        loop: Optional[asyncio.AbstractEventLoop] = None,
    ):
        self.detector = detector
        self.on_incident_callback = on_incident_callback
        self.on_behavior_callback = on_behavior_callback
        self.loop = loop
        self.reid = CrossCameraReID()
        self.analyzer = SuspiciousActivityAnalyzer()
        self.workers: Dict[str, CameraWorkerState] = {}
        self._trackers: Dict[str, CameraTracker] = {}
        self._capture_threads: Dict[str, Thread] = {}
        self._ai_threads: Dict[str, Thread] = {}
        self._stop_flags: Dict[str, bool] = {}
        self._lock = Lock()
        self._inference_lock = Lock()

    def start_camera(self, cam_dict: dict):
        code = cam_dict["camera_code"]
        self.stop_camera(code)

        zones = cam_dict.get("zones", [])
        if isinstance(zones, str):
            zones = json.loads(zones)

        src_type = cam_dict["source_type"]
        worker = CameraWorkerState(
            camera_code=code,
            name=cam_dict["name"],
            sector=cam_dict.get("sector", "ALPHA"),
            source_type=src_type,
            source_uri=cam_dict["source_uri"],
            night_vision_enhance=cam_dict.get("night_vision_enhance", True),
            zones=zones,
            uplink_queue=queue.Queue(maxsize=2) if src_type == "browser_uplink" else None,
        )
        with self._lock:
            self.workers[code] = worker
            self._trackers[code] = CameraTracker(code, self.reid)
            self._stop_flags[code] = False

        th_cap = Thread(target=self._run_capture_loop, args=(code,), daemon=True, name=f"cap-{code}")
        th_ai = Thread(target=self._run_ai_loop, args=(code,), daemon=True, name=f"ai-{code}")
        self._capture_threads[code] = th_cap
        self._ai_threads[code] = th_ai
        th_cap.start()
        th_ai.start()
        logger.info("Started decoupled Capture (20fps) + AI threads for %s (%s)", code, src_type)

    def stop_camera(self, camera_code: str, remove_worker: bool = False):
        with self._lock:
            self._stop_flags[camera_code] = True
        for pool in (self._capture_threads, self._ai_threads):
            th = pool.pop(camera_code, None)
            if th and th.is_alive():
                th.join(timeout=2.0)
        if remove_worker:
            with self._lock:
                self.workers.pop(camera_code, None)
                self._trackers.pop(camera_code, None)

    def stop_all(self):
        for code in list(self.workers.keys()):
            self.stop_camera(code)

    def update_zones(self, camera_code: str, zones: List[dict]):
        with self._lock:
            if camera_code in self.workers:
                self.workers[camera_code].zones = zones

    def push_uplink_frame(self, camera_code: str, jpeg_bytes: bytes) -> bool:
        w = self.workers.get(camera_code)
        if not w or w.uplink_queue is None:
            return False
        arr = np.frombuffer(jpeg_bytes, dtype=np.uint8)
        frame = cv2.imdecode(arr, cv2.IMREAD_COLOR)
        if frame is None:
            return False
        if w.uplink_queue.full():
            try:
                w.uplink_queue.get_nowait()
            except queue.Empty:
                pass
        w.uplink_queue.put_nowait(frame)
        return True

    def _render_status_placeholder(self, worker: CameraWorkerState, msg: str) -> bytes:
        canvas = np.zeros((360, 640, 3), dtype=np.uint8)
        canvas[:] = (16, 20, 26)
        cv2.putText(canvas, f"AEGIS // {worker.camera_code} ({worker.source_type.upper()})", (24, 52), cv2.FONT_HERSHEY_SIMPLEX, 0.7, (110, 235, 175), 2)
        cv2.putText(canvas, msg[:68], (24, 150), cv2.FONT_HERSHEY_SIMPLEX, 0.52, (140, 190, 255), 1)
        if len(msg) > 68:
            cv2.putText(canvas, msg[68:136], (24, 182), cv2.FONT_HERSHEY_SIMPLEX, 0.52, (140, 190, 255), 1)
        ok, buf = cv2.imencode(".jpg", canvas)
        return buf.tobytes() if ok else b""

    def _run_capture_loop(self, camera_code: str):
        worker = self.workers[camera_code]
        cap = None
        frame_interval = 1.0 / max(1.0, settings.target_fps)
        fps_counter = 0
        fps_timer = time.time()

        while not self._stop_flags.get(camera_code, True):
            loop_start = time.time()

            if worker.source_type == "browser_uplink":
                try:
                    frame = worker.uplink_queue.get(timeout=0.5)
                except queue.Empty:
                    worker.status = "WAITING_UPLINK"
                    worker.error_message = "Waiting for Mobile/Browser camera uplink..."
                    worker.latest_jpeg = self._render_status_placeholder(worker, worker.error_message)
                    worker.frame_seq += 1
                    continue
            else:
                if cap is None or not cap.isOpened():
                    worker.status = "CONNECTING"
                    cap, resolved, err = open_real_capture(worker.source_type, worker.source_uri)
                    if cap is None:
                        worker.status = "OFFLINE"
                        worker.error_message = err
                        worker.latest_jpeg = self._render_status_placeholder(worker, err or "Camera offline")
                        worker.frame_seq += 1
                        time.sleep(2.0)
                        continue
                    worker.source_uri = resolved

                ok, frame = cap.read()
                if not ok or frame is None:
                    if worker.source_type == "video_file":
                        cap.set(cv2.CAP_PROP_POS_FRAMES, 0)
                        continue
                    worker.status = "RECONNECTING"
                    worker.error_message = "Signal lost — reconnecting..."
                    worker.latest_jpeg = self._render_status_placeholder(worker, worker.error_message)
                    worker.frame_seq += 1
                    cap.release()
                    cap = None
                    time.sleep(1.0)
                    continue

            fh, fw = frame.shape[:2]
            if fw > 800 or fh > 500:
                scale = min(800.0 / fw, 450.0 / fh)
                frame = cv2.resize(frame, (int(fw * scale), int(fh * scale)), interpolation=cv2.INTER_AREA)

            worker.status = "ONLINE"
            worker.error_message = None
            now_ts = time.time()

            with worker.state_lock:
                worker.raw_frame = frame
                worker.raw_seq += 1
                tracks_snap = list(worker.latest_track_states)
                ev_snap = list(worker.latest_events) if (now_ts - worker.latest_events_ts) < 2.5 else []

            # Store clean unannotated frame for Ollama Vision AI (no drawn boxes/skeleton blocking faces or hands!)
            ok_clean, buf_clean = cv2.imencode(".jpg", frame, [int(cv2.IMWRITE_JPEG_QUALITY), 88])
            if ok_clean:
                worker.latest_clean_jpeg = buf_clean.tobytes()

            annotated = self._annotate_frame(frame, worker, tracks_snap, ev_snap)
            worker.frame_buffer.append(annotated)

            ok_jpg, buf = cv2.imencode(".jpg", annotated, [int(cv2.IMWRITE_JPEG_QUALITY), 80])
            if ok_jpg:
                worker.latest_jpeg = buf.tobytes()
                worker.frame_seq += 1

            fps_counter += 1
            if (now_ts - fps_timer) >= 1.0:
                worker.current_fps = round(fps_counter / (now_ts - fps_timer), 1)
                fps_counter = 0
                fps_timer = now_ts

            elapsed = time.time() - loop_start
            if elapsed < frame_interval:
                time.sleep(frame_interval - elapsed)

        if cap is not None:
            cap.release()

    def _run_ai_loop(self, camera_code: str):
        worker = self.workers[camera_code]
        tracker = self._trackers[camera_code]
        last_raw_seq = -1
        ai_counter = 0
        ai_timer = time.time()
        prev_gray_small: Optional[np.ndarray] = None
        last_ai_run_ts = 0.0

        while not self._stop_flags.get(camera_code, True):
            with worker.state_lock:
                if worker.raw_frame is None or worker.raw_seq == last_raw_seq:
                    frame = None
                else:
                    frame = worker.raw_frame.copy()
                    last_raw_seq = worker.raw_seq

            if frame is None:
                time.sleep(0.015)
                continue

            now_ts = time.time()

            # Frigate-style motion gating: skip redundant frames if scene is completely static and empty,
            # while still running a full refresh at least once every 1.2s
            if settings.enable_motion_gating and len(worker.active_tracks) == 0 and (now_ts - last_ai_run_ts) < 1.2:
                gray_small = cv2.resize(cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY), (160, 90))
                if prev_gray_small is not None:
                    diff = float(np.mean(cv2.absdiff(gray_small, prev_gray_small)))
                    if diff < 1.5:
                        time.sleep(0.04)
                        continue
                prev_gray_small = gray_small
            else:
                prev_gray_small = cv2.resize(cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY), (160, 90))

            last_ai_run_ts = now_ts
            with self._inference_lock:
                detections, night_active = self.detector.detect(
                    frame, night_vision_enhance=worker.night_vision_enhance
                )
            worker.night_mode = night_active

            tracks = tracker.update(detections, frame.shape[:2], now_ts=now_ts)
            events = self.analyzer.analyze(camera_code, tracks, worker.zones, now_ts=now_ts)

            summary_lines = [describe_track_plain_english(t) for t in tracks]
            live_summary = " ".join(summary_lines) if summary_lines else "Area clear. No person or vehicle in camera view."

            with worker.state_lock:
                worker.latest_track_states = tracks
                if events:
                    worker.latest_events = events
                    worker.latest_events_ts = now_ts
                worker.live_summary_lines = summary_lines
                worker.live_summary = live_summary

            worker.active_tracks = [
                {
                    "global_track_id": t.global_track_id,
                    "local_track_id": t.local_track_id,
                    "object_class": t.object_class,
                    "confidence": round(t.confidence, 2),
                    "posture": t.posture,
                    "head_yaw": t.head_yaw,
                    "movement_dir": t.movement_dir,
                    "behavior_label": t.behavior_label,
                    "has_phone": t.has_phone,
                    "has_phone_object": t.has_phone_object,
                    "hand_near_ear": t.hand_near_ear,
                    "has_bag": t.has_bag,
                    "has_weapon": t.has_weapon,
                    "zone_name": t.zone_name,
                    "dwell_seconds": round(t.dwell_seconds, 1),
                    "speed_norm": round(t.speed_norm, 3),
                    "cameras_visited": t.cameras_visited,
                    "summary": describe_track_plain_english(t),
                }
                for t in tracks
            ]

            if self.on_behavior_callback and self.loop is not None:
                for t in tracks:
                    if t.object_class == "person" and self.analyzer.should_log_behavior(camera_code, t.global_track_id, now_ts):
                        asyncio.run_coroutine_threadsafe(
                            self.on_behavior_callback(
                                {
                                    "camera_code": camera_code,
                                    "global_track_id": t.global_track_id,
                                    "object_class": t.object_class,
                                    "behavior_label": t.behavior_label,
                                    "posture": t.posture,
                                    "speed_norm": round(t.speed_norm, 3),
                                    "dwell_seconds": round(t.dwell_seconds, 1),
                                    "zone_name": t.zone_name,
                                    "has_phone": t.has_phone,
                                    "has_bag": t.has_bag,
                                }
                            ),
                            self.loop,
                        )

            if events and self.loop is not None:
                recent_frames = list(worker.frame_buffer)
                keyframe_bytes = worker.latest_jpeg or b""
                clean_bytes = worker.latest_clean_jpeg or keyframe_bytes
                tracks_snap_ai = list(worker.active_tracks)
                for ev in events:
                    risk = assess_risk(ev)
                    asyncio.run_coroutine_threadsafe(
                        self.on_incident_callback(ev, risk, keyframe_bytes, recent_frames, clean_bytes, tracks_snap_ai),
                        self.loop,
                    )

            ai_counter += 1
            if (now_ts - ai_timer) >= 1.0:
                worker.ai_fps = round(ai_counter / (now_ts - ai_timer), 1)
                ai_counter = 0
                ai_timer = now_ts

    def _annotate_frame(
        self,
        frame: np.ndarray,
        worker: CameraWorkerState,
        tracks: List[TrackState],
        events: List[ActivityEvent],
    ) -> np.ndarray:
        canvas = frame.copy()
        h, w = canvas.shape[:2]

        overlay = canvas.copy()
        for z in worker.zones:
            pts = np.array([[int(px * w), int(py * h)] for px, py in z.get("polygon", [])], dtype=np.int32)
            if len(pts) >= 3:
                sens = z.get("sensitivity", "RESTRICTED")
                color = (0, 60, 235) if sens == "CRITICAL" else (0, 165, 255) if sens == "RESTRICTED" else (210, 180, 40)
                cv2.fillPoly(overlay, [pts], color)
                cv2.polylines(canvas, [pts], True, color, 2)
                lx, ly = int(pts[0][0]) + 6, int(pts[0][1]) + 18
                cv2.putText(canvas, f"{z['name']} [{sens}]", (lx, ly), cv2.FONT_HERSHEY_SIMPLEX, 0.44, color, 1, cv2.LINE_AA)
        canvas = cv2.addWeighted(overlay, 0.14, canvas, 0.86, 0)

        alerted_gids = {e.global_track_id for e in events}

        for trk in tracks:
            x1, y1, x2, y2 = [int(v) for v in trk.bbox_xyxy]
            suspicious_beh = trk.behavior_label in ("PERSON_DOWN", "CROUCHING", "HANDS_RAISED", "ARM_EXTENDED", "SPRINTING", "PACING_ERRATIC")
            is_alert = trk.global_track_id in alerted_gids or trk.zone_sensitivity in ("CRITICAL", "RESTRICTED") or suspicious_beh or trk.has_weapon
            box_color = (0, 55, 255) if is_alert else (60, 230, 110)

            cv2.rectangle(canvas, (x1, y1), (x2, y2), box_color, 2)
            c_len = min(14, max(6, (x2 - x1) // 4))
            for cx_p, cy_p, dx, dy in [(x1, y1, 1, 1), (x2, y1, -1, 1), (x1, y2, 1, -1), (x2, y2, -1, -1)]:
                cv2.line(canvas, (cx_p, cy_p), (cx_p + dx * c_len, cy_p), box_color, 3)
                cv2.line(canvas, (cx_p, cy_p), (cx_p, cy_p + dy * c_len), box_color, 3)

            if trk.object_class == "person" and trk.keypoints is not None:
                kpts = trk.keypoints
                skel_color = (0, 200, 255) if suspicious_beh else (80, 255, 160)
                for a, b in SKELETON_EDGES:
                    if kpts[a][2] > 0.35 and kpts[b][2] > 0.35:
                        pa = (int(kpts[a][0]), int(kpts[a][1]))
                        pb = (int(kpts[b][0]), int(kpts[b][1]))
                        cv2.line(canvas, pa, pb, skel_color, 2)
                for idx_k in range(len(kpts)):
                    if kpts[idx_k][2] > 0.35:
                        cv2.circle(canvas, (int(kpts[idx_k][0]), int(kpts[idx_k][1])), 3, (255, 255, 255), -1)

            pts = list(trk.trajectory)[-20:]
            for i in range(1, len(pts)):
                p1 = (int(pts[i - 1][0] * w), int(pts[i - 1][1] * h))
                p2 = (int(pts[i][0] * w), int(pts[i][1] * h))
                cv2.line(canvas, p1, p2, box_color, 2)

            if trk.object_class == "person":
                label = f"{trk.global_track_id} | {trk.behavior_label}"
                if trk.movement_dir != "STATIONARY":
                    label += f" ({trk.movement_dir.replace('MOVING_', '')})"
                if trk.has_phone:
                    label += " [PHONE]"
            else:
                label = f"{trk.global_track_id} | {trk.object_class.upper()} {trk.confidence:.0%}"

            (tw, th), _ = cv2.getTextSize(label, cv2.FONT_HERSHEY_SIMPLEX, 0.43, 1)
            cv2.rectangle(canvas, (x1, max(0, y1 - th - 10)), (x1 + tw + 8, y1), box_color, -1)
            cv2.putText(canvas, label, (x1 + 4, max(12, y1 - 4)), cv2.FONT_HERSHEY_SIMPLEX, 0.43, (10, 12, 14), 1, cv2.LINE_AA)

        cv2.rectangle(canvas, (0, 0), (w, 26), (10, 14, 18), -1)
        ts_str = time.strftime("%H:%M:%S", time.localtime())
        hud = f"AEGIS // {worker.camera_code} | VID:{worker.current_fps:.0f}fps AI:{worker.ai_fps:.1f}fps | TRK:{len(tracks)} | {ts_str}"
        cv2.putText(canvas, hud, (10, 18), cv2.FONT_HERSHEY_SIMPLEX, 0.43, (110, 235, 175), 1, cv2.LINE_AA)
        if worker.night_mode:
            cv2.putText(canvas, "CLAHE", (w - 60, 18), cv2.FONT_HERSHEY_SIMPLEX, 0.4, (80, 220, 255), 1, cv2.LINE_AA)

        if events:
            cv2.rectangle(canvas, (0, h - 26), (w, h), (15, 15, 180), -1)
            cv2.putText(
                canvas,
                f"ALERT: {events[0].activity_type} ({events[0].global_track_id})",
                (10, h - 8),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.44,
                (255, 255, 255),
                1,
                cv2.LINE_AA,
            )

        return canvas

    def get_latest_jpeg(self, camera_code: str) -> Optional[bytes]:
        w = self.workers.get(camera_code)
        return w.latest_jpeg if w else None

    def get_latest_clean_jpeg(self, camera_code: str) -> Optional[bytes]:
        w = self.workers.get(camera_code)
        return (w.latest_clean_jpeg or w.latest_jpeg) if w else None

    def get_active_tracks(self, camera_code: str) -> List[dict]:
        w = self.workers.get(camera_code)
        return list(w.active_tracks) if w else []

    def get_frame_with_seq(self, camera_code: str) -> Tuple[Optional[bytes], int]:
        w = self.workers.get(camera_code)
        if not w:
            return None, -1
        return w.latest_jpeg, w.frame_seq

    def get_live_summary_lines(self, camera_code: str) -> List[str]:
        w = self.workers.get(camera_code)
        return list(w.live_summary_lines) if w else []

    def get_telemetry_snapshot(self) -> dict:
        cams = {}
        total_tracks = 0
        for code, w in self.workers.items():
            total_tracks += len(w.active_tracks)
            cams[code] = {
                "status": w.status,
                "error_message": w.error_message,
                "current_fps": w.current_fps,
                "ai_fps": w.ai_fps,
                "night_mode": w.night_mode,
                "live_summary": w.live_summary,
                "active_tracks": w.active_tracks,
                "active_track_count": len(w.active_tracks),
            }
        return {
            "cameras": cams,
            "total_active_tracks": total_tracks,
            "recent_transits": self.reid.get_recent_transits(15),
        }


def save_evidence_clip(frames: List[np.ndarray], out_path: Path, fps: float = 12.0) -> Optional[Path]:
    if not frames:
        return None
    h, w = frames[0].shape[:2]
    fourcc = cv2.VideoWriter_fourcc(*"mp4v")
    writer = cv2.VideoWriter(str(out_path), fourcc, fps, (w, h))
    if not writer.isOpened():
        return None
    for f in frames:
        writer.write(f)
    writer.release()
    return out_path
