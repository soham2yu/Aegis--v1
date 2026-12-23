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


def test_advanced_behavior_and_compound_risk():
    from app.ai.detector import WEAPON_CLASSES, analyze_pose_details, box_iou
    from app.ai.tracker import TrackState

    # 1. Weapon classes & IoU matching helper
    assert {"knife", "scissors", "baseball bat"}.issubset(WEAPON_CLASSES)
    assert box_iou((0, 0, 100, 100), (50, 0, 150, 100)) > 0.30
    assert box_iou((0, 0, 50, 50), (200, 200, 250, 250)) == 0.0

    # 2. Front filming stance & bent-knee crouch
    kpts_film = np.zeros((17, 3), dtype=np.float32)
    kpts_film[0] = [150, 60, 0.9]
    kpts_film[5] = [110, 110, 0.9]
    kpts_film[6] = [190, 110, 0.9]
    kpts_film[9] = [142, 95, 0.9]
    kpts_film[10] = [158, 95, 0.9]
    film_info = analyze_pose_details(kpts_film, (90, 30, 210, 300))
    assert film_info["front_recording_stance"] is True

    kpts_knee = np.zeros((17, 3), dtype=np.float32)
    kpts_knee[5] = [100, 80, 0.9]
    kpts_knee[6] = [140, 80, 0.9]
    kpts_knee[11] = [105, 160, 0.9]
    kpts_knee[12] = [135, 160, 0.9]
    kpts_knee[13] = [145, 185, 0.9]
    kpts_knee[14] = [175, 185, 0.9]
    kpts_knee[15] = [105, 220, 0.9]
    kpts_knee[16] = [135, 220, 0.9]
    knee_info = analyze_pose_details(kpts_knee, (80, 50, 185, 235))
    assert knee_info["posture"] == "CROUCHING"
    assert knee_info["knee_angle_deg"] < 118.0

    def _mk_trk(gid, cls="person", center=(0.5, 0.5), bbox=(100, 100, 180, 300), **kw):
        t = TrackState(
            local_track_id=gid,
            global_track_id=gid,
            camera_code="CAM-01",
            object_class=cls,
            confidence=0.90,
            bbox_xyxy=bbox,
            center_norm=center,
            foot_norm=(center[0], center[1] + 0.1),
            speed_norm=kw.pop("speed_norm", 0.02),
            movement_dir=kw.pop("movement_dir", "STATIONARY"),
            dwell_seconds=kw.pop("dwell_seconds", 4.0),
            tortuosity=1.0,
            first_seen_ts=1000.0,
            last_seen_ts=1004.0,
            **kw,
        )
        t.trajectory.append((center[0], center[1], 1000.0))
        return t

    analyzer = SuspiciousActivityAnalyzer()
    zones = [{"name": "Vault Gate", "sensitivity": "RESTRICTED", "polygon": [[0.0, 0.0], [1.0, 0.0], [1.0, 1.0], [0.0, 1.0]]}]

    # 3. Tailgating detection
    p1 = _mk_trk("GLB-P-1", center=(0.30, 0.50))
    p2 = _mk_trk("GLB-P-2", center=(0.36, 0.52))
    evs = analyzer.analyze("CAM-01", [p1, p2], zones, now_ts=1005.0)
    assert any(e.activity_type == "TAILGATING_SUSPECTED" for e in evs)

    # 4. Rapid collapse + altercation + recon scanning
    p_fall = _mk_trk("GLB-P-FALL", posture="PERSON_DOWN", fall_velocity=0.45)
    p_recon = _mk_trk("GLB-P-RECON", head_scan_transitions=4, dwell_seconds=5.0)
    p_ag1 = _mk_trk("GLB-P-AG1", center=(0.70, 0.50), wrist_speed_norm=2.5)
    p_ag2 = _mk_trk("GLB-P-AG2", center=(0.75, 0.50), posture="ARM_EXTENDED")
    evs_a1 = analyzer.analyze("CAM-01", [p_fall, p_recon, p_ag1, p_ag2], [], now_ts=1010.0)
    assert any(e.activity_type == "RAPID_COLLAPSE" for e in evs_a1)
    assert any(e.activity_type == "SUSPICIOUS_RECONNAISSANCE" for e in evs_a1)
    evs_a2 = analyzer.analyze("CAM-01", [p_ag1, p_ag2], [], now_ts=1012.0)
    assert any(e.activity_type == "ALTERCATION_SUSPECTED" for e in evs_a2)

    # 5. Crowd gathering (3 people clustered >= 3.5s)
    c1 = _mk_trk("GLB-C-1", center=(0.50, 0.50))
    c2 = _mk_trk("GLB-C-2", center=(0.55, 0.52))
    c3 = _mk_trk("GLB-C-3", center=(0.52, 0.56))
    analyzer.analyze("CAM-01", [c1, c2, c3], [], now_ts=1020.0)
    evs_crowd = analyzer.analyze("CAM-01", [c1, c2, c3], [], now_ts=1024.5)
    assert any(e.activity_type == "CROWD_GATHERING" for e in evs_crowd)

    # 6. Compound risk escalation
    alt_ev = [e for e in evs_a2 if e.activity_type == "ALTERCATION_SUSPECTED"][0]
    base_risk = assess_risk(alt_ev)
    esc_risk = assess_risk(alt_ev, night_mode=True, has_weapon=True, crowd_size=3)
    assert esc_risk.risk_score > base_risk.risk_score
    assert "ARMED_ESCALATION" in esc_risk.compound_flags
    assert "LOW_LIGHT_EXPLOITATION" in esc_risk.compound_flags

    # 7. Abandoned bag remembers owner
    bag_an = SuspiciousActivityAnalyzer()
    owner = _mk_trk("GLB-OWN-1", center=(0.20, 0.50), dwell_seconds=1.0)
    bag = _mk_trk("GLB-BAG-1", cls="backpack", center=(0.23, 0.50), dwell_seconds=1.0)
    bag_an.analyze("CAM-02", [owner, bag], [], now_ts=1000.0)
    owner.center_norm = (0.85, 0.50)
    bag.dwell_seconds = 8.0
    bag_evs = bag_an.analyze("CAM-02", [owner, bag], [], now_ts=1008.0)
    unatt = [e for e in bag_evs if e.activity_type == "UNATTENDED_OBJECT"]
    assert len(unatt) == 1
    assert "GLB-OWN-1" in unatt[0].description


def test_threat_chains_baseline_and_advanced_reid():
    from app.ai.detector import extract_appearance_embedding
    from app.ai.intelligence_engine import CameraBaselineModel, ThreatChainCorrelator
    from app.ai.ollama_advisor import _extract_json_block

    # 1. Lighting-robust 204-dim LAB + HSV + Edge-Orientation Re-ID embedding
    img = np.full((240, 120, 3), (40, 120, 200), dtype=np.uint8)
    cv2.rectangle(img, (20, 20), (100, 220), (20, 60, 180), -1)
    emb = extract_appearance_embedding(img, (10, 10, 110, 230))
    assert emb.shape == (204,)
    assert abs(float(np.linalg.norm(emb)) - 1.0) < 1e-4

    # 2. Threat-chain correlator detects multi-stage & blindspot attack chains
    corr = ThreatChainCorrelator(window_seconds=90.0)
    assert corr.record_and_correlate("CAM-X", "LOITERING", "GLB-P-1", now_ts=100.0) == []
    m_int = corr.record_and_correlate("CAM-X", "PERIMETER_BREACH", "GLB-P-1", now_ts=120.0)
    assert any(m.chain_type == "MULTI_STAGE_INTRUSION_CHAIN" for m in m_int)
    m_bs = corr.record_and_correlate("CAM-X", "CAMERA_TAMPERING", "CAMERA", now_ts=130.0)
    assert any(m.chain_type == "COORDINATED_BLINDSPOT_ATTACK" for m in m_bs)

    # 3. Drop-and-flee & violent takedown patterns
    corr2 = ThreatChainCorrelator(window_seconds=90.0)
    corr2.record_and_correlate("CAM-Y", "UNATTENDED_OBJECT", "GLB-BAG-1", now_ts=200.0)
    m_df = corr2.record_and_correlate("CAM-Y", "UNUSUAL_MOVEMENT", "GLB-P-9", now_ts=208.0)
    assert any(m.chain_type == "DROP_AND_FLEE_PATTERN" for m in m_df)

    corr3 = ThreatChainCorrelator(window_seconds=90.0)
    corr3.record_and_correlate("CAM-Z", "ALTERCATION_SUSPECTED", "GLB-P-1,2", now_ts=300.0)
    m_vt = corr3.record_and_correlate("CAM-Z", "RAPID_COLLAPSE", "GLB-P-2", now_ts=304.0)
    assert any(m.chain_type == "VIOLENT_TAKEDOWN_PATTERN" for m in m_vt)

    # 4. Adaptive baseline flags sudden lighting + occupancy + velocity spike
    bm = CameraBaselineModel()
    for _ in range(10):
        bm.update_and_score("CAM-B", brightness=120.0, blur_score=140.0, person_count=1, avg_speed=0.03)
    anom_score, anom_notes = bm.update_and_score(
        "CAM-B", brightness=40.0, blur_score=40.0, person_count=5, avg_speed=0.25
    )
    assert anom_score >= 50
    assert len(anom_notes) >= 2

    # 5. JSON extractor self-repairs trailing comma
    repaired = _extract_json_block('{"verdict": "REAL_RISK", "real_risk_score": 88,}')
    assert repaired is not None and repaired["verdict"] == "REAL_RISK"


def test_crime_theft_and_false_positive_fixes():
    from app.ai.detector import analyze_pose_details
    from app.ai.intelligence_engine import ThreatChainCorrelator, analyze_camera_integrity
    from app.ai.tracker import TrackState

    # 1. Seated webcam person resting hands near shoulders/chin must NOT trigger HANDS_RAISED
    kpts_rest = np.zeros((17, 3), dtype=np.float32)
    kpts_rest[0] = [160, 70, 0.95]
    kpts_rest[5] = [110, 125, 0.95]
    kpts_rest[6] = [210, 125, 0.95]
    kpts_rest[9] = [125, 118, 0.90]
    kpts_rest[10] = [195, 118, 0.90]
    rest_info = analyze_pose_details(kpts_rest, (50, 30, 270, 250))
    assert rest_info["posture"] == "UPRIGHT"

    # 2. Bright sunlit indoor wall (45% bright pixels WITH high texture/variance) must NOT trigger OVEREXPOSED_GLARE
    bright_room = np.full((240, 320, 3), 252, dtype=np.uint8)
    bright_room[:, 150:] = 90
    cv2.rectangle(bright_room, (170, 40), (290, 200), (40, 60, 120), -1)
    _, br_buf = cv2.imencode(".jpg", bright_room)
    assert analyze_camera_integrity(br_buf.tobytes()).status != "OVEREXPOSED_GLARE"

    def _mk_trk(gid, cls="person", center=(0.5, 0.5), bbox=(100, 100, 180, 300), **kw):
        t = TrackState(
            local_track_id=gid,
            global_track_id=gid,
            camera_code="CAM-CRIME",
            object_class=cls,
            confidence=0.90,
            bbox_xyxy=bbox,
            center_norm=center,
            foot_norm=(center[0], center[1] + 0.1),
            speed_norm=kw.pop("speed_norm", 0.02),
            movement_dir=kw.pop("movement_dir", "STATIONARY"),
            dwell_seconds=kw.pop("dwell_seconds", 4.0),
            tortuosity=1.0,
            first_seen_ts=1000.0,
            last_seen_ts=1004.0,
            anchor_center_norm=kw.pop("anchor_center_norm", center),
            **kw,
        )
        t.trajectory.append((center[0], center[1], 1000.0))
        return t

    # 3. Theft: snatch-and-run (different person moves original owner's bag rapidly)
    an = SuspiciousActivityAnalyzer()
    owner = _mk_trk("GLB-OWN", center=(0.20, 0.50))
    bag = _mk_trk("GLB-BAG", cls="backpack", center=(0.23, 0.50), anchor_center_norm=(0.23, 0.50))
    an.analyze("CAM-CRIME", [owner, bag], [], now_ts=1000.0)
    thief = _mk_trk("GLB-THIEF", center=(0.50, 0.50), speed_norm=0.25)
    bag.center_norm = (0.51, 0.50)
    owner.center_norm = (0.10, 0.50)
    evs_theft = an.analyze("CAM-CRIME", [owner, thief, bag], [], now_ts=1004.0)
    assert any(e.activity_type == "THEFT_SNATCH_AND_RUN" for e in evs_theft)

    # 4. Concealment (wrist near waist + head scan) & Break-in prying (crouching + rapid wrist in zone)
    an2 = SuspiciousActivityAnalyzer()
    conc = _mk_trk("GLB-CONC", wrist_near_waist=True, head_scan_transitions=2, dwell_seconds=5.0)
    pry = _mk_trk("GLB-PRY", center=(0.50, 0.50), posture="CROUCHING", wrist_speed_norm=1.8, dwell_seconds=5.0, posture_dwell_seconds=3.0, posture_since_ts=1001.0)
    zones = [{"name": "Storage Door", "sensitivity": "RESTRICTED", "polygon": [[0.2, 0.2], [0.8, 0.2], [0.8, 0.8], [0.2, 0.8]]}]
    evs_c = an2.analyze("CAM-CRIME", [conc, pry], zones, now_ts=1005.0)
    assert any(e.activity_type == "CONCEALMENT_SUSPECTED" for e in evs_c)
    assert any(e.activity_type == "BREAK_IN_PRYING" for e in evs_c)

    # 5. Surrender/holdup (hands raised high with 2 people present)
    an3 = SuspiciousActivityAnalyzer()
    vic = _mk_trk("GLB-VIC", center=(0.30, 0.50), posture="HANDS_RAISED", posture_dwell_seconds=2.5, posture_since_ts=1001.0)
    att = _mk_trk("GLB-ATT", center=(0.55, 0.50))
    evs_h = an3.analyze("CAM-CRIME", [vic, att], [], now_ts=1005.0)
    assert any(e.activity_type == "SURRENDER_OR_HOLDUP" for e in evs_h)

    # 6. Pickpocket proximity (wrist reaches inside victim's torso/hip bbox)
    an4 = SuspiciousActivityAnalyzer()
    v2 = _mk_trk("GLB-V2", center=(0.50, 0.50), bbox=(200, 100, 300, 360))
    actor_kpts = np.zeros((17, 3), dtype=np.float32)
    actor_kpts[9] = [245, 220, 0.9]  # inside victim torso [200..300, 178..308]
    a2 = _mk_trk("GLB-PICK", center=(0.55, 0.50), bbox=(250, 100, 350, 360), keypoints=actor_kpts)
    evs_p = an4.analyze("CAM-CRIME", [v2, a2], [], now_ts=1005.0)
    assert any(e.activity_type == "PICKPOCKET_PROXIMITY" for e in evs_p)

    # 7. Crime threat chains
    tc = ThreatChainCorrelator(window_seconds=90.0)
    tc.record_and_correlate("CAM-C1", "THEFT_SNATCH_AND_RUN", "GLB-1", now_ts=10.0)
    m_te = tc.record_and_correlate("CAM-C1", "FLEEING_SCENE", "GLB-1", now_ts=15.0)
    assert any(m.chain_type == "THEFT_AND_ESCAPE_CHAIN" for m in m_te)

    tc2 = ThreatChainCorrelator(window_seconds=90.0)
    tc2.record_and_correlate("CAM-C2", "PROLONGED_CASING", "GLB-2", now_ts=10.0)
    m_fe = tc2.record_and_correlate("CAM-C2", "BREAK_IN_PRYING", "GLB-2", now_ts=20.0)
    assert any(m.chain_type == "FORCED_ENTRY_CHAIN" for m in m_fe)

    tc3 = ThreatChainCorrelator(window_seconds=90.0)
    tc3.record_and_correlate("CAM-C3", "WEAPON_DETECTED", "GLB-3", now_ts=10.0)
    m_ar = tc3.record_and_correlate("CAM-C3", "SURRENDER_OR_HOLDUP", "GLB-4", now_ts=14.0)
    assert any(m.chain_type == "ARMED_ROBBERY_CHAIN" for m in m_ar)


def test_security_and_evidence_integrity_fixes(tmp_path):
    from app.blockchain.evidence_service import FabricEvidenceService
    from app.config import settings
    from app.db.models import EvidenceLedger

    init_db()
    service = FabricEvidenceService()
    kf = tmp_path / "kf_sec.jpg"
    clip = tmp_path / "clip_sec.mp4"
    kf.write_bytes(b"sec-keyframe")
    clip.write_bytes(b"sec-clip")

    with db_session() as db:
        rec = asyncio.run(
            service.anchor_evidence(
                db,
                incident_code=f"INC-SEC-{int(time.time() * 1000)}",
                camera_code="CAM-SEC",
                zone_name="Vault",
                risk_level="HIGH",
                risk_score=80,
                activity_type="PERIMETER_BREACH",
                global_track_id="GLB-P-999",
                keyframe_path=kf,
                clip_path=clip,
                extra_metadata={"test": True},
            )
        )
        # 1. Tamper drill must NOT permanently corrupt stored tamper_status
        drill = service.verify_evidence(db, rec.evidence_id, simulate_tamper=True)
        assert drill["simulated"] is True
        assert drill["tamper_detected"] is True
        db.refresh(rec)
        assert rec.tamper_status == "VERIFIED"

        # 2. Missing evidence file on disk MUST fail verification (no silent pass!)
        kf_vault = settings.evidence_dir / f"{rec.evidence_id}_{kf.name}"
        clip_vault = settings.evidence_dir / f"{rec.evidence_id}_{clip.name}"
        assert kf_vault.exists()
        kf_vault.unlink()
        missing_res = service.verify_evidence(db, rec.evidence_id)
        assert missing_res["is_authentic"] is False
        assert missing_res["checks"]["frame_sha256_match"] is False

        # Clean up temp vault copy and DB row
        if clip_vault.exists():
            clip_vault.unlink()
        row = db.query(EvidenceLedger).filter(EvidenceLedger.evidence_id == rec.evidence_id).first()
        if row:
            db.delete(row)
            db.commit()

    # 3. Upload endpoint rejects unsafe extensions & supports acknowledge-all
    with TestClient(app) as client:
        bad_up = client.post(
            "/api/cameras/upload-video",
            data={"camera_code": "CAM-BAD", "name": "Bad", "location": "Test", "sector": "ALPHA"},
            files={"file": ("../../evil.py", b"print(1)", "text/plain")},
        )
        assert bad_up.status_code == 400

        # Confirm new endpoints are registered without wiping live user alerts
        schema_paths = client.get("/openapi.json").json().get("paths", {})
        assert "/api/alerts/acknowledge-all" in schema_paths
        assert "/api/cameras/{camera_code}/restart" in schema_paths


def test_context_agent_feedback_loop_and_search(tmp_path):
    from datetime import datetime
    from app.ai.context_agent import get_shift_context
    from app.ai.feedback_learner import FeedbackLearner

    # 1. Context Agent: 02:31 AM (Slide 1 example!) triggers NIGHT_WATCH bonus
    night = get_shift_context(datetime(2026, 12, 23, 2, 31))
    assert night["mode"] == "NIGHT_WATCH"
    assert night["is_high_alert_hours"] is True
    assert night["risk_bonus"] >= 10

    day = get_shift_context(datetime(2026, 12, 23, 13, 0))
    assert day["mode"] == "DAY_SHIFT"
    assert day["risk_bonus"] == 0

    # 2. Feedback / Learn loop adjusts risk offset & confidence threshold after repeated verdicts
    fb = FeedbackLearner(file_path=tmp_path / "fb.json")
    fb.record_verdict("CAM-FB", "HANDS_RAISED", "FALSE_POSITIVE")
    fb.record_verdict("CAM-FB", "HANDS_RAISED", "FALSE_POSITIVE")
    adj_fp = fb.get_adjustment("CAM-FB", "HANDS_RAISED")
    assert adj_fp["risk_offset"] < 0
    assert adj_fp["conf_boost_required"] > 0

    fb.record_verdict("CAM-FB", "PERIMETER_BREACH", "CONFIRMED")
    fb.record_verdict("CAM-FB", "PERIMETER_BREACH", "CONFIRMED")
    adj_cf = fb.get_adjustment("CAM-FB", "PERIMETER_BREACH")
    assert adj_cf["risk_offset"] > 0

    # 3. Search & Trace + 5-Agent Status + Storage + SITREP endpoints respond 200
    with TestClient(app) as client:
        r_st = client.get("/api/search/trace?q=CAM-01")
        assert r_st.status_code == 200
        assert "journey" in r_st.json() and "incidents" in r_st.json()

        r_ag = client.get("/api/ai/agents-status")
        assert r_ag.status_code == 200
        assert len(r_ag.json()["agents"]) == 5

        assert client.get("/api/storage/status").status_code == 200
        assert client.get("/api/reports/sitrep?hours=8").status_code == 200
