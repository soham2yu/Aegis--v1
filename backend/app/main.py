import asyncio
import json
import logging
import shutil
import socket
import uuid
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import List

import cv2
from fastapi import Depends, FastAPI, File, Form, HTTPException, UploadFile, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy.orm import Session

from app.ai.activity_analyzer import ActivityEvent
from app.ai.detector import YoloDetector
from app.ai.ollama_advisor import OllamaTacticalAdvisor
from app.ai.report_generator import build_camera_analytics, generate_camera_report
from app.ai.risk_engine import RiskAssessment
from app.alerts.alert_manager import AlertHub, create_alert_record
from app.blockchain.evidence_service import FabricEvidenceService
from app.cctv.stream_manager import CctvPipelineManager, save_evidence_clip, test_camera_connection
from app.config import settings
from app.db.database import ACTIVE_DB_ENGINE_NAME, db_session, discover_local_webcams, get_db, init_db
from app.db.models import Alert, BehaviorObservation, Camera, EvidenceLedger, Incident
from app.db.schemas import (
    AlertAckRequest,
    AlertOut,
    CameraCreate,
    CameraOut,
    CameraQuestionRequest,
    CameraTestRequest,
    CameraZonesUpdate,
    EvidenceOut,
    EvidenceVerifyRequest,
    IncidentOut,
    IncidentStatusUpdate,
)

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logger = logging.getLogger("aegis.main")

alert_hub = AlertHub()
detector = YoloDetector()
ollama_advisor = OllamaTacticalAdvisor()
evidence_service = FabricEvidenceService()
pipeline_manager: CctvPipelineManager | None = None


def _get_lan_ip() -> str:
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("8.8.8.8", 80))
        ip = s.getsockname()[0]
        s.close()
        return ip
    except Exception:
        return "127.0.0.1"


async def handle_behavior_observation(obs: dict):
    with db_session() as db:
        db.add(
            BehaviorObservation(
                camera_code=obs["camera_code"],
                global_track_id=obs["global_track_id"],
                object_class=obs["object_class"],
                behavior_label=obs["behavior_label"],
                posture=obs["posture"],
                speed_norm=obs["speed_norm"],
                dwell_seconds=obs["dwell_seconds"],
                zone_name=obs.get("zone_name"),
                has_phone=obs.get("has_phone", False),
                has_bag=obs.get("has_bag", False),
            )
        )


async def handle_detected_incident(
    event: ActivityEvent,
    risk: RiskAssessment,
    keyframe_bytes: bytes,
    recent_frames: list,
    clean_bytes: bytes | None = None,
    tracks_snap: list | None = None,
):
    incident_code = f"INC-{uuid.uuid4().hex[:8].upper()}"
    keyframe_path: Path | None = None
    clip_path: Path | None = None

    if keyframe_bytes:
        keyframe_path = settings.evidence_dir / f"{incident_code}_keyframe.jpg"
        keyframe_path.write_bytes(keyframe_bytes)
    if clean_bytes:
        clean_path = settings.evidence_dir / f"{incident_code}_clean.jpg"
        clean_path.write_bytes(clean_bytes)
    if recent_frames:
        clip_path = settings.evidence_dir / f"{incident_code}_clip.mp4"
        save_evidence_clip(recent_frames[-32:], clip_path, fps=8.0)

    with db_session() as db:
        cam = db.query(Camera).filter(Camera.camera_code == event.camera_code).first()
        if not cam:
            return

        inc = Incident(
            incident_code=incident_code,
            camera_id=cam.id,
            camera_code=event.camera_code,
            global_track_id=event.global_track_id,
            object_class=event.object_class,
            zone_name=event.zone_name,
            activity_type=event.activity_type,
            risk_level=risk.risk_level,
            risk_score=risk.risk_score,
            confidence=round(event.confidence, 3),
            description=event.description,
            ai_vision_analysis="Analyzing keyframe with local Ollama Vision AI...",
            ai_tactical_brief="Generating Indian Army Duty Officer tactical brief...",
            ai_model_used="pending",
            status="ACTIVE",
            keyframe_path=keyframe_path.name if keyframe_path else None,
            clip_path=clip_path.name if clip_path else None,
        )
        db.add(inc)
        db.commit()
        db.refresh(inc)

        ev_rec = await evidence_service.anchor_evidence(
            db,
            incident_code=incident_code,
            camera_code=event.camera_code,
            zone_name=event.zone_name,
            risk_level=risk.risk_level,
            risk_score=risk.risk_score,
            activity_type=event.activity_type,
            global_track_id=event.global_track_id,
            keyframe_path=keyframe_path,
            clip_path=clip_path,
            extra_metadata={
                "confidence": round(event.confidence, 3),
                "dwell_seconds": round(event.dwell_seconds, 2),
                "speed_norm": round(event.speed_norm, 3),
                "risk_factors": risk.factors,
            },
        )
        inc.evidence_id = ev_rec.evidence_id
        db.commit()

        alert = create_alert_record(
            db,
            incident_id=inc.id,
            camera_code=event.camera_code,
            risk_level=risk.risk_level,
            activity_type=event.activity_type,
            zone_name=event.zone_name,
            description=event.description,
        )

        inc_payload = {
            "id": inc.id,
            "incident_code": inc.incident_code,
            "camera_code": inc.camera_code,
            "global_track_id": inc.global_track_id,
            "object_class": inc.object_class,
            "zone_name": inc.zone_name,
            "activity_type": inc.activity_type,
            "risk_level": inc.risk_level,
            "risk_score": inc.risk_score,
            "confidence": inc.confidence,
            "description": inc.description,
            "evidence_id": inc.evidence_id,
            "keyframe_url": f"/evidence/{inc.keyframe_path}" if inc.keyframe_path else None,
            "clip_url": f"/evidence/{inc.clip_path}" if inc.clip_path else None,
            "created_at": inc.created_at.isoformat(),
        }
        alert_payload = {
            "id": alert.id,
            "alert_code": alert.alert_code,
            "incident_id": alert.incident_id,
            "camera_code": alert.camera_code,
            "severity": alert.severity,
            "title": alert.title,
            "message": alert.message,
            "recipient_unit": alert.recipient_unit,
            "acknowledged": alert.acknowledged,
            "created_at": alert.created_at.isoformat(),
        }

    await alert_hub.broadcast("incident_created", inc_payload)
    await alert_hub.broadcast("alert_created", alert_payload)
    await alert_hub.broadcast(
        "evidence_anchored",
        {
            "evidence_id": ev_rec.evidence_id,
            "incident_code": incident_code,
            "block_number": ev_rec.block_number,
            "tx_id": ev_rec.tx_id,
            "video_sha256": ev_rec.video_sha256,
        },
    )

    asyncio.create_task(_enrich_with_ollama(inc.id, event, risk, clean_bytes or keyframe_bytes, tracks_snap or []))


async def _enrich_with_ollama(
    incident_id: int,
    event: ActivityEvent,
    risk: RiskAssessment,
    analysis_bytes: bytes,
    tracks_snap: list,
):
    try:
        vision_txt, brief_txt, model_used, dossier = await ollama_advisor.analyze_incident(
            camera_code=event.camera_code,
            zone_name=event.zone_name,
            zone_sensitivity=event.zone_sensitivity,
            activity_type=event.activity_type,
            risk_level=risk.risk_level,
            risk_score=risk.risk_score,
            confidence=event.confidence,
            dwell_seconds=event.dwell_seconds,
            cameras_count=event.cameras_count,
            description=event.description,
            tracks=tracks_snap,
            keyframe_bytes=analysis_bytes,
            mode="fast",
        )
    except Exception as exc:
        logger.exception("Incident %s enrichment failed: %s", incident_id, exc)
        vision_txt = f"Automated enrichment encountered an error ({type(exc).__name__}); click Fast AI or Vision Scan to retry."
        brief_txt = "Review keyframe and live feed manually."
        model_used = "AEGIS-Intelligence-Engine (Fallback)"
        dossier = {
            "verdict": "NEEDS_VERIFICATION",
            "real_risk_score": risk.risk_score,
            "false_alarm_pct": 0,
            "distraction_pct": 0,
            "headline": f"Manual Review Advised for {event.camera_code}",
        }
    with db_session() as db:
        inc = db.query(Incident).filter(Incident.id == incident_id).first()
        if inc:
            inc.ai_vision_analysis = vision_txt
            inc.ai_tactical_brief = brief_txt
            inc.ai_model_used = model_used
            inc.ai_verdict = dossier.get("verdict", "NEEDS_VERIFICATION")
            inc.ai_real_risk_score = dossier.get("real_risk_score", risk.risk_score)
            inc.ai_false_alarm_pct = dossier.get("false_alarm_pct", 0)
            inc.ai_distraction_pct = dossier.get("distraction_pct", 0)
            inc.ai_intelligence_json = json.dumps(dossier)
            db.commit()

    await alert_hub.broadcast(
        "incident_ai_updated",
        {
            "incident_id": incident_id,
            "ai_vision_analysis": vision_txt,
            "ai_tactical_brief": brief_txt,
            "ai_model_used": model_used,
            "ai_verdict": dossier.get("verdict"),
            "ai_real_risk_score": dossier.get("real_risk_score"),
            "ai_false_alarm_pct": dossier.get("false_alarm_pct"),
            "ai_distraction_pct": dossier.get("distraction_pct"),
            "ai_intelligence": dossier,
        },
    )


async def _telemetry_broadcaster():
    while True:
        await asyncio.sleep(1.2)
        if pipeline_manager is not None:
            snap = pipeline_manager.get_telemetry_snapshot()
            await alert_hub.broadcast("telemetry_update", snap)


@asynccontextmanager
async def lifespan(app: FastAPI):
    global pipeline_manager
    init_db()
    loop = asyncio.get_running_loop()
    pipeline_manager = CctvPipelineManager(
        detector=detector,
        on_incident_callback=handle_detected_incident,
        on_behavior_callback=handle_behavior_observation,
        loop=loop,
    )

    with db_session() as db:
        cams = db.query(Camera).all()
        for c in cams:
            pipeline_manager.start_camera(
                {
                    "camera_code": c.camera_code,
                    "name": c.name,
                    "sector": c.sector,
                    "source_type": c.source_type,
                    "source_uri": c.source_uri,
                    "night_vision_enhance": c.night_vision_enhance,
                    "zones": json.loads(c.zones_json),
                }
            )

    await ollama_advisor.refresh_status()
    warmup_task = asyncio.create_task(ollama_advisor.warmup())
    tele_task = asyncio.create_task(_telemetry_broadcaster())
    logger.info("AEGIS Command Backend v2 initialized (DB=%s, YOLO=%s, Pose=%s)", ACTIVE_DB_ENGINE_NAME, detector.model_name, detector.pose_ready)
    yield
    warmup_task.cancel()
    tele_task.cancel()
    if pipeline_manager:
        pipeline_manager.stop_all()


app = FastAPI(title=settings.app_name, version=settings.version, lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.mount("/evidence", StaticFiles(directory=str(settings.evidence_dir)), name="evidence")


@app.get("/api/health")
async def health_check():
    ollama_status = await ollama_advisor.refresh_status()
    return {
        "status": "OPERATIONAL",
        "system": settings.app_name,
        "version": settings.version,
        "lan_ip": _get_lan_ip(),
        "database_engine": ACTIVE_DB_ENGINE_NAME,
        "yolo_model": detector.model_name,
        "yolo_pose_model": detector.pose_model_name,
        "ai_accelerator": detector.accelerator,
        "yolo_ready": detector.is_ready,
        "pose_ready": detector.pose_ready,
        "yolo_error": detector.load_error,
        "ollama": ollama_status,
        "fabric_channel": settings.fabric_channel,
        "fabric_chaincode": settings.fabric_chaincode,
        "cameras_online": len(pipeline_manager.workers) if pipeline_manager else 0,
    }


@app.get("/api/cameras/discover")
def discover_hardware_cameras():
    return {
        "local_webcams": discover_local_webcams(max_indices=4),
        "lan_ip": _get_lan_ip(),
    }


@app.post("/api/cameras/test-connection")
def test_camera_source(req: CameraTestRequest):
    return test_camera_connection(req.source_type, req.source_uri)


@app.get("/api/cameras", response_model=List[CameraOut])
def list_cameras(db: Session = Depends(get_db)):
    cams = db.query(Camera).order_by(Camera.camera_code.asc()).all()
    tele = pipeline_manager.get_telemetry_snapshot()["cameras"] if pipeline_manager else {}
    out = []
    for c in cams:
        t = tele.get(c.camera_code, {})
        out.append(
            CameraOut(
                id=c.id,
                camera_code=c.camera_code,
                name=c.name,
                location=c.location,
                sector=c.sector,
                source_type=c.source_type,
                source_uri=c.source_uri,
                status=t.get("status", c.status),
                fps=c.fps,
                resolution=c.resolution,
                night_vision_enhance=c.night_vision_enhance,
                zones=json.loads(c.zones_json),
                active_tracks=t.get("active_track_count", 0),
                current_fps=t.get("current_fps", 0.0),
                night_mode=t.get("night_mode", False),
                error_message=t.get("error_message"),
            )
        )
    return out


@app.post("/api/cameras", response_model=CameraOut)
def create_camera(payload: CameraCreate, db: Session = Depends(get_db)):
    existing = db.query(Camera).filter(Camera.camera_code == payload.camera_code).first()
    if existing:
        raise HTTPException(status_code=400, detail=f"Camera {payload.camera_code} already exists.")

    cam = Camera(
        camera_code=payload.camera_code,
        name=payload.name,
        location=payload.location,
        sector=payload.sector,
        source_type=payload.source_type,
        source_uri=payload.source_uri,
        night_vision_enhance=payload.night_vision_enhance,
        zones_json=json.dumps([z.model_dump() for z in payload.zones]),
    )
    db.add(cam)
    db.commit()
    db.refresh(cam)

    if pipeline_manager:
        pipeline_manager.start_camera(
            {
                "camera_code": cam.camera_code,
                "name": cam.name,
                "sector": cam.sector,
                "source_type": cam.source_type,
                "source_uri": cam.source_uri,
                "night_vision_enhance": cam.night_vision_enhance,
                "zones": [z.model_dump() for z in payload.zones],
            }
        )

    return CameraOut(
        id=cam.id,
        camera_code=cam.camera_code,
        name=cam.name,
        location=cam.location,
        sector=cam.sector,
        source_type=cam.source_type,
        source_uri=cam.source_uri,
        status=cam.status,
        fps=cam.fps,
        resolution=cam.resolution,
        night_vision_enhance=cam.night_vision_enhance,
        zones=payload.zones,
    )


@app.delete("/api/cameras/{camera_code}")
def delete_camera(camera_code: str, db: Session = Depends(get_db)):
    cam = db.query(Camera).filter(Camera.camera_code == camera_code).first()
    if not cam:
        raise HTTPException(status_code=404, detail="Camera not found")
    if pipeline_manager:
        pipeline_manager.stop_camera(camera_code, remove_worker=True)
    db.delete(cam)
    db.commit()
    return {"deleted": camera_code}


@app.post("/api/cameras/upload-video", response_model=CameraOut)
async def upload_video_camera(
    camera_code: str = Form(...),
    name: str = Form(...),
    location: str = Form(...),
    sector: str = Form("ALPHA"),
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
):
    dest = settings.uploads_dir / f"{camera_code}_{file.filename}"
    with dest.open("wb") as f:
        shutil.copyfileobj(file.file, f)

    existing = db.query(Camera).filter(Camera.camera_code == camera_code).first()
    if existing:
        existing.name = name
        existing.location = location
        existing.sector = sector
        existing.source_type = "video_file"
        existing.source_uri = str(dest)
        cam = existing
    else:
        cam = Camera(
            camera_code=camera_code,
            name=name,
            location=location,
            sector=sector,
            source_type="video_file",
            source_uri=str(dest),
            zones_json="[]",
        )
        db.add(cam)

    db.commit()
    db.refresh(cam)
    zones_list = json.loads(cam.zones_json)
    if pipeline_manager:
        pipeline_manager.start_camera(
            {
                "camera_code": cam.camera_code,
                "name": cam.name,
                "sector": cam.sector,
                "source_type": cam.source_type,
                "source_uri": cam.source_uri,
                "night_vision_enhance": cam.night_vision_enhance,
                "zones": zones_list,
            }
        )

    return CameraOut(
        id=cam.id,
        camera_code=cam.camera_code,
        name=cam.name,
        location=cam.location,
        sector=cam.sector,
        source_type=cam.source_type,
        source_uri=cam.source_uri,
        status=cam.status,
        fps=cam.fps,
        resolution=cam.resolution,
        night_vision_enhance=cam.night_vision_enhance,
        zones=zones_list,
    )


@app.put("/api/cameras/{camera_code}/zones")
def update_camera_zones(camera_code: str, payload: CameraZonesUpdate, db: Session = Depends(get_db)):
    cam = db.query(Camera).filter(Camera.camera_code == camera_code).first()
    if not cam:
        raise HTTPException(status_code=404, detail="Camera not found")
    zones_dicts = [z.model_dump() for z in payload.zones]
    cam.zones_json = json.dumps(zones_dicts)
    db.commit()
    if pipeline_manager:
        pipeline_manager.update_zones(camera_code, zones_dicts)
    return {"camera_code": camera_code, "zones": zones_dicts}


@app.get("/api/cameras/{camera_code}/stream")
async def stream_camera_mjpeg(camera_code: str):
    if not pipeline_manager or camera_code not in pipeline_manager.workers:
        raise HTTPException(status_code=404, detail="Camera stream not found")

    async def frame_generator():
        last_seq = -1
        while True:
            jpg, seq = pipeline_manager.get_frame_with_seq(camera_code)
            if jpg and seq != last_seq:
                last_seq = seq
                yield (b"--frame\r\nContent-Type: image/jpeg\r\n\r\n" + jpg + b"\r\n")
            await asyncio.sleep(0.03)

    return StreamingResponse(frame_generator(), media_type="multipart/x-mixed-replace; boundary=frame")


@app.websocket("/ws/ingest/{camera_code}")
async def ingest_browser_camera_ws(ws: WebSocket, camera_code: str):
    await ws.accept()
    try:
        while True:
            data = await ws.receive_bytes()
            if pipeline_manager:
                pipeline_manager.push_uplink_frame(camera_code, data)
    except WebSocketDisconnect:
        pass


@app.get("/api/reports/camera/{camera_code}")
def get_camera_behavior_report_data(camera_code: str, minutes: int = 30, db: Session = Depends(get_db)):
    lines = pipeline_manager.get_live_summary_lines(camera_code) if pipeline_manager else []
    tracks = pipeline_manager.get_active_tracks(camera_code) if pipeline_manager else []
    clean_jpg = pipeline_manager.get_latest_clean_jpeg(camera_code) if pipeline_manager else None
    try:
        return build_camera_analytics(
            db,
            camera_code,
            minutes=minutes,
            live_summary_lines=lines,
            active_tracks=tracks,
            clean_jpeg=clean_jpg,
        )
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc))


@app.post("/api/reports/camera/{camera_code}/generate")
async def generate_camera_ai_report(camera_code: str, minutes: int = 30, mode: str = "fast", db: Session = Depends(get_db)):
    clean_jpg = pipeline_manager.get_latest_clean_jpeg(camera_code) if pipeline_manager else None
    lines = pipeline_manager.get_live_summary_lines(camera_code) if pipeline_manager else []
    tracks = pipeline_manager.get_active_tracks(camera_code) if pipeline_manager else []
    try:
        return await generate_camera_report(
            db,
            camera_code,
            ollama_advisor,
            clean_jpg,
            live_summary_lines=lines,
            active_tracks=tracks,
            minutes=minutes,
            mode=mode,
        )
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc))


@app.post("/api/reports/camera/{camera_code}/ask")
async def ask_camera_live_ai(camera_code: str, req: CameraQuestionRequest, db: Session = Depends(get_db)):
    clean_jpg = pipeline_manager.get_latest_clean_jpeg(camera_code) if pipeline_manager else None
    tracks = pipeline_manager.get_active_tracks(camera_code) if pipeline_manager else []
    lines = pipeline_manager.get_live_summary_lines(camera_code) if pipeline_manager else []
    try:
        analytics = build_camera_analytics(db, camera_code, minutes=30, live_summary_lines=lines, active_tracks=tracks, clean_jpeg=clean_jpg)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    return await ollama_advisor.ask_live_question(
        camera_code=camera_code,
        question=req.question,
        clean_frame_bytes=clean_jpg,
        tracks=tracks,
        recent_timeline=analytics.get("timeline", []),
        mode=req.mode,
    )


@app.get("/api/tracking/telemetry")
def get_tracking_telemetry():
    if not pipeline_manager:
        return {"cameras": {}, "total_active_tracks": 0, "recent_transits": []}
    return pipeline_manager.get_telemetry_snapshot()


@app.get("/api/incidents", response_model=List[IncidentOut])
def list_incidents(risk_level: str | None = None, camera_code: str | None = None, limit: int = 50, db: Session = Depends(get_db)):
    q = db.query(Incident)
    if risk_level and risk_level.upper() in ("LOW", "MEDIUM", "HIGH"):
        q = q.filter(Incident.risk_level == risk_level.upper())
    if camera_code:
        q = q.filter(Incident.camera_code == camera_code)
    rows = q.order_by(Incident.created_at.desc()).limit(limit).all()
    return [
        IncidentOut(
            id=r.id,
            incident_code=r.incident_code,
            camera_code=r.camera_code,
            global_track_id=r.global_track_id,
            object_class=r.object_class,
            zone_name=r.zone_name,
            activity_type=r.activity_type,
            risk_level=r.risk_level,
            risk_score=r.risk_score,
            confidence=r.confidence,
            description=r.description,
            ai_vision_analysis=r.ai_vision_analysis,
            ai_tactical_brief=r.ai_tactical_brief,
            ai_model_used=r.ai_model_used,
            ai_verdict=r.ai_verdict or "NEEDS_VERIFICATION",
            ai_real_risk_score=r.ai_real_risk_score if r.ai_real_risk_score is not None else r.risk_score,
            ai_false_alarm_pct=r.ai_false_alarm_pct or 0,
            ai_distraction_pct=r.ai_distraction_pct or 0,
            ai_intelligence=json.loads(r.ai_intelligence_json) if r.ai_intelligence_json else None,
            status=r.status,
            acknowledged_by=r.acknowledged_by,
            keyframe_url=f"/evidence/{r.keyframe_path}" if r.keyframe_path else None,
            clip_url=f"/evidence/{r.clip_path}" if r.clip_path else None,
            evidence_id=r.evidence_id,
            created_at=r.created_at,
        )
        for r in rows
    ]


@app.get("/api/incidents/{incident_id}/replay")
async def replay_incident_mjpeg(incident_id: int, db: Session = Depends(get_db)):
    inc = db.query(Incident).filter(Incident.id == incident_id).first()
    if not inc or not inc.clip_path:
        raise HTTPException(status_code=404, detail="Clip not found")
    clip_file = settings.evidence_dir / inc.clip_path
    if not clip_file.exists():
        raise HTTPException(status_code=404, detail="Clip file missing on disk")

    async def clip_generator():
        cap = cv2.VideoCapture(str(clip_file))
        try:
            while True:
                ok, frame = cap.read()
                if not ok:
                    cap.set(cv2.CAP_PROP_POS_FRAMES, 0)
                    await asyncio.sleep(0.3)
                    continue
                ok_jpg, buf = cv2.imencode(".jpg", frame, [int(cv2.IMWRITE_JPEG_QUALITY), 85])
                if ok_jpg:
                    yield (b"--frame\r\nContent-Type: image/jpeg\r\n\r\n" + buf.tobytes() + b"\r\n")
                await asyncio.sleep(0.12)
        finally:
            cap.release()

    return StreamingResponse(clip_generator(), media_type="multipart/x-mixed-replace; boundary=frame")


@app.patch("/api/incidents/{incident_id}/status")
def update_incident_status(incident_id: int, payload: IncidentStatusUpdate, db: Session = Depends(get_db)):
    inc = db.query(Incident).filter(Incident.id == incident_id).first()
    if not inc:
        raise HTTPException(status_code=404, detail="Incident not found")
    inc.status = payload.status
    inc.acknowledged_by = payload.acknowledged_by
    db.commit()
    return {"id": inc.id, "status": inc.status, "acknowledged_by": inc.acknowledged_by}


@app.post("/api/incidents/{incident_id}/reanalyze")
async def reanalyze_incident_with_ollama(incident_id: int, mode: str = "fast", db: Session = Depends(get_db)):
    inc = db.query(Incident).filter(Incident.id == incident_id).first()
    if not inc:
        raise HTTPException(status_code=404, detail="Incident not found")
    kf_bytes = None
    if inc.keyframe_path:
        clean_name = inc.keyframe_path.replace("_keyframe.jpg", "_clean.jpg")
        p_clean = settings.evidence_dir / clean_name
        p_kf = settings.evidence_dir / inc.keyframe_path
        if p_clean.exists():
            kf_bytes = p_clean.read_bytes()
        elif p_kf.exists():
            kf_bytes = p_kf.read_bytes()

    vision_txt, brief_txt, model_used, dossier = await ollama_advisor.analyze_incident(
        camera_code=inc.camera_code,
        zone_name=inc.zone_name,
        activity_type=inc.activity_type,
        risk_level=inc.risk_level,
        risk_score=inc.risk_score,
        confidence=inc.confidence,
        description=inc.description,
        keyframe_bytes=kf_bytes,
        mode=mode,
    )
    inc.ai_vision_analysis = vision_txt
    inc.ai_tactical_brief = brief_txt
    inc.ai_model_used = model_used
    inc.ai_verdict = dossier.get("verdict", "NEEDS_VERIFICATION")
    inc.ai_real_risk_score = dossier.get("real_risk_score", inc.risk_score)
    inc.ai_false_alarm_pct = dossier.get("false_alarm_pct", 0)
    inc.ai_distraction_pct = dossier.get("distraction_pct", 0)
    inc.ai_intelligence_json = json.dumps(dossier)
    db.commit()
    return {
        "incident_id": inc.id,
        "ai_vision_analysis": vision_txt,
        "ai_tactical_brief": brief_txt,
        "ai_model_used": model_used,
        "ai_verdict": inc.ai_verdict,
        "ai_real_risk_score": inc.ai_real_risk_score,
        "ai_false_alarm_pct": inc.ai_false_alarm_pct,
        "ai_distraction_pct": inc.ai_distraction_pct,
        "ai_intelligence": dossier,
    }


@app.get("/api/alerts", response_model=List[AlertOut])
def list_alerts(unacknowledged_only: bool = False, limit: int = 50, db: Session = Depends(get_db)):
    q = db.query(Alert)
    if unacknowledged_only:
        q = q.filter(Alert.acknowledged.is_(False))
    return q.order_by(Alert.created_at.desc()).limit(limit).all()


@app.post("/api/alerts/{alert_id}/acknowledge")
async def acknowledge_alert(alert_id: int, payload: AlertAckRequest, db: Session = Depends(get_db)):
    alert = db.query(Alert).filter(Alert.id == alert_id).first()
    if not alert:
        raise HTTPException(status_code=404, detail="Alert not found")
    alert.acknowledged = True
    alert.acknowledged_by = payload.acknowledged_by
    alert.acknowledged_at = datetime.now(timezone.utc)
    db.commit()
    await alert_hub.broadcast("alert_acknowledged", {"id": alert.id, "acknowledged_by": alert.acknowledged_by})
    return {"id": alert.id, "acknowledged": True, "acknowledged_by": alert.acknowledged_by}


@app.get("/api/blockchain/evidence", response_model=List[EvidenceOut])
def list_evidence_ledger(limit: int = 50, db: Session = Depends(get_db)):
    rows = db.query(EvidenceLedger).order_by(EvidenceLedger.block_number.desc()).limit(limit).all()
    return [
        EvidenceOut(
            id=r.id,
            evidence_id=r.evidence_id,
            incident_code=r.incident_code,
            camera_code=r.camera_code,
            tx_id=r.tx_id,
            block_number=r.block_number,
            prev_block_hash=r.prev_block_hash,
            block_hash=r.block_hash,
            merkle_root=r.merkle_root,
            video_sha256=r.video_sha256,
            frame_sha256=r.frame_sha256,
            metadata_sha256=r.metadata_sha256,
            fabric_channel=r.fabric_channel,
            fabric_chaincode=r.fabric_chaincode,
            fabric_mode=r.fabric_mode,
            verified_count=r.verified_count,
            tamper_status=r.tamper_status,
            anchored_at=r.anchored_at,
            payload=json.loads(r.payload_json),
        )
        for r in rows
    ]


@app.post("/api/blockchain/verify")
def verify_blockchain_evidence(req: EvidenceVerifyRequest, db: Session = Depends(get_db)):
    try:
        return evidence_service.verify_evidence(
            db,
            req.evidence_id,
            simulate_tamper=req.simulate_tamper,
            custom_video_sha256=req.custom_video_sha256,
        )
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc))


@app.post("/api/blockchain/verify-upload")
async def verify_uploaded_evidence_file(evidence_id: str = Form(...), file: UploadFile = File(...), db: Session = Depends(get_db)):
    import hashlib
    data = await file.read()
    sha = hashlib.sha256(data).hexdigest()
    try:
        return evidence_service.verify_evidence(db, evidence_id, custom_video_sha256=sha)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc))


@app.get("/api/stats/summary")
def get_stats_summary(db: Session = Depends(get_db)):
    total_inc = db.query(Incident).count()
    high_inc = db.query(Incident).filter(Incident.risk_level == "HIGH").count()
    med_inc = db.query(Incident).filter(Incident.risk_level == "MEDIUM").count()
    low_inc = db.query(Incident).filter(Incident.risk_level == "LOW").count()
    unack_alerts = db.query(Alert).filter(Alert.acknowledged.is_(False)).count()
    total_blocks = db.query(EvidenceLedger).count()
    tampered_blocks = db.query(EvidenceLedger).filter(EvidenceLedger.tamper_status == "TAMPERED").count()
    return {
        "total_incidents": total_inc,
        "risk_breakdown": {"HIGH": high_inc, "MEDIUM": med_inc, "LOW": low_inc},
        "unacknowledged_alerts": unack_alerts,
        "blockchain_blocks": total_blocks,
        "tampered_evidence_count": tampered_blocks,
        "total_cameras": db.query(Camera).count(),
    }


@app.websocket("/ws/live")
async def websocket_live(ws: WebSocket):
    await alert_hub.connect(ws)
    try:
        while True:
            await ws.receive_text()
    except WebSocketDisconnect:
        await alert_hub.disconnect(ws)
