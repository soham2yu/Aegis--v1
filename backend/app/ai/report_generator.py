import base64
from collections import Counter
from datetime import datetime, timedelta, timezone
from typing import List, Optional
import httpx
from sqlalchemy.orm import Session

from app.ai.ollama_advisor import OllamaTacticalAdvisor, _downscale_jpeg_for_vlm
from app.config import settings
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

    # Build a plain-English summary of what happened on this camera
    if live_summary_lines:
        plain_summary = " ".join(live_summary_lines)
    elif obs:
        top_beh, _ = behavior_counts.most_common(1)[0]
        readable_top = BEHAVIOR_READABLE.get(top_beh, top_beh.lower())
        extras = []
        if phone_sightings > 0:
            extras.append("holding/using a mobile phone")
        if bag_sightings > 0:
            extras.append("carrying a bag")
        extra_txt = (f" Also observed {', '.join(extras)}.") if extras else ""
        plain_summary = (
            f"Over the last {minutes} min on {cam.camera_code} ({cam.name}), "
            f"{len(unique_tracks)} person(s) were tracked for up to {max_dwell:.0f}s, "
            f"mostly {readable_top}.{extra_txt} "
            f"Recorded incidents: {len(incidents)}."
        )
    else:
        plain_summary = f"No person activity recorded on {cam.camera_code} in the last {minutes} minutes. Area is clear."

    # Deduplicate consecutive identical behavior observations into clean readable timeline steps
    timeline = []
    prev_sig = None
    for o in obs[:50]:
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
        if len(timeline) >= 15:
            break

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
        "timeline": timeline,
    }


async def generate_camera_report(
    db: Session,
    camera_code: str,
    advisor: OllamaTacticalAdvisor,
    latest_jpeg: Optional[bytes],
    live_summary_lines: Optional[List[str]] = None,
    minutes: int = 30,
) -> dict:
    analytics = build_camera_analytics(db, camera_code, minutes=minutes, live_summary_lines=live_summary_lines)
    status = await advisor.refresh_status()
    model_used = "AEGIS Live Telemetry"
    ai_scene_summary = ""

    vision_model = status.get("vision_model")
    text_model = status.get("text_model")

    if status.get("online") and (vision_model or text_model):
        try:
            timeline_txt = "\n".join(f"- {t['sentence']}" for t in analytics["timeline"][:8]) or "- Area clear"
            prompt = (
                f"You are AEGIS Surveillance AI looking at {analytics['camera_code']} ({analytics['camera_name']}).\n"
                f"Recent tracked activity:\n{timeline_txt}\n\n"
                f"In 3 clear, plain-English sentences: (1) Describe what the person(s) in the camera image look like and what they are doing right now, "
                f"(2) explain how they have been moving/behaving, and (3) state whether anything looks suspicious or normal."
            )
            payload = {
                "model": vision_model if (vision_model and latest_jpeg) else (text_model or vision_model),
                "stream": False,
                "keep_alive": "10m",
                "messages": [{"role": "user", "content": prompt}],
                "options": {"temperature": 0.2, "num_predict": 200},
            }
            if vision_model and latest_jpeg:
                small = _downscale_jpeg_for_vlm(latest_jpeg, settings.ollama_max_image_width)
                payload["messages"][0]["images"] = [base64.b64encode(small).decode("ascii")]

            async with httpx.AsyncClient(timeout=settings.ollama_timeout_sec) as client:
                r = await client.post(f"{advisor.base_url}/api/chat", json=payload)
                if r.status_code == 200:
                    ai_scene_summary = r.json().get("message", {}).get("content", "").strip()
                    model_used = payload["model"]
        except Exception:
            ai_scene_summary = ""

    if not ai_scene_summary:
        ai_scene_summary = analytics["plain_summary"]

    return {
        **analytics,
        "ai_model_used": model_used,
        "ai_scene_summary": ai_scene_summary,
    }
