import asyncio
import pathlib
import sys
import time
from pathlib import Path

import cv2
import numpy as np
import ultralytics
from fastapi.testclient import TestClient

BACKEND_DIR = Path(__file__).resolve().parent.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.ai.activity_analyzer import SuspiciousActivityAnalyzer
from app.ai.detector import Detection, YoloDetector, classify_pose_posture, enhance_low_light
from app.ai.report_generator import build_camera_analytics
from app.ai.risk_engine import assess_risk
from app.ai.tracker import CameraTracker, CrossCameraReID
from app.blockchain.evidence_service import FabricEvidenceService
from app.cctv.stream_manager import normalize_phone_candidates
from app.db.database import db_session, init_db
from app.db.models import BehaviorObservation, Camera
from app.main import app


def test_yolo_and_pose_detector_real_image():
    detector = YoloDetector("yolov8n.pt", "yolov8n-pose.pt")
    assert detector.is_ready, f"YOLOv8 failed to load: {detector.load_error}"
    assert detector.pose_ready, "YOLOv8-Pose failed to load"

    bus_path = pathlib.Path(ultralytics.__file__).parent / "assets" / "bus.jpg"
    img = cv2.imread(str(bus_path))
    assert img is not None

    detections, _ = detector.detect(img)
    person_dets = [d for d in detections if d.class_name == "person"]
    assert len(person_dets) >= 2
    assert any(d.keypoints is not None and d.keypoints.shape == (17, 3) for d in person_dets)

    dark_img = (img.astype(np.float32) * 0.25).astype(np.uint8)
    enhanced, night_active = enhance_low_light(dark_img, force=True)
    assert night_active is True
    assert enhanced.mean() > dark_img.mean()


def test_pose_behavior_classification():
    # Hands raised above shoulders
    kpts_hands = np.zeros((17, 3), dtype=np.float32)
    kpts_hands[5] = [100, 100, 0.9]
    kpts_hands[6] = [140, 100, 0.9]
    kpts_hands[9] = [95, 50, 0.9]
    kpts_hands[10] = [145, 50, 0.9]
    kpts_hands[11] = [105, 180, 0.9]
    kpts_hands[12] = [135, 180, 0.9]
    assert classify_pose_posture(kpts_hands, (80, 40, 160, 260))[0] == "HANDS_RAISED"

    # Person down (horizontal torso + wide bbox)
    kpts_down = np.zeros((17, 3), dtype=np.float32)
    kpts_down[5] = [60, 120, 0.9]
    kpts_down[6] = [60, 140, 0.9]
    kpts_down[11] = [170, 125, 0.9]
    kpts_down[12] = [170, 145, 0.9]
    assert classify_pose_posture(kpts_down, (30, 100, 240, 170))[0] == "PERSON_DOWN"

    # Crouching posture
    kpts_crouch = np.zeros((17, 3), dtype=np.float32)
    kpts_crouch[5] = [100, 80, 0.9]
    kpts_crouch[6] = [140, 80, 0.9]
    kpts_crouch[11] = [105, 160, 0.9]
    kpts_crouch[12] = [135, 160, 0.9]
    kpts_crouch[15] = [105, 195, 0.9]
    kpts_crouch[16] = [135, 195, 0.9]
    assert classify_pose_posture(kpts_crouch, (80, 50, 160, 210))[0] == "CROUCHING"

    # Close-up seated webcam (head + shoulders only, wide bbox, NO hips/ankles visible) must NOT trigger PERSON_DOWN
    kpts_webcam = np.zeros((17, 3), dtype=np.float32)
    kpts_webcam[0] = [160, 70, 0.95]
    kpts_webcam[5] = [110, 120, 0.9]
    kpts_webcam[6] = [210, 120, 0.9]
    assert classify_pose_posture(kpts_webcam, (40, 30, 300, 170))[0] == "UPRIGHT"


def test_phone_url_normalization():
    cands = normalize_phone_candidates("192.168.1.25:8080")
    assert "http://192.168.1.25:8080/video" in cands
    assert "http://192.168.1.25:8080/shot.jpg" in cands


def test_deepsort_and_behavior_events():
    reid = CrossCameraReID()
    tracker = CameraTracker("CAM-01", reid)
    analyzer = SuspiciousActivityAnalyzer()

    emb = np.ones(132, dtype=np.float32)
    emb /= np.linalg.norm(emb)

    t0 = 2000.0
    for i in range(5):
        dets = [
            Detection((100, 100, 180, 320), (100, 100, 80, 220), 0.90, 0, "person", emb, posture="CROUCHING"),
        ]
        tracks = tracker.update(dets, (480, 640), now_ts=t0 + i * 0.6)

    events = analyzer.analyze("CAM-01", tracks, [], now_ts=t0 + 2.4)
    assert any(e.activity_type == "CROUCHING_STEALTH" for e in events)
    ev = [e for e in events if e.activity_type == "CROUCHING_STEALTH"][0]
    risk = assess_risk(ev)
    assert risk.risk_level in ("LOW", "MEDIUM", "HIGH")


def test_camera_behavior_analytics_and_blockchain(tmp_path):
    init_db()
    with db_session() as db:
        cam = db.query(Camera).filter(Camera.camera_code == "CAM-TEST-RPT").first()
        if not cam:
            cam = Camera(
                camera_code="CAM-TEST-RPT",
                name="Test Sector Cam",
                location="Gate 1",
                sector="ALPHA",
                source_type="video_file",
                source_uri="test.mp4",
                zones_json="[]",
            )
            db.add(cam)
            db.commit()
        db.add(
            BehaviorObservation(
                camera_code="CAM-TEST-RPT",
                global_track_id="GLB-P-777",
                object_class="person",
                behavior_label="CROUCHING",
                posture="CROUCHING",
                speed_norm=0.05,
                dwell_seconds=4.2,
                has_phone=True,
                has_bag=False,
            )
        )
        db.commit()
        rpt = build_camera_analytics(db, "CAM-TEST-RPT", minutes=60)
        assert rpt["unique_entities_observed"] >= 1
        assert rpt["behavior_breakdown"].get("CROUCHING", 0) >= 1
        assert rpt["suspicious_indicators"]["phone_sightings"] >= 1

        # Clean up synthetic test camera
        db.delete(cam)
        db.commit()

    # Blockchain test
    service = FabricEvidenceService()
    kf = tmp_path / "kf.jpg"
    clip = tmp_path / "clip.mp4"
    kf.write_bytes(b"real-keyframe-bytes")
    clip.write_bytes(b"real-mp4-bytes")
    with db_session() as db:
        rec = asyncio.run(
            service.anchor_evidence(
                db,
                incident_code=f"INC-T-{int(time.time() * 1000)}",
                camera_code="CAM-01",
                zone_name="Test Zone",
                risk_level="HIGH",
                risk_score=82,
                activity_type="PERSON_DOWN",
                global_track_id="GLB-P-001",
                keyframe_path=kf,
                clip_path=clip,
                extra_metadata={"real": True},
            )
        )
        assert service.verify_evidence(db, rec.evidence_id)["is_authentic"] is True
        assert service.verify_evidence(db, rec.evidence_id, simulate_tamper=True)["tamper_detected"] is True
        # Clean up synthetic test ledger row so live dashboard stats stay clean
        db.delete(rec)
        db.commit()


def test_fastapi_real_endpoints():
    with TestClient(app) as client:
        r_health = client.get("/api/health")
        assert r_health.status_code == 200
        data = r_health.json()
        assert data["yolo_ready"] is True
        assert data["pose_ready"] is True

        r_disc = client.get("/api/cameras/discover")
        assert r_disc.status_code == 200
        assert "local_webcams" in r_disc.json()

        r_cams = client.get("/api/cameras")
        assert r_cams.status_code == 200
        for cam in r_cams.json():
            assert cam["source_type"] != "simulated"


def test_real_vs_fake_and_distraction_intelligence():
    from app.ai.intelligence_engine import analyze_camera_integrity, evaluate_real_vs_fake_and_distraction
    from app.ai.ollama_advisor import _extract_json_block

    # 1. Optical integrity: obstructed dark frame
    dark = np.zeros((240, 320, 3), dtype=np.uint8)
    _, dark_buf = cv2.imencode(".jpg", dark)
    assert analyze_camera_integrity(dark_buf.tobytes()).status == "OBSTRUCTED_DARK"

    # 2. Fake/benign alarm: hand near face/ear with NO confirmed phone object
    fake_res = evaluate_real_vs_fake_and_distraction(
        tracks=[{"global_track_id": "GLB-P-1", "object_class": "person", "behavior_label": "STANDING", "hand_near_ear": True, "has_phone_object": False}],
        activity_type="PHONE_RECORDING_SUSPECTED",
        zone_sensitivity="OPEN_PERIMETER",
        confidence=0.80,
        dwell_seconds=2.5,
        has_phone_object=False,
        hand_near_ear=True,
    )
    assert fake_res.verdict == "FAKE_OR_BENIGN"
    assert fake_res.false_alarm_pct > fake_res.real_risk_score

    # 3. Real risk: high-confidence weapon detection
    real_res = evaluate_real_vs_fake_and_distraction(
        tracks=[{"global_track_id": "GLB-P-2", "object_class": "person", "behavior_label": "STANDING", "has_weapon": True}],
        activity_type="WEAPON_DETECTED",
        zone_sensitivity="CRITICAL",
        confidence=0.88,
        dwell_seconds=3.0,
    )
    assert real_res.verdict == "REAL_RISK"
    assert real_res.real_risk_score >= 60

    # 4. Distraction / split-attention decoy (2 people: one waving, one crouching with bag)
    dist_res = evaluate_real_vs_fake_and_distraction(
        tracks=[
            {"global_track_id": "GLB-P-1", "object_class": "person", "behavior_label": "HANDS_RAISED"},
            {"global_track_id": "GLB-P-2", "object_class": "person", "behavior_label": "CROUCHING", "has_bag": True},
        ],
        activity_type="HANDS_RAISED",
        zone_sensitivity="RESTRICTED",
        confidence=0.85,
        dwell_seconds=2.0,
    )
    assert dist_res.verdict == "DISTRACTION_SUSPECTED"
    assert dist_res.distraction_pct >= 45
    assert len(dist_res.distraction_flags) >= 1

    # 5. JSON extractor handles markdown fenced VLM output
    sample = 'Here is the analysis:\n```json\n{"verdict":"FAKE_OR_BENIGN","real_risk_score":12,"false_alarm_pct":85}\n```'
    parsed = _extract_json_block(sample)
    assert parsed is not None
    assert parsed["verdict"] == "FAKE_OR_BENIGN"
