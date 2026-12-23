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
    34: "baseball bat",
    43: "knife",
    67: "cell phone",
    76: "scissors",
}

UNATTENDED_CANDIDATE_CLASSES = {"backpack", "handbag", "suitcase"}
VEHICLE_CLASSES = {"bicycle", "car", "motorcycle", "bus", "truck"}
WEAPON_CLASSES = {"knife", "scissors", "baseball bat"}

# Stricter per-class confidence thresholds cut false alarms on small/ambiguous threat classes
CLASS_MIN_CONF = {
    "knife": 0.48,
    "scissors": 0.50,
    "baseball bat": 0.48,
    "cell phone": 0.42,
}

SKELETON_EDGES = [
    (5, 6), (5, 7), (7, 9), (6, 8), (8, 10),
    (5, 11), (6, 12), (11, 12),
    (11, 13), (13, 15), (12, 14), (14, 16),
    (0, 5), (0, 6), (0, 1), (0, 2),
]


def box_iou(box_a: Tuple[float, float, float, float], box_b: Tuple[float, float, float, float]) -> float:
    ax1, ay1, ax2, ay2 = box_a
    bx1, by1, bx2, by2 = box_b
    ix1, iy1 = max(ax1, bx1), max(ay1, by1)
    ix2, iy2 = min(ax2, bx2), min(ay2, by2)
    iw, ih = max(0.0, ix2 - ix1), max(0.0, iy2 - iy1)
    inter = iw * ih
    if inter <= 0.0:
        return 0.0
    area_a = max(1.0, (ax2 - ax1) * (ay2 - ay1))
    area_b = max(1.0, (bx2 - bx1) * (by2 - by1))
    return inter / max(1.0, area_a + area_b - inter)


def _joint_angle_deg(a: np.ndarray, b: np.ndarray, c: np.ndarray) -> float:
    """Interior angle at vertex b in degrees."""
    v1 = (float(a[0] - b[0]), float(a[1] - b[1]))
    v2 = (float(c[0] - b[0]), float(c[1] - b[1]))
    n1 = math.hypot(*v1)
    n2 = math.hypot(*v2)
    if n1 < 1e-3 or n2 < 1e-3:
        return 180.0
    cos_ang = max(-1.0, min(1.0, (v1[0] * v2[0] + v1[1] * v2[1]) / (n1 * n2)))
    return math.degrees(math.acos(cos_ang))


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
    front_recording_stance: bool = False
    wrist_near_waist: bool = False
    torso_angle_deg: float = 90.0
    knee_angle_deg: float = 180.0


def analyze_pose_details(
    kpts: np.ndarray,
    bbox_xyxy: Tuple[float, float, float, float],
    baseline_shoulder_y: Optional[float] = None,
    frame_h: int = 540,
) -> dict:
    """
    Enhanced kinematic pose & upper-body classifier for full-body CCTV and close-up webcams.
    Computes posture, head yaw, hand-near-ear, front filming stance, torso & knee angles.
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

    torso_angle_deg = 90.0
    if has_shoulders and has_hips:
        sh_mid = ((kpts[5][0] + kpts[6][0]) * 0.5, (kpts[5][1] + kpts[6][1]) * 0.5)
        hp_mid = ((kpts[11][0] + kpts[12][0]) * 0.5, (kpts[11][1] + kpts[12][1]) * 0.5)
        dx = abs(sh_mid[0] - hp_mid[0])
        dy = abs(sh_mid[1] - hp_mid[1])
        torso_angle_deg = math.degrees(math.atan2(dy, max(1.0, dx)))

    knee_angles: List[float] = []
    for hip_i, knee_i, ank_i in ((11, 13, 15), (12, 14, 16)):
        if valid(hip_i) and valid(knee_i) and valid(ank_i):
            knee_angles.append(_joint_angle_deg(kpts[hip_i][:2], kpts[knee_i][:2], kpts[ank_i][:2]))
    knee_angle_deg = min(knee_angles) if knee_angles else 180.0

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

    # Front filming / holding device stance: wrists near chest/eye level inside shoulder corridor
    front_recording_stance = False
    if has_shoulders:
        sh_mid_x = (kpts[5][0] + kpts[6][0]) * 0.5
        sh_y = (kpts[5][1] + kpts[6][1]) * 0.5
        nose_y = kpts[0][1] if valid(0) else sh_y - 0.5 * shoulder_span
        wrists_front = []
        for w_idx in (9, 10):
            if valid(w_idx, 0.35):
                wx, wy = kpts[w_idx][:2]
                in_height_band = (nose_y - 0.25 * shoulder_span) <= wy <= (sh_y + 0.85 * shoulder_span)
                in_width_band = abs(wx - sh_mid_x) <= 0.72 * shoulder_span
                if in_height_band and in_width_band:
                    wrists_front.append((wx, wy))
        if len(wrists_front) >= 2:
            if math.hypot(wrists_front[0][0] - wrists_front[1][0], wrists_front[0][1] - wrists_front[1][1]) < 0.85 * shoulder_span:
                front_recording_stance = True
        elif len(wrists_front) == 1 and not hand_near_ear:
            wy = wrists_front[0][1]
            if (nose_y - 0.1 * shoulder_span) <= wy <= (sh_y + 0.25 * shoulder_span):
                front_recording_stance = True

    # Wrist near waist / hip / pocket (concealment / pickpocket / drawing item cue)
    wrist_near_waist = False
    if has_hips:
        hp_mid_x = (kpts[11][0] + kpts[12][0]) * 0.5
        hp_y = (kpts[11][1] + kpts[12][1]) * 0.5
        hp_span = max(16.0, abs(kpts[11][0] - kpts[12][0]))
        for w_idx in (9, 10):
            if valid(w_idx, 0.35):
                wx, wy = kpts[w_idx][:2]
                if abs(wx - hp_mid_x) <= 0.80 * hp_span and abs(wy - hp_y) <= 0.55 * max(20.0, shoulder_span):
                    wrist_near_waist = True
                    break

    posture = "UPRIGHT"
    # 1. Fallen / Person Down (never trigger on cropped webcam head+shoulders)
    if has_shoulders and has_hips and torso_angle_deg < 32.0 and (bw / bh) > 1.18:
        posture = "PERSON_DOWN"
    elif not (has_shoulders and has_hips) and (valid(13) or valid(14) or valid(15) or valid(16)) and (bw / bh) > 1.65:
        posture = "PERSON_DOWN"
    else:
        # 2. Wrists genuinely raised well above shoulders / head (prevents false alarms from resting hands/elbows on webcam!)
        l_sh_y = kpts[5][1] if valid(5) else None
        r_sh_y = kpts[6][1] if valid(6) else None
        nose_y_ref = kpts[0][1] if valid(0) else None
        l_wr_ok = valid(9, 0.42)
        r_wr_ok = valid(10, 0.42)

        # Require wrists substantially above shoulders (at least 0.22 * shoulder_span),
        # ignoring resting-near-face/chin poses.
        ref_y_l = l_sh_y if l_sh_y is not None else (nose_y_ref + 0.15 * bh if nose_y_ref is not None else None)
        ref_y_r = r_sh_y if r_sh_y is not None else (nose_y_ref + 0.15 * bh if nose_y_ref is not None else None)
        min_raise = max(0.08 * bh, 0.22 * shoulder_span)

        raised_left = bool(l_wr_ok and ref_y_l is not None and kpts[9][1] < ref_y_l - min_raise)
        raised_right = bool(r_wr_ok and ref_y_r is not None and kpts[10][1] < ref_y_r - min_raise)

        ext_left = bool(l_wr_ok and valid(5) and abs(kpts[9][0] - kpts[5][0]) > 1.55 * shoulder_span)
        ext_right = bool(r_wr_ok and valid(6) and abs(kpts[10][0] - kpts[6][0]) > 1.55 * shoulder_span)

        # Both hands genuinely raised above shoulders/head (and not resting near ears/chin)
        if raised_left and raised_right and not (hand_near_ear and nose_y_ref is not None and max(kpts[9][1], kpts[10][1]) > nose_y_ref - 0.05 * shoulder_span):
            posture = "HANDS_RAISED"
        elif (raised_left or raised_right) and not hand_near_ear and (
            (l_wr_ok and nose_y_ref is not None and kpts[9][1] < nose_y_ref - 0.04 * shoulder_span)
            or (r_wr_ok and nose_y_ref is not None and kpts[10][1] < nose_y_ref - 0.04 * shoulder_span)
        ):
            posture = "HAND_RAISED"
        elif ext_left or ext_right:
            posture = "ARM_EXTENDED"
        # 3. Crouching / Ducking (knee angle OR leg/torso compression OR baseline shoulder drop)
        elif has_shoulders and has_hips and (valid(15) or valid(16)):
            sh_y = (kpts[5][1] + kpts[6][1]) * 0.5
            hp_y = (kpts[11][1] + kpts[12][1]) * 0.5
            ank_ys = [kpts[i][1] for i in (15, 16) if valid(i)]
            ank_y = sum(ank_ys) / len(ank_ys)
            torso_h = max(8.0, hp_y - sh_y)
            leg_h = max(1.0, ank_y - hp_y)
            if (leg_h / torso_h < 0.75) or (knee_angles and knee_angle_deg < 118.0 and (leg_h / torso_h) < 1.05):
                posture = "CROUCHING"
        elif has_shoulders and baseline_shoulder_y is not None and frame_h > 0:
            cur_sh_y = ((kpts[5][1] + kpts[6][1]) * 0.5) / float(frame_h)
            if (cur_sh_y - baseline_shoulder_y) > 0.16:
                posture = "CROUCHING"
        # 4. Leaning forward / peering closely
        elif valid(0) and has_shoulders:
            sh_y = (kpts[5][1] + kpts[6][1]) * 0.5
            if (sh_y - kpts[0][1]) < 0.20 * shoulder_span:
                posture = "LEANING_LOW"

    return {
        "posture": posture,
        "head_yaw": head_yaw,
        "hand_near_ear": hand_near_ear,
        "front_recording_stance": front_recording_stance,
        "wrist_near_waist": wrist_near_waist,
        "torso_angle_deg": round(torso_angle_deg, 1),
        "knee_angle_deg": round(knee_angle_deg, 1),
    }


def classify_pose_posture(
    kpts: np.ndarray,
    bbox_xyxy: Tuple[float, float, float, float],
    baseline_shoulder_y: Optional[float] = None,
    frame_h: int = 540,
) -> Tuple[str, str, bool]:
    """
    Backwards-compatible wrapper returning (posture, head_yaw, hand_near_ear).
    """
    info = analyze_pose_details(kpts, bbox_xyxy, baseline_shoulder_y, frame_h)
    return info["posture"], info["head_yaw"], info["hand_near_ear"]


def extract_appearance_embedding(frame: np.ndarray, bbox_xyxy: Tuple[float, float, float, float]) -> np.ndarray:
    h_img, w_img = frame.shape[:2]
    x1, y1, x2, y2 = [int(round(v)) for v in bbox_xyxy]
    x1 = max(0, min(w_img - 1, x1))
    x2 = max(x1 + 2, min(w_img, x2))
    y1 = max(0, min(h_img - 1, y1))
    y2 = max(y1 + 2, min(h_img, y2))

    crop = frame[y1:y2, x1:x2]
    if crop.size == 0:
        return np.zeros(204, dtype=np.float32)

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

    # Lighting-robust LAB chroma histograms (a*, b* channels resist shadows & warm/cool shifts)
    lab = cv2.cvtColor(resized, cv2.COLOR_BGR2LAB)
    for part_lab in (lab[0:32, :], lab[32:64, :], lab[64:96, :]):
        a_hist = cv2.calcHist([part_lab], [1], None, [10], [0, 256]).flatten()
        b_hist = cv2.calcHist([part_lab], [2], None, [10], [0, 256]).flatten()
        for hist in (a_hist, b_hist):
            feats.append(hist / (hist.sum() + 1e-6))

    gray = cv2.cvtColor(resized, cv2.COLOR_BGR2GRAY)
    gx = cv2.Sobel(gray, cv2.CV_32F, 1, 0, ksize=3)
    gy = cv2.Sobel(gray, cv2.CV_32F, 0, 1, ksize=3)
    mag = np.sqrt(gx * gx + gy * gy)
    ang = (np.degrees(np.arctan2(gy, gx)) + 180.0) % 180.0
    # 12-bin weighted edge orientation histogram (HOG-style silhouette descriptor)
    ori_hist, _ = np.histogram(ang, bins=12, range=(0.0, 180.0), weights=mag)
    feats.append((ori_hist.astype(np.float32)) / (ori_hist.sum() + 1e-6))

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
    gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
    gray_mean = float(gray.mean())
    gray_std = float(gray.std())
    is_low_light = gray_mean < 72.0
    is_low_contrast = gray_std < 28.0 and gray_mean < 160.0
    if not (is_low_light or is_low_contrast or (force and gray_mean < 98.0)):
        return frame, False

    lab = cv2.cvtColor(frame, cv2.COLOR_BGR2LAB)
    l_chan, a_chan, b_chan = cv2.split(lab)
    clip = 2.6 if gray_mean < 48.0 else 2.0
    clahe = cv2.createCLAHE(clipLimit=clip, tileGridSize=(8, 8))
    l_enhanced = clahe.apply(l_chan)
    merged = cv2.merge((l_enhanced, a_chan, b_chan))
    return cv2.cvtColor(merged, cv2.COLOR_LAB2BGR), (is_low_light or is_low_contrast)


class YoloDetector:
    """
    High-accuracy YOLO11m Object + YOLO11s-Pose detector with automatic
    NVIDIA CUDA FP16 -> OpenVINO GPU FP16 -> PyTorch CPU acceleration.
    """

    def __init__(self, model_name: Optional[str] = None, pose_model_name: Optional[str] = None):
        self.model_name = model_name or settings.yolo_model
        self.pose_model_name = pose_model_name or settings.yolo_pose_model
        self._model = None
        self._pose_model = None
        self._device = "cpu"
        self._use_half = False
        self._accelerator = "PyTorch CPU"
        self._load_error: Optional[str] = None
        self._load_models()

    def _has_cuda(self) -> bool:
        if not settings.use_cuda:
            return False
        try:
            import torch
            return bool(torch.cuda.is_available())
        except Exception:
            return False

    def _has_openvino_gpu(self) -> Optional[str]:
        if not settings.use_openvino_gpu:
            return None
        try:
            import openvino as ov
            devs = ov.Core().available_devices
            for d in devs:
                if d == "GPU" or d.startswith("GPU."):
                    return d
            return None
        except Exception:
            return None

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

            dummy = np.zeros((480, 480, 3), dtype=np.uint8)

            # Priority 1: NVIDIA CUDA FP16 (fastest & highest resolution on RTX GPUs)
            if self._has_cuda():
                try:
                    import torch
                    gpu_name = torch.cuda.get_device_name(0)
                    logger.info("Loading %s on %s (CUDA FP16)...", self.model_name, gpu_name)
                    self._model = YOLO(self.model_name)
                    self._model.predict(dummy, imgsz=settings.yolo_imgsz, device="cuda:0", half=True, verbose=False)

                    if settings.enable_pose_behavior:
                        logger.info("Loading %s on %s (CUDA FP16)...", self.pose_model_name, gpu_name)
                        self._pose_model = YOLO(self.pose_model_name)
                        self._pose_model.predict(dummy, imgsz=settings.yolo_pose_imgsz, device="cuda:0", half=True, verbose=False)

                    self._device = "cuda:0"
                    self._use_half = True
                    self._accelerator = f"{gpu_name} (CUDA FP16)"
                    logger.info("Accelerated YOLO11 + Pose ready on %s.", self._accelerator)
                    return
                except Exception as cuda_exc:
                    logger.warning("CUDA initialization failed (%s); trying OpenVINO GPU...", cuda_exc)

            # Priority 2: Intel/AMD OpenVINO GPU FP16
            ov_gpu = self._has_openvino_gpu()
            if ov_gpu:
                try:
                    logger.info("Loading %s on OpenVINO %s (FP16)...", self.model_name, ov_gpu)
                    self._model = self._load_or_export_openvino(self.model_name, "detect", settings.yolo_imgsz)
                    self._model.predict(dummy, imgsz=settings.yolo_imgsz, device="xpu", verbose=False)

                    if settings.enable_pose_behavior:
                        logger.info("Loading %s on OpenVINO %s (FP16)...", self.pose_model_name, ov_gpu)
                        self._pose_model = self._load_or_export_openvino(self.pose_model_name, "pose", settings.yolo_pose_imgsz)
                        self._pose_model.predict(dummy, imgsz=settings.yolo_pose_imgsz, device="xpu", verbose=False)

                    self._device = "xpu"
                    self._use_half = False
                    self._accelerator = f"OpenVINO {ov_gpu} (FP16)"
                    logger.info("Accelerated YOLO11 + Pose models ready on %s.", self._accelerator)
                    return
                except Exception as gpu_exc:
                    logger.warning("OpenVINO GPU initialization failed (%s); falling back to PyTorch CPU.", gpu_exc)

            # Priority 3: PyTorch CPU fallback
            logger.info("Loading object model %s on PyTorch CPU...", self.model_name)
            self._model = YOLO(self.model_name)
            self._model.predict(dummy, verbose=False, imgsz=320)

            if settings.enable_pose_behavior:
                logger.info("Loading pose model %s on PyTorch CPU...", self.pose_model_name)
                self._pose_model = YOLO(self.pose_model_name)
                self._pose_model.predict(dummy, verbose=False, imgsz=320)

            self._device = "cpu"
            self._use_half = False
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
        if self._device != "cpu":
            pred_kwargs["device"] = self._device
        if self._use_half:
            pred_kwargs["half"] = True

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
                "conf": max(0.30, conf - 0.04),
                "imgsz": settings.yolo_pose_imgsz,
                "verbose": False,
            }
            if self._device != "cpu":
                pose_kwargs["device"] = self._device
            if self._use_half:
                pose_kwargs["half"] = True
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

        used_pose_indices = set()
        for xyxy, score, cls_id in zip(xyxy_arr, conf_arr, cls_arr):
            if cls_id not in MILITARY_TARGET_CLASSES:
                continue
            cls_name = MILITARY_TARGET_CLASSES[int(cls_id)]
            min_cls_conf = max(conf, CLASS_MIN_CONF.get(cls_name, conf)) if conf_threshold is None else conf
            if float(score) < min_cls_conf:
                continue

            x1, y1, x2, y2 = [float(v) for v in xyxy]
            w = max(1.0, x2 - x1)
            h = max(1.0, y2 - y1)
            emb = extract_appearance_embedding(proc_frame, (x1, y1, x2, y2))

            matched_kpt = None
            posture = "UPRIGHT"
            head_yaw = "FORWARD"
            hand_near_ear = False
            front_recording_stance = False
            wrist_near_waist = False
            torso_angle_deg = 90.0
            knee_angle_deg = 180.0

            if cls_id == 0 and pose_entries:
                cx_d, cy_d = (x1 + x2) * 0.5, (y1 + y2) * 0.5
                diag = max(1.0, math.hypot(w, h))
                best_idx = -1
                best_score = -1.0
                for p_idx, (pb, _kpt) in enumerate(pose_entries):
                    if p_idx in used_pose_indices:
                        continue
                    iou = box_iou((x1, y1, x2, y2), pb)
                    cx_p, cy_p = (pb[0] + pb[2]) * 0.5, (pb[1] + pb[3]) * 0.5
                    norm_dist = math.hypot(cx_d - cx_p, cy_d - cy_p) / diag
                    match_score = (0.72 * iou) + (0.28 * max(0.0, 1.0 - norm_dist))
                    if (iou >= 0.25 or norm_dist < 0.45) and match_score > best_score:
                        best_score = match_score
                        best_idx = p_idx
                if best_idx >= 0:
                    used_pose_indices.add(best_idx)
                    matched_kpt = pose_entries[best_idx][1]
                    pose_info = analyze_pose_details(matched_kpt, (x1, y1, x2, y2), frame_h=h_img)
                    posture = pose_info["posture"]
                    head_yaw = pose_info["head_yaw"]
                    hand_near_ear = pose_info["hand_near_ear"]
                    front_recording_stance = pose_info["front_recording_stance"]
                    wrist_near_waist = pose_info["wrist_near_waist"]
                    torso_angle_deg = pose_info["torso_angle_deg"]
                    knee_angle_deg = pose_info["knee_angle_deg"]

            detections.append(
                Detection(
                    bbox_xyxy=(x1, y1, x2, y2),
                    bbox_ltwh=(x1, y1, w, h),
                    confidence=float(score),
                    class_id=int(cls_id),
                    class_name=cls_name,
                    embedding=emb,
                    keypoints=matched_kpt,
                    posture=posture,
                    head_yaw=head_yaw,
                    hand_near_ear=hand_near_ear,
                    front_recording_stance=front_recording_stance,
                    wrist_near_waist=wrist_near_waist,
                    torso_angle_deg=torso_angle_deg,
                    knee_angle_deg=knee_angle_deg,
                )
            )

        return detections, night_active
