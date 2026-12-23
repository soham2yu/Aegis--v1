from threading import Lock
from typing import Dict, List, Optional
import cv2
import numpy as np


class ActivityHeatmapEngine:
    """
    Lightweight real-time spatial activity density accumulator per camera.
    Tracks where people, vehicles, and suspicious events concentrate over time
    and renders a smooth thermal overlay directly onto the live camera snapshot.
    """

    def __init__(self, grid_w: int = 80, grid_h: int = 45):
        self.grid_w = grid_w
        self.grid_h = grid_h
        self._lock = Lock()
        self._grids: Dict[str, np.ndarray] = {}
        self._samples: Dict[str, int] = {}

    def record_tracks(self, camera_code: str, tracks: List[object], weight: float = 1.0):
        if not tracks:
            return
        with self._lock:
            grid = self._grids.get(camera_code)
            if grid is None:
                grid = np.zeros((self.grid_h, self.grid_w), dtype=np.float32)
                self._grids[camera_code] = grid
            # Very gentle decay keeps recent hotspots bright while preserving history
            grid *= 0.9985
            for trk in tracks:
                cx, cy = getattr(trk, "center_norm", (0.5, 0.5))
                gx = max(0, min(self.grid_w - 1, int(cx * self.grid_w)))
                gy = max(0, min(self.grid_h - 1, int(cy * self.grid_h)))
                beh = getattr(trk, "behavior_label", "STANDING")
                boost = 2.5 if beh in ("CROUCHING", "PERSON_DOWN", "SPRINTING", "RECON_SCANNING") else weight
                cv2.circle(grid, (gx, gy), 3, float(boost), -1)
            self._samples[camera_code] = self._samples.get(camera_code, 0) + 1

    def reset(self, camera_code: str):
        with self._lock:
            self._grids.pop(camera_code, None)
            self._samples.pop(camera_code, None)

    def render_overlay_jpeg(self, camera_code: str, clean_jpeg: Optional[bytes]) -> Optional[bytes]:
        if clean_jpeg:
            arr = np.frombuffer(clean_jpeg, dtype=np.uint8)
            base = cv2.imdecode(arr, cv2.IMREAD_COLOR)
        else:
            base = None
        if base is None:
            base = np.full((360, 640, 3), (12, 16, 24), dtype=np.uint8)

        h, w = base.shape[:2]
        with self._lock:
            grid = self._grids.get(camera_code)
            samples = self._samples.get(camera_code, 0)
            grid_copy = grid.copy() if grid is not None else None

        if grid_copy is not None and grid_copy.max() > 0.05:
            norm = np.clip((grid_copy / max(1e-4, float(grid_copy.max()))) * 255.0, 0, 255).astype(np.uint8)
            resized = cv2.resize(norm, (w, h), interpolation=cv2.INTER_CUBIC)
            blurred = cv2.GaussianBlur(resized, (31, 31), 0)
            color_map = cv2.applyColorMap(blurred, cv2.COLORMAP_JET)
            mask = (blurred > 18).astype(np.float32)[:, :, None] * 0.55
            out = (base.astype(np.float32) * (1.0 - mask) + color_map.astype(np.float32) * mask).astype(np.uint8)
        else:
            out = base.copy()
            cv2.putText(out, "Collecting activity samples...", (20, h // 2), cv2.FONT_HERSHEY_SIMPLEX, 0.7, (160, 220, 255), 2, cv2.LINE_AA)

        cv2.rectangle(out, (0, 0), (w, 28), (10, 14, 18), -1)
        cv2.putText(
            out,
            f"AEGIS HEATMAP // {camera_code} | Samples: {samples} | Blue=Low  Red=Hotspot",
            (10, 19),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.44,
            (110, 235, 175),
            1,
            cv2.LINE_AA,
        )
        ok, buf = cv2.imencode(".jpg", out, [int(cv2.IMWRITE_JPEG_QUALITY), 85])
        return buf.tobytes() if ok else None


global_heatmap_engine = ActivityHeatmapEngine()
