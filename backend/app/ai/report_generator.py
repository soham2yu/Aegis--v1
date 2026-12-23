from collections import Counter
from datetime import datetime, timedelta, timezone
from typing import List, Optional
from sqlalchemy.orm import Session

from app.ai.intelligence_engine import evaluate_real_vs_fake_and_distraction
from app.ai.ollama_advisor import OllamaTacticalAdvisor
from app.db.models import BehaviorObservation, Camera, Incident


BEHAVIOR_READABLE = {
    "STANDING": "standing/seated upright",
    "WALKING": "walking or moving normally",
    "SPRINTING": "moving rapidly / sprinting",
    "LOITERING": "staying stationary / loitering",
    "PACING_ERRATIC": "pacing back and forth",
    "CROUCHING": "crouching or ducking low",
    "HANDS_RAISED": "holding both hands raised",
    "HAND_RAISED": "raising a hand",
    "ARM_EXTENDED": "extending an arm outward",
    "LEANING_LOW": "leaning forward closely",
    "PERSON_DOWN": "lying down / collapsed",
}


def build_camera_analytics(
    db: Session,
    camera_code: str,
    minutes: int = 30,
    live_summary_lines: Optional[List[str]] = None,
    active_tracks: Optional[List[dict]] = None,
    clean_jpeg: Optional[bytes] = None,
) -> dict:
    cam = db.query(Camera).filter(Camera.camera_code == camera_code).first()
    if not cam:
        raise ValueError(f"Camera {camera_code} not found")

    since = datetime.now(timezone.utc) - timedelta(minutes=minutes)
    obs = (
        db.query(BehaviorObservation)
        .filter(
            BehaviorObservation.camera_code == camera_code,
            BehaviorObservation.observed_at >= since,
        )
        .order_by(BehaviorObservation.observed_at.desc())
        .all()
    )
    incidents = (
        db.query(Incident)
        .filter(
            Incident.camera_code == camera_code,
            Incident.created_at >= since,
        )
        .order_by(Incident.created_at.desc())
        .all()
    )

    behavior_counts = Counter(o.behavior_label for o in obs)
    unique_tracks = {o.global_track_id for o in obs}
    phone_sightings = sum(1 for o in obs if o.has_phone)
    bag_sightings = sum(1 for o in obs if o.has_bag)
    max_dwell = max((o.dwell_seconds for o in obs), default=0.0)
    risk_counts = Counter(i.risk_level for i in incidents)

    if live_summary_lines:
        plain_summary = " ".join(live_summary_lines)
    elif obs:
        top_beh, _ = behavior_counts.most_common(1)[0]
        readable_top = BEHAVIOR_READABLE.get(top_beh, top_beh.lower())
        extras = []
        if phone_sightings > 0:
            extras.append("holding/using a confirmed mobile phone")
        if bag_sightings > 0:
            extras.append("carrying a bag")
        extra_txt = (f" Also observed {', '.join(extras)}.") if extras else ""
        plain_summary = (
            f"Over the last {minutes} min on {cam.camera_code} ({cam.name}), "
            f"{len(unique_tracks)} person(s) were tracked for up to {max_dwell:.0f}s, "
            f"mostly {readable_top}.{extra_txt} Recorded incidents: {len(incidents)}."
        )
    else:
        plain_summary = f"No person activity recorded on {cam.camera_code} in the last {minutes} minutes. Area is clear."

    timeline = []
    prev_sig = None
    for o in obs[:60]:
        sig = (o.global_track_id, o.behavior_label, o.has_phone, o.has_bag)
        if sig != prev_sig:
            beh_txt = BEHAVIOR_READABLE.get(o.behavior_label, o.behavior_label.lower())
            items = []
            if o.has_phone:
                items.append("with mobile phone")
            if o.has_bag:
                items.append("with bag")
            item_txt = f" ({', '.join(items)})" if items else ""
            timeline.append(
                {
                    "time": o.observed_at.isoformat(),
                    "track_id": o.global_track_id,
                    "behavior": o.behavior_label,
                    "sentence": f"{o.global_track_id} was {beh_txt}{item_txt} in {o.zone_name or 'camera view'} ({o.dwell_seconds:.0f}s).",
                }
            )
            prev_sig = sig
        if len(timeline) >= 20:
            break

    # Instant heuristic pre-intelligence even before calling Ollama
    pre = evaluate_real_vs_fake_and_distraction(
        tracks=active_tracks or [],
        frame_bytes=clean_jpeg,
        recent_timeline=timeline,
        camera_code=camera_code,
    )

    return {
        "camera_code": cam.camera_code,
        "camera_name": cam.name,
        "location": cam.location,
        "sector": cam.sector,
        "window_minutes": minutes,
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "plain_summary": plain_summary,
        "unique_entities_observed": len(unique_tracks),
        "total_observations": len(obs),
        "behavior_breakdown": dict(behavior_counts),
        "suspicious_indicators": {
            "phone_sightings": phone_sightings,
            "bag_sightings": bag_sightings,
            "max_dwell_seconds": round(max_dwell, 1),
        },
        "incident_summary": {
            "total": len(incidents),
            "risk_breakdown": dict(risk_counts),
        },
        "pre_assessment": {
            "verdict": pre.verdict,
            "real_risk_score": pre.real_risk_score,
            "false_alarm_pct": pre.false_alarm_pct,
            "distraction_pct": pre.distraction_pct,
            "scene_anomaly_score": pre.scene_anomaly_score,
            "threat_chains": pre.threat_chains,
            "distraction_flags": pre.distraction_flags,
            "recon_flags": pre.recon_flags,
            "camera_integrity": (
                {
                    "status": pre.camera_integrity.status,
                    "brightness": pre.camera_integrity.brightness,
                    "blur_score": pre.camera_integrity.blur_score,
                    "glare_pct": pre.camera_integrity.glare_pct,
                    "note": pre.camera_integrity.note,
                }
                if pre.camera_integrity
                else None
            ),
        },
        "timeline": timeline,
    }


async def generate_camera_report(
    db: Session,
    camera_code: str,
    advisor: OllamaTacticalAdvisor,
    clean_jpeg: Optional[bytes],
    live_summary_lines: Optional[List[str]] = None,
    active_tracks: Optional[List[dict]] = None,
    minutes: int = 30,
    mode: str = "fast",
) -> dict:
    analytics = build_camera_analytics(
        db,
        camera_code,
        minutes=minutes,
        live_summary_lines=live_summary_lines,
        active_tracks=active_tracks,
        clean_jpeg=clean_jpeg,
    )
    dossier, model_used = await advisor.analyze_deep(
        camera_code=analytics["camera_code"],
        camera_name=analytics["camera_name"],
        zone_name="Active Field of View",
        zone_sensitivity="OPEN_PERIMETER",
        activity_type="",
        risk_score=analytics["pre_assessment"]["real_risk_score"],
        confidence=max((float(t.get("confidence", 0)) for t in (active_tracks or [])), default=0.7),
        dwell_seconds=analytics["suspicious_indicators"]["max_dwell_seconds"],
        cameras_count=max((len(t.get("cameras_visited", [])) for t in (active_tracks or [])), default=1),
        description=analytics["plain_summary"],
        tracks=active_tracks or [],
        recent_timeline=analytics["timeline"],
        keyframe_bytes=clean_jpeg,
        mode=mode,
    )
    return {
        **analytics,
        "ai_model_used": model_used,
        "ai_scene_summary": dossier["behavior_and_intent"],
        "intelligence": dossier,
    }
