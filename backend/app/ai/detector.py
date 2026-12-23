import logging
import math
from pathlib import Path
from dataclasses import dataclass
from typing import List, Optional, Tuple
import cv2
import numpy as np

from app.config import BASE_DIR, settings

logger = logging.getLogger("aegis.ai.detector")

MILITARY_TARGET_CLASSES = {
    0: "person",
    1: "bicycle",
    2: "car",
    3: "motorcycle",
    5: "bus",
    7: "truck",
    24: "backpack",
    26: "handbag",
    28: "suitcase",
    43: "knife",
    67: "cell phone",
}

UNATTENDED_CANDIDATE_CLASSES = {"backpack", "handbag", "suitcase"}
VEHICLE_CLASSES = {"bicycle", "car", "motorcycle", "bus", "truck"}

SKELETON_EDGES = [
    (5, 6), (5, 7), (7, 9), (6, 8), (8, 10),
    (5, 11), (6, 12), (11, 12),
    (11, 13), (13, 15), (12, 14), (14, 16),
    (0, 5), (0, 6), (0, 1), (0, 2),
]


@dataclass
class Detection:
    bbox_xyxy: Tuple[float, float, float, float]
    bbox_ltwh: Tuple[float, float, float, float]
    confidence: float
    class_id: int
    class_name: str
    embedding: np.ndarray
    keypoints: Optional[np.ndarray] = None  # shape (17, 3) -> x, y, conf
    posture: str = "UPRIGHT"
    head_yaw: str = "FORWARD"
    hand_near_ear: bool = False


def classify_pose_posture(
    kpts: np.ndarray,
    bbox_xyxy: Tuple[float, float, float, float],
    baseline_shoulder_y: Optional[float] = None,
    frame_h: int = 540,
) -> Tuple[str, str, bool]:
    """
    Research-backed kinematic pose & upper-body classifier for both full-body CCTV
    and close-up laptop/phone webcams.
    Returns (posture, head_yaw, hand_near_ear).
    """
    x1, y1, x2, y2 = bbox_xyxy
    bw = max(1.0, x2 - x1)
    bh = max(1.0, y2 - y1)

    def valid(idx: int, min_c: float = 0.35) -> bool:
        return kpts[idx][2] >= min_c and (kpts[idx][0] > 0 or kpts[idx][1] > 0)

    head_yaw = "FORWARD"
    if valid(0) and valid(5) and valid(6):
        sh_mid_x = (kpts[5][0] + kpts[6][0]) * 0.5
        sh_span = max(12.0, abs(kpts[5][0] - kpts[6][0]))
        nose_offset = (kpts[0][0] - sh_mid_x) / sh_span
        if nose_offset > 0.22:
            head_yaw = "LOOKING_LEFT"
        elif nose_offset < -0.22:
            head_yaw = "LOOKING_RIGHT"

    has_shoulders = valid(5) and valid(6)
    has_hips = valid(11) and valid(12)
    shoulder_span = max(16.0, abs(kpts[5][0] - kpts[6][0])) if has_shoulders else bw * 0.45

    # Hand-to-ear / face proximity (phone call or adjusting headgear/earpiece)
    hand_near_ear = False
    ear_pts = [kpts[i][:2] for i in (0, 3, 4) if valid(i, 0.30)]
    if ear_pts:
        for w_idx in (9, 10):
            if valid(w_idx, 0.35):
                wx, wy = kpts[w_idx][:2]
                min_d = min(math.hypot(wx - ex, wy - ey) for ex, ey in ear_pts)
                if min_d < 0.42 * shoulder_span:
                    hand_near_ear = True
                    break

    # 1. Fallen / Person Down (require visible torso angle or full-body horizontal box; never trigger on cropped webcam head+shoulders)
    if has_shoulders and has_hips:
        sh_mid = ((kpts[5][0] + kpts[6][0]) * 0.5, (kpts[5][1] + kpts[6][1]) * 0.5)
        hp_mid = ((kpts[11][0] + kpts[12][0]) * 0.5, (kpts[11][1] + kpts[12][1]) * 0.5)
        dx = abs(sh_mid[0] - hp_mid[0])
        dy = abs(sh_mid[1] - hp_mid[1])
        torso_angle_deg = math.degrees(math.atan2(dy, max(1.0, dx)))
        if torso_angle_deg < 32.0 and (bw / bh) > 1.18:
            return "PERSON_DOWN", head_yaw, hand_near_ear
    elif (valid(13) or valid(14) or valid(15) or valid(16)) and (bw / bh) > 1.65:
        # Only fall back to aspect ratio when lower body keypoints are actually visible
        return "PERSON_DOWN", head_yaw, hand_near_ear

    # 2. Wrists raised above shoulders / nose (surrender / signaling / waving)
    l_sh_y = kpts[5][1] if valid(5) else None
    r_sh_y = kpts[6][1] if valid(6) else None
    l_wr_ok = valid(9, 0.34)
    r_wr_ok = valid(10, 0.34)

    ref_y_l = l_sh_y if l_sh_y is not None else (kpts[0][1] + 0.15 * bh if valid(0) else None)
    ref_y_r = r_sh_y if r_sh_y is not None else (kpts[0][1] + 0.15 * bh if valid(0) else None)

    raised_left = bool(l_wr_ok and ref_y_l is not None and kpts[9][1] < ref_y_l - 0.04 * bh)
    raised_right = bool(r_wr_ok and ref_y_r is not None and kpts[10][1] < ref_y_r - 0.04 * bh)

    if raised_left and raised_right:
        return "HANDS_RAISED", head_yaw, hand_near_ear

    ext_left = bool(l_wr_ok and valid(5) and abs(kpts[9][0] - kpts[5][0]) > 1.35 * shoulder_span)
    ext_right = bool(r_wr_ok and valid(6) and abs(kpts[10][0] - kpts[6][0]) > 1.35 * shoulder_span)
    if (raised_left or raised_right) and not hand_near_ear:
        return "HAND_RAISED", head_yaw, hand_near_ear
    if ext_left or ext_right:
        return "ARM_EXTENDED", head_yaw, hand_near_ear

    # 3. Crouching / Ducking
    if has_shoulders and has_hips and (valid(15) or valid(16)):
        sh_y = (kpts[5][1] + kpts[6][1]) * 0.5
        hp_y = (kpts[11][1] + kpts[12][1]) * 0.5
        ank_ys = [kpts[i][1] for i in (15, 16) if valid(i)]
        ank_y = sum(ank_ys) / len(ank_ys)
        torso_h = max(8.0, hp_y - sh_y)
        leg_h = max(1.0, ank_y - hp_y)
        if leg_h / torso_h < 0.75:
            return "CROUCHING", head_yaw, hand_near_ear
    elif has_shoulders and baseline_shoulder_y is not None and frame_h > 0:
        cur_sh_y = ((kpts[5][1] + kpts[6][1]) * 0.5) / float(frame_h)
        if (cur_sh_y - baseline_shoulder_y) > 0.16:
            return "CROUCHING", head_yaw, hand_near_ear

    # 4. Leaning forward / peering closely
    if valid(0) and has_shoulders:
        sh_y = (kpts[5][1] + kpts[6][1]) * 0.5
        if (sh_y - kpts[0][1]) < 0.20 * shoulder_span:
            return "LEANING_LOW", head_yaw, hand_near_ear

    return "UPRIGHT", head_yaw, hand_near_ear


def extract_appearance_embedding(frame: np.ndarray, bbox_xyxy: Tuple[float, float, float, float]) -> np.ndarray:
    h_img, w_img = frame.shape[:2]
    x1, y1, x2, y2 = [int(round(v)) for v in bbox_xyxy]
    x1 = max(0, min(w_img - 1, x1))
    x2 = max(x1 + 2, min(w_img, x2))
    y1 = max(0, min(h_img - 1, y1))
    y2 = max(y1 + 2, min(h_img, y2))

    crop = frame[y1:y2, x1:x2]
    if crop.size == 0:
        return np.zeros(132, dtype=np.float32)

    resized = cv2.resize(crop, (48, 96), interpolation=cv2.INTER_AREA)
    hsv = cv2.cvtColor(resized, cv2.COLOR_BGR2HSV)

    parts = [hsv[0:32, :], hsv[32:64, :], hsv[64:96, :]]
    feats: List[np.ndarray] = []
    for part in parts:
        h_hist = cv2.calcHist([part], [0], None, [16], [0, 180]).flatten()
        s_hist = cv2.calcHist([part], [1], None, [12], [0, 256]).flatten()
        v_hist = cv2.calcHist([part], [2], None, [12], [0, 256]).flatten()
        for hist in (h_hist, s_hist, v_hist):
            norm = hist.sum() + 1e-6
            feats.append(hist / norm)

    gray = cv2.cvtColor(resized, cv2.COLOR_BGR2GRAY)
    gx = cv2.Sobel(gray, cv2.CV_32F, 1, 0, ksize=3)
    gy = cv2.Sobel(gray, cv2.CV_32F, 0, 1, ksize=3)
    mag = np.sqrt(gx * gx + gy * gy)
    aspect = float(x2 - x1) / max(1.0, float(y2 - y1))
    geom = np.array(
        [
            aspect,
            float(gray.mean()) / 255.0,
            float(gray.std()) / 128.0,
            float(mag.mean()) / 255.0,
            float(mag[0:32, :].mean()) / 255.0,
            float(mag[32:64, :].mean()) / 255.0,
            float(mag[64:96, :].mean()) / 255.0,
            float(hsv[:, :, 0].mean()) / 180.0,
            float(hsv[:, :, 1].mean()) / 255.0,
            float(hsv[:, :, 2].mean()) / 255.0,
            float(x2 - x1) / max(1.0, float(w_img)),
            float(y2 - y1) / max(1.0, float(h_img)),
        ],
        dtype=np.float32,
    )
    feats.append(geom)

    vec = np.concatenate(feats).astype(np.float32)
    norm = float(np.linalg.norm(vec))
    if norm > 1e-6:
        vec /= norm
    return vec


def enhance_low_light(frame: np.ndarray, force: bool = False) -> Tuple[np.ndarray, bool]:
    gray_mean = float(cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY).mean())
    is_low_light = gray_mean < 72.0
    if not (is_low_light or (force and gray_mean < 98.0)):
        return frame, False

    lab = cv2.cvtColor(frame, cv2.COLOR_BGR2LAB)
    l_chan, a_chan, b_chan = cv2.split(lab)
    clahe = cv2.createCLAHE(clipLimit=2.2, tileGridSize=(8, 8))
    l_enhanced = clahe.apply(l_chan)
    merged = cv2.merge((l_enhanced, a_chan, b_chan))
    return cv2.cvtColor(merged, cv2.COLOR_LAB2BGR), is_low_light


class YoloDetector:
    """
    High-accuracy YOLO11m Object + YOLO11s-Pose detector with automatic
    Intel Iris Xe OpenVINO GPU acceleration (FP16) and PyTorch CPU fallback.
    """

    def __init__(self, model_name: Optional[str] = None, pose_model_name: Optional[str] = None):
        self.model_name = model_name or settings.yolo_model
        self.pose_model_name = pose_model_name or settings.yolo_pose_model
        self._model = None
        self._pose_model = None
        self._device = "cpu"
        self._accelerator = "PyTorch CPU"
        self._load_error: Optional[str] = None
        self._load_models()

    def _has_openvino_gpu(self) -> bool:
        if not settings.use_openvino_gpu:
            return False
        try:
            import openvino as ov
            devs = ov.Core().available_devices
            return "GPU" in devs
        except Exception:
            return False

    def _load_or_export_openvino(self, pt_name: str, task: str, imgsz: int):
        from ultralytics import YOLO

        stem = Path(pt_name).stem
        ov_dir = BASE_DIR / f"{stem}_openvino_model"
        if not ov_dir.exists():
            pt_path = BASE_DIR / pt_name
            src = str(pt_path) if pt_path.exists() else pt_name
            base_m = YOLO(src)
            exported = base_m.export(format="openvino", imgsz=imgsz, half=True)
            ov_dir = Path(exported)
        return YOLO(str(ov_dir), task=task)

    def _load_models(self):
        try:
            from ultralytics import YOLO

            use_xpu = self._has_openvino_gpu()
            dummy = np.zeros((480, 480, 3), dtype=np.uint8)

            if use_xpu:
                try:
                    logger.info("Loading %s on Intel Iris Xe GPU (OpenVINO FP16)...", self.model_name)
                    self._model = self._load_or_export_openvino(self.model_name, "detect", settings.yolo_imgsz)
                    self._model.predict(dummy, imgsz=settings.yolo_imgsz, device="xpu", verbose=False)

                    if settings.enable_pose_behavior:
                        logger.info("Loading %s on Intel Iris Xe GPU (OpenVINO FP16)...", self.pose_model_name)
                        self._pose_model = self._load_or_export_openvino(self.pose_model_name, "pose", settings.yolo_pose_imgsz)
                        self._pose_model.predict(dummy, imgsz=settings.yolo_pose_imgsz, device="xpu", verbose=False)

                    self._device = "xpu"
                    self._accelerator = "Intel Iris Xe GPU (OpenVINO FP16)"
                    logger.info("Accelerated YOLO11 + Pose models ready on %s.", self._accelerator)
                    return
                except Exception as gpu_exc:
                    logger.warning("OpenVINO GPU initialization failed (%s); falling back to PyTorch CPU.", gpu_exc)

            logger.info("Loading object model %s on PyTorch CPU...", self.model_name)
            self._model = YOLO(self.model_name)
            self._model.predict(dummy, verbose=False, imgsz=320)

            if settings.enable_pose_behavior:
                logger.info("Loading pose model %s on PyTorch CPU...", self.pose_model_name)
                self._pose_model = YOLO(self.pose_model_name)
                self._pose_model.predict(dummy, verbose=False, imgsz=320)

            self._device = "cpu"
            self._accelerator = "PyTorch CPU"
        except Exception as exc:
            self._load_error = str(exc)
            logger.exception("Failed to load YOLO models: %s", exc)

    @property
    def is_ready(self) -> bool:
        return self._model is not None

    @property
    def pose_ready(self) -> bool:
        return self._pose_model is not None

    @property
    def accelerator(self) -> str:
        return self._accelerator

    @property
    def load_error(self) -> Optional[str]:
        return self._load_error

    def detect(
        self,
        frame: np.ndarray,
        night_vision_enhance: bool = True,
        conf_threshold: Optional[float] = None,
    ) -> Tuple[List[Detection], bool]:
        if self._model is None:
            return [], False

        h_img, w_img = frame.shape[:2]
        proc_frame, night_active = enhance_low_light(frame, force=night_vision_enhance)
        conf = conf_threshold if conf_threshold is not None else settings.yolo_confidence

        pred_kwargs = {
            "conf": conf,
            "iou": settings.yolo_iou,
            "imgsz": settings.yolo_imgsz,
            "classes": list(MILITARY_TARGET_CLASSES.keys()),
            "verbose": False,
        }
        if self._device == "xpu":
            pred_kwargs["device"] = "xpu"

        results = self._model.predict(proc_frame, **pred_kwargs)

        detections: List[Detection] = []
        if not results:
            return detections, night_active

        boxes = results[0].boxes
        if boxes is None or len(boxes) == 0:
            return detections, night_active

        xyxy_arr = boxes.xyxy.cpu().numpy()
        conf_arr = boxes.conf.cpu().numpy()
        cls_arr = boxes.cls.cpu().numpy().astype(int)

        has_person = any(int(c) == 0 for c in cls_arr)

        pose_entries: List[Tuple[Tuple[float, float, float, float], np.ndarray]] = []
        if has_person and self._pose_model is not None:
            pose_kwargs = {
                "conf": max(0.32, conf - 0.04),
                "imgsz": settings.yolo_pose_imgsz,
                "verbose": False,
            }
            if self._device == "xpu":
                pose_kwargs["device"] = "xpu"
            p_res = self._pose_model.predict(proc_frame, **pose_kwargs)
            if p_res and p_res[0].keypoints is not None and p_res[0].boxes is not None:
                p_boxes = p_res[0].boxes.xyxy.cpu().numpy()
                kpts_xy = p_res[0].keypoints.xy.cpu().numpy()
                kpts_cf = (
                    p_res[0].keypoints.conf.cpu().numpy()
                    if p_res[0].keypoints.conf is not None
                    else np.ones(kpts_xy.shape[:2], dtype=np.float32)
                )
                for pb, xy, cf in zip(p_boxes, kpts_xy, kpts_cf):
                    full_kpt = np.concatenate([xy, cf[:, None]], axis=1)
                    pose_entries.append(((float(pb[0]), float(pb[1]), float(pb[2]), float(pb[3])), full_kpt))

        for xyxy, score, cls_id in zip(xyxy_arr, conf_arr, cls_arr):
            if cls_id not in MILITARY_TARGET_CLASSES:
                continue
            x1, y1, x2, y2 = [float(v) for v in xyxy]
            w = max(1.0, x2 - x1)
            h = max(1.0, y2 - y1)
            emb = extract_appearance_embedding(proc_frame, (x1, y1, x2, y2))

            matched_kpt = None
            posture = "UPRIGHT"
            head_yaw = "FORWARD"
            hand_near_ear = False
            if cls_id == 0 and pose_entries:
                cx_d, cy_d = (x1 + x2) * 0.5, (y1 + y2) * 0.5
                best_d = 1e9
                for pb, kpt in pose_entries:
                    cx_p, cy_p = (pb[0] + pb[2]) * 0.5, (pb[1] + pb[3]) * 0.5
                    dist = (cx_d - cx_p) ** 2 + (cy_d - cy_p) ** 2
                    if dist < best_d:
                        best_d = dist
                        matched_kpt = kpt
                if matched_kpt is not None and best_d < (max(w, h) * 0.75) ** 2:
                    posture, head_yaw, hand_near_ear = classify_pose_posture(
                        matched_kpt, (x1, y1, x2, y2), frame_h=h_img
                    )
                else:
                    matched_kpt = None

            detections.append(
                Detection(
                    bbox_xyxy=(x1, y1, x2, y2),
                    bbox_ltwh=(x1, y1, w, h),
                    confidence=float(score),
                    class_id=int(cls_id),
                    class_name=MILITARY_TARGET_CLASSES[int(cls_id)],
                    embedding=emb,
                    keypoints=matched_kpt,
                    posture=posture,
                    head_yaw=head_yaw,
                    hand_near_ear=hand_near_ear,
                )
            )

        return detections, night_active
