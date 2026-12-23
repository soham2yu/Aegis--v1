import asyncio
import base64
import json
import logging
import re
from typing import Any, Dict, List, Optional, Tuple
import cv2
import httpx
import numpy as np

from app.ai.intelligence_engine import PreIntelligenceAssessment, evaluate_real_vs_fake_and_distraction
from app.config import settings

logger = logging.getLogger("aegis.ai.ollama")

VALID_VERDICTS = {"REAL_RISK", "DISTRACTION_SUSPECTED", "FAKE_OR_BENIGN", "NEEDS_VERIFICATION"}


def _downscale_jpeg_for_vlm(jpeg_bytes: bytes, max_width: int = 640, quality: int = 88) -> bytes:
    """Resizes keyframe JPEG cleanly while keeping hands, phones, clothing, and background crisp."""
    arr = np.frombuffer(jpeg_bytes, dtype=np.uint8)
    img = cv2.imdecode(arr, cv2.IMREAD_COLOR)
    if img is None:
        return jpeg_bytes
    h, w = img.shape[:2]
    if w > max_width:
        new_h = max(1, int(round(h * (max_width / float(w)))))
        img = cv2.resize(img, (max_width, new_h), interpolation=cv2.INTER_AREA)
    ok, buf = cv2.imencode(".jpg", img, [int(cv2.IMWRITE_JPEG_QUALITY), quality])
    return buf.tobytes() if ok else jpeg_bytes


def _extract_json_block(text: str) -> Optional[Dict[str, Any]]:
    """Extracts a JSON object from raw LLM output (supports markdown fences and minor prose wrapping)."""
    if not text:
        return None
    cleaned = text.strip()
    fence = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", cleaned, flags=re.DOTALL)
    candidate = fence.group(1) if fence else cleaned
    if not candidate.startswith("{"):
        start = candidate.find("{")
        end = candidate.rfind("}")
        if start != -1 and end > start:
            candidate = candidate[start : end + 1]
    try:
        parsed = json.loads(candidate)
        return parsed if isinstance(parsed, dict) else None
    except Exception:
        # Self-repair common small-LLM JSON flaws (trailing commas, smart quotes)
        repaired = re.sub(r",\s*([}\]])", r"\1", candidate)
        repaired = repaired.replace("\u201c", '"').replace("\u201d", '"').replace("\u2019", "'")
        try:
            parsed = json.loads(repaired)
            return parsed if isinstance(parsed, dict) else None
        except Exception:
            return None


def _normalize_text(val: Any, fallback: str) -> str:
    if isinstance(val, list):
        joined = ", ".join(str(x).strip() for x in val if str(x).strip())
        return joined if joined else fallback
    if isinstance(val, str) and val.strip():
        return val.strip()
    return fallback


def _normalize_list(val: Any, fallback: List[str]) -> List[str]:
    if isinstance(val, list):
        out = [str(x).strip() for x in val if str(x).strip()]
        return out if out else fallback
    if isinstance(val, str) and val.strip():
        return [val.strip()]
    return fallback


def _clamp_int(val: Any, fallback: int) -> int:
    try:
        return max(0, min(100, int(round(float(val)))))
    except Exception:
        return fallback


def _merge_with_fallback(
    parsed: Optional[Dict[str, Any]],
    pre: PreIntelligenceAssessment,
    *,
    camera_code: str,
    zone_name: str,
    activity_type: str,
    description: str,
    tracks: List[dict],
    raw_text: str = "",
) -> Dict[str, Any]:
    """Combines Ollama VLM JSON output with deterministic heuristic evidence into a complete dossier."""
    p = parsed or {}
    verdict = str(p.get("verdict") or pre.verdict).upper().strip()
    if verdict not in VALID_VERDICTS:
        verdict = pre.verdict

    # Fuse VLM probability with heuristic pre-score to prevent hallucinated extremes
    real_score = _clamp_int(
        0.55 * float(p.get("real_risk_score", pre.real_risk_score)) + 0.45 * pre.real_risk_score,
        pre.real_risk_score,
    )
    false_alarm_pct = _clamp_int(
        0.55 * float(p.get("false_alarm_pct", pre.false_alarm_pct)) + 0.45 * pre.false_alarm_pct,
        pre.false_alarm_pct,
    )
    distraction_pct = _clamp_int(
        0.55 * float(p.get("distraction_pct", pre.distraction_pct)) + 0.45 * pre.distraction_pct,
        pre.distraction_pct,
    )

    # Guardrail: never silently downgrade critical physical/tamper threats or active multi-stage attack chains
    critical_acts = {
        "WEAPON_DETECTED", "PERIMETER_BREACH", "RAPID_COLLAPSE",
        "ALTERCATION_SUSPECTED", "TAILGATING_SUSPECTED", "CAMERA_TAMPERING",
        "THEFT_SNATCH_AND_RUN", "OBJECT_DISPLACEMENT_THEFT", "SURRENDER_OR_HOLDUP",
        "BREAK_IN_PRYING", "FIRE_OR_SMOKE_DETECTED", "MASKED_SUSPECT_DETECTED",
    }
    if (activity_type in critical_acts or pre.threat_chains) and real_score < 50 and pre.real_risk_score >= 55:
        verdict = "REAL_RISK" if pre.threat_chains else "NEEDS_VERIFICATION"
        real_score = max(real_score, pre.real_risk_score - 8)
    # Guardrail: keep fake/benign probability consistent when both model and pre-screen agree it's benign
    if verdict == "FAKE_OR_BENIGN" and real_score <= 30 and false_alarm_pct < 60:
        false_alarm_pct = max(false_alarm_pct, pre.false_alarm_pct, 65)

    # Start with verified deterministic evidence first so a small LLM never flips benign/threat cues
    ev_for: List[str] = list(pre.evidence_for_threat)
    ev_against: List[str] = list(pre.evidence_against_threat)
    for item in _normalize_list(p.get("evidence_for_threat"), []):
        low = item.lower()
        if any(neg in low for neg in ("no threat", "not posing a threat", "no weapon", "no phone", "benign", "harmless", "normal posture")):
            if item not in ev_against:
                ev_against.append(item)
        elif item not in ev_for:
            ev_for.append(item)
    for item in _normalize_list(p.get("evidence_against_threat"), []):
        if item not in ev_against:
            ev_against.append(item)

    default_actions = _default_actions_for_verdict(verdict, activity_type, camera_code, zone_name)
    actions = _normalize_list(p.get("recommended_actions"), default_actions)

    default_scene = (
        f"Camera {camera_code} ({zone_name}) optical check: {pre.camera_integrity.note if pre.camera_integrity else 'Live stream active'}. "
        f"Active tracked targets: {len(tracks)}."
    )
    person_lines = [t.get("summary") for t in tracks if t.get("object_class") == "person" and t.get("summary")]
    default_person = " ".join(person_lines) if person_lines else "No person clearly identified in the current frame."
    obj_list = [f"{t.get('object_class', 'object')} ({int(float(t.get('confidence', 0)) * 100)}%)" for t in tracks if t.get("object_class") != "person"]
    default_objects = ", ".join(obj_list) if obj_list else "No standalone vehicles, bags, phones, or weapons confirmed by YOLO11m."

    default_headline = {
        "REAL_RISK": f"Genuine Security Threat Suspected on {camera_code} ({zone_name})",
        "DISTRACTION_SUSPECTED": f"Possible Distraction / Split-Attention Activity on {camera_code}",
        "FAKE_OR_BENIGN": f"Likely Benign / False Alarm on {camera_code}",
        "NEEDS_VERIFICATION": f"Ambiguous Event — Visual Verification Advised on {camera_code}",
    }[verdict]

    default_reasoning = (
        f"Verdict classified as {verdict.replace('_', ' ')} (Real Risk: {real_score}/100, False Alarm: {false_alarm_pct}%, "
        f"Distraction: {distraction_pct}%). "
        + ("Supporting threat cues: " + "; ".join(ev_for[:3]) + ". " if ev_for else "")
        + ("Benign/counter cues: " + "; ".join(ev_against[:3]) + "." if ev_against else "")
    )
    default_distraction = (
        "; ".join(pre.distraction_flags + pre.recon_flags)
        if (pre.distraction_flags or pre.recon_flags)
        else "No coordinated decoy, multi-person split-attention, or camera-blinding distraction cues detected."
    )

    # Preserve non-JSON prose from VLM as behavior explanation if JSON parse failed
    prose_fallback = raw_text.strip() if (not parsed and raw_text.strip()) else ""

    return {
        "verdict": verdict,
        "confidence_pct": _clamp_int(p.get("confidence_pct"), max(real_score, false_alarm_pct, 55)),
        "real_risk_score": real_score,
        "false_alarm_pct": false_alarm_pct,
        "distraction_pct": distraction_pct,
        "scene_anomaly_score": pre.scene_anomaly_score,
        "threat_chains": pre.threat_chains,
        "headline": _normalize_text(p.get("headline"), default_headline),
        "scene_environment": _normalize_text(p.get("scene_environment"), default_scene),
        "person_details": _normalize_text(p.get("person_details"), default_person),
        "objects_inventory": _normalize_text(p.get("objects_inventory"), default_objects),
        "behavior_and_intent": _normalize_text(p.get("behavior_and_intent"), prose_fallback or description or default_person),
        "real_vs_fake_reasoning": _normalize_text(p.get("real_vs_fake_reasoning"), default_reasoning),
        "distraction_assessment": _normalize_text(p.get("distraction_assessment"), default_distraction),
        "evidence_for_threat": ev_for or ["No strong hostile indicator verified yet."],
        "evidence_against_threat": ev_against or ["No strong benign counter-indicator recorded."],
        "distraction_flags": pre.distraction_flags,
        "recon_flags": pre.recon_flags,
        "recommended_actions": actions,
        "watch_next": _normalize_text(
            p.get("watch_next"),
            f"Continue monitoring {camera_code} for sudden posture changes, unverified items, or a second person entering the edge of frame.",
        ),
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
    }


def _default_actions_for_verdict(verdict: str, activity_type: str, camera_code: str, zone_name: str) -> List[str]:
    if activity_type == "UNATTENDED_OBJECT" and verdict == "REAL_RISK":
        return [
            f"Maintain 50m standoff cordon around {zone_name} ({camera_code}) and alert EOD team.",
            "Check Cross-Camera Re-ID timeline to trace who left the unattended item and their direction of travel.",
            "Preserve the Hyperledger Fabric evidence clip & hash before moving anything.",
        ]
    if verdict == "REAL_RISK":
        return [
            f"Dispatch nearest QRT / sector sentry to verify {zone_name} ({camera_code}) immediately.",
            "Cross-check adjacent cameras for additional individuals, accomplices, or vehicles.",
            "Keep recording active and prepare escalation to Base Duty Officer if threat persists.",
        ]
    if verdict == "DISTRACTION_SUSPECTED":
        return [
            f"DO NOT tunnel-vision solely on the primary gesture on {camera_code} — immediately scan edges of frame and adjacent cameras.",
            "Verify whether a second person is approaching a restricted zone, blind spot, or camera mount.",
            "Alert sector patrol to inspect both the visible subject and nearby sensitive entry points.",
        ]
    if verdict == "FAKE_OR_BENIGN":
        return [
            f"No urgent dispatch needed for {camera_code}; activity appears consistent with normal/benign movement.",
            "Confirm visually once if unsure, then mark incident FALSE_POSITIVE or RESOLVED to keep alert queue clean.",
            "If this occurs repeatedly, adjust the camera's restricted zone polygon or sensitivity.",
        ]
    return [
        f"Observe live feed on {camera_code} for 10–15 seconds to confirm whether the behavior persists.",
        "Use 'Ask AI' below or inspect lighting/blur if visibility is limited.",
        "Alert local sentry for a routine visual check if the subject enters a restricted zone.",
    ]


def format_dossier_text(dossier: Dict[str, Any]) -> Tuple[str, str]:
    """Formats structured intelligence dossier into (detailed_vision_text, tactical_sop_text)."""
    vision_txt = (
        f"[{dossier['verdict'].replace('_', ' ')} — Real Risk: {dossier['real_risk_score']}/100 | "
        f"False Alarm: {dossier['false_alarm_pct']}% | Distraction: {dossier['distraction_pct']}%]\n"
        f"{dossier['headline']}\n\n"
        f"• Scene & Visibility: {dossier['scene_environment']}\n"
        f"• Person(s) & Posture: {dossier['person_details']}\n"
        f"• Objects Seen: {dossier['objects_inventory']}\n"
        f"• Behavior & Intent: {dossier['behavior_and_intent']}\n"
        f"• Real vs Fake Analysis: {dossier['real_vs_fake_reasoning']}\n"
        f"• Distraction Check: {dossier['distraction_assessment']}"
    )
    sop_txt = "\n".join(f"{i + 1}. {act}" for i, act in enumerate(dossier["recommended_actions"]))
    if dossier.get("watch_next"):
        sop_txt += f"\n\nWatch Next: {dossier['watch_next']}"
    return vision_txt, sop_txt


class OllamaTacticalAdvisor:
    """
    Deep multimodal intelligence advisor powered by local Ollama (`qwen2.5vl:3b`).
    Inspects clean unannotated frames + multi-factor telemetry to distinguish:
    REAL_RISK vs DISTRACTION_SUSPECTED vs FAKE_OR_BENIGN vs NEEDS_VERIFICATION.
    """

    def __init__(self):
        self.base_url = settings.ollama_base_url.rstrip("/")
        self.available_models: list[str] = []
        self.online: bool = False
        self._sem = asyncio.Semaphore(1)

    async def refresh_status(self) -> dict:
        try:
            async with httpx.AsyncClient(timeout=2.5) as client:
                resp = await client.get(f"{self.base_url}/api/tags")
                if resp.status_code == 200:
                    data = resp.json()
                    self.available_models = [m.get("name", "") for m in data.get("models", [])]
                    self.online = True
                    return {
                        "online": True,
                        "models": self.available_models,
                        "vision_model": self._pick_vision_model(),
                        "text_model": self._pick_text_model(),
                    }
        except Exception:
            pass
        self.online = False
        self.available_models = []
        return {"online": False, "models": [], "vision_model": None, "text_model": None}

    async def warmup(self):
        status = await self.refresh_status()
        # Warm up the lightweight text intelligence model (~1 GB RAM) so fast reports & alerts never time out
        warm_model = status.get("text_model") or status.get("vision_model")
        if not (status.get("online") and warm_model):
            return
        try:
            async with httpx.AsyncClient(timeout=settings.ollama_timeout_sec) as client:
                await client.post(
                    f"{self.base_url}/api/chat",
                    json={
                        "model": warm_model,
                        "stream": False,
                        "keep_alive": "15m",
                        "messages": [{"role": "user", "content": "Ready."}],
                        "options": {"num_predict": 1, "num_ctx": 2048},
                    },
                )
            logger.info("Ollama intelligence model %s warmed up in memory.", warm_model)
        except Exception as exc:
            logger.warning("Ollama warmup skipped: %s", exc)

    def _pick_vision_model(self) -> Optional[str]:
        preferred = [settings.ollama_vision_model, "qwen2.5vl:3b", "llava:latest", "llava"]
        for cand in preferred:
            if cand in self.available_models:
                return cand
        for m in self.available_models:
            if "vl" in m.lower() or "llava" in m.lower() or "vision" in m.lower():
                return m
        return None

    def _pick_text_model(self) -> Optional[str]:
        preferred = [settings.ollama_text_model, settings.ollama_fallback_text_model, "qwen2.5:1.5b", "llama3:latest"]
        for cand in preferred:
            if cand in self.available_models:
                return cand
        return self.available_models[0] if self.available_models else None

    async def analyze_deep(
        self,
        *,
        camera_code: str,
        camera_name: str = "",
        zone_name: str = "Active Field of View",
        zone_sensitivity: str = "OPEN_PERIMETER",
        activity_type: str = "",
        risk_score: int = 0,
        confidence: float = 0.0,
        dwell_seconds: float = 0.0,
        cameras_count: int = 1,
        description: str = "",
        tracks: Optional[List[dict]] = None,
        recent_timeline: Optional[List[dict]] = None,
        keyframe_bytes: Optional[bytes] = None,
        mode: str = "fast",
    ) -> Tuple[Dict[str, Any], str]:
        """
        Runs deep intelligence analysis returning (structured_intelligence_dict, model_used).
        - mode="fast": uses lightweight text model (qwen2.5:1.5b) + strict JSON on rich telemetry (~15–25s on CPU, reliable).
        - mode="vision": uses multimodal VLM (qwen2.5vl:3b) on the clean unannotated frame (~90–120s on CPU).
        """
        use_vision = mode.lower() == "vision"
        tracks = tracks or []
        has_phone_obj = any(t.get("has_phone_object") for t in tracks)
        hand_near_ear = any(t.get("hand_near_ear") for t in tracks)

        pre = evaluate_real_vs_fake_and_distraction(
            tracks=tracks,
            activity_type=activity_type or None,
            zone_sensitivity=zone_sensitivity,
            confidence=confidence,
            dwell_seconds=dwell_seconds,
            cameras_count=cameras_count,
            has_phone_object=has_phone_obj,
            hand_near_ear=hand_near_ear,
            frame_bytes=keyframe_bytes,
            recent_timeline=recent_timeline,
            camera_code=camera_code,
        )

        await self.refresh_status()
        vision_model = self._pick_vision_model()
        text_model = self._pick_text_model()

        tracks_txt = "\n".join(
            f"- {t.get('global_track_id')} ({t.get('object_class')}): behavior={t.get('behavior_label')}, "
            f"posture={t.get('posture')}, gaze={t.get('head_yaw')}, scans={t.get('head_scan_transitions', 0)}x, "
            f"move={t.get('movement_dir')}, speed={t.get('speed_norm', 0)}, wrist_spd={t.get('wrist_speed_norm', 0)}, "
            f"fall_vel={t.get('fall_velocity', 0)}, dwell={t.get('dwell_seconds')}s, conf={t.get('confidence')}, "
            f"weapon={t.get('has_weapon', False)}, phone_obj={t.get('has_phone_object')}, "
            f"filming_stance={t.get('front_recording_stance', False)}, hand_near_ear={t.get('hand_near_ear')}, "
            f"bag={t.get('has_bag')}, owner={t.get('owner_track_id') or '-'}, "
            f"wrist_waist={t.get('wrist_near_waist', False)}, posture_dwell={t.get('posture_dwell_seconds', 0)}s"
            for t in tracks
        ) or "- No tracked objects in frame"

        chains_txt = (
            "; ".join(f"{c['chain_type']} ({c['severity']}, {c['confidence']}%): {c['summary']}" for c in pre.threat_chains)
            if pre.threat_chains
            else "None"
        )

        timeline_txt = "\n".join(
            f"- {item.get('sentence', '')}" for item in (recent_timeline or [])[:6]
        ) or "- No prior behavior history"

        honesty_rule = (
            "Describe ONLY actual pixels visible in the attached image plus telemetry. Do NOT guess unseen details."
            if (use_vision and vision_model and keyframe_bytes)
            else "IMPORTANT: You do NOT see raw pixels in fast telemetry mode. Do NOT invent clothing colors, masks, desks, laptops, cups, or objects absent from ACTIVE TRACKS. Rely strictly on YOLO11m/Pose telemetry, threat chains, and optical stats, and mention Visual Scan mode if pixel verification is helpful."
        )

        prompt = (
            f"AEGIS Military Surveillance Intelligence AI. Distinguish REAL_RISK vs FAKE_OR_BENIGN vs DISTRACTION_SUSPECTED vs NEEDS_VERIFICATION.\n"
            f"{honesty_rule}\n\n"
            f"CAM: {camera_code} ({camera_name or zone_name}) | ZONE: {zone_name} ({zone_sensitivity})\n"
            f"EVENT: {activity_type or 'LIVE_SCENE_AUDIT'} | BASE SCORE: {risk_score}/100 | DWELL: {dwell_seconds:.1f}s | CAMS: {cameras_count}\n"
            f"ANOMALY_VS_BASELINE: {pre.scene_anomaly_score}/100 | THREAT_CHAINS: {chains_txt}\n"
            f"SUMMARY: {description or 'Live monitoring check'}\n"
            f"OPTICS: {pre.camera_integrity.status if pre.camera_integrity else 'UNKNOWN'} ({pre.camera_integrity.note if pre.camera_integrity else ''})\n"
            f"PRE-SCREEN: verdict={pre.verdict}, real={pre.real_risk_score}, fake={pre.false_alarm_pct}%, distract={pre.distraction_pct}%\n"
            f"FLAGS: {'; '.join(pre.distraction_flags + pre.recon_flags) or 'None'}\n"
            f"TRACKS:\n{tracks_txt}\n"
            f"TIMELINE:\n{timeline_txt}\n\n"
            f"Return JSON with exact keys:\n"
            f"verdict ('REAL_RISK'|'DISTRACTION_SUSPECTED'|'FAKE_OR_BENIGN'|'NEEDS_VERIFICATION'), "
            f"confidence_pct (0-100), real_risk_score (0-100), false_alarm_pct (0-100), distraction_pct (0-100), "
            f"headline, scene_environment, person_details, objects_inventory (string, not list), "
            f"behavior_and_intent, real_vs_fake_reasoning, distraction_assessment, "
            f"evidence_for_threat (string array of TRUE threat cues only), "
            f"evidence_against_threat (string array of benign cues only), "
            f"recommended_actions (array of 3 concrete operator steps), watch_next."
        )

        parsed = None
        raw_text = ""
        model_used = "AEGIS-Intelligence-Engine (Ollama Offline)"

        if self.online and (vision_model or text_model):
            attach_image = bool(use_vision and vision_model and keyframe_bytes)
            chosen = vision_model if attach_image else (text_model or vision_model)
            req_timeout = settings.ollama_vision_timeout_sec if attach_image else settings.ollama_timeout_sec
            num_predict = settings.ollama_vision_num_predict if attach_image else settings.ollama_num_predict

            payload: Dict[str, Any] = {
                "model": chosen,
                "stream": False,
                "keep_alive": "15m",
                "format": "json",
                "messages": [{"role": "user", "content": prompt}],
                "options": {
                    "temperature": 0.15,
                    "num_ctx": 2048,
                    "num_predict": num_predict,
                },
            }
            if attach_image and keyframe_bytes:
                crisp_jpg = _downscale_jpeg_for_vlm(keyframe_bytes, settings.ollama_max_image_width, quality=85)
                payload["messages"][0]["images"] = [base64.b64encode(crisp_jpg).decode("ascii")]

            try:
                async with self._sem:
                    async with httpx.AsyncClient(timeout=req_timeout) as client:
                        r = await client.post(f"{self.base_url}/api/chat", json=payload)
                        if r.status_code == 200:
                            raw_text = r.json().get("message", {}).get("content", "").strip()
                            parsed = _extract_json_block(raw_text)
                            mode_tag = "Vision Pixel Scan" if attach_image else "Fast Deep Intel"
                            model_used = f"{chosen} ({mode_tag})"
                        else:
                            logger.warning("Ollama HTTP %s during %s analysis", r.status_code, mode)
            except Exception as exc:
                logger.warning("Ollama deep analysis (%s) failed (%s): %r", mode, type(exc).__name__, exc)

        dossier = _merge_with_fallback(
            parsed,
            pre,
            camera_code=camera_code,
            zone_name=zone_name,
            activity_type=activity_type,
            description=description,
            tracks=tracks,
            raw_text=raw_text,
        )
        return dossier, model_used

    async def analyze_incident(
        self,
        *,
        camera_code: str,
        zone_name: str,
        activity_type: str,
        risk_level: str,
        risk_score: int,
        description: str,
        keyframe_bytes: Optional[bytes] = None,
        zone_sensitivity: str = "OPEN_PERIMETER",
        confidence: float = 0.7,
        dwell_seconds: float = 0.0,
        cameras_count: int = 1,
        tracks: Optional[List[dict]] = None,
        mode: str = "fast",
    ) -> Tuple[str, str, str, Dict[str, Any]]:
        """
        Backward-friendly wrapper returning (vision_analysis, tactical_brief, model_used, dossier_dict).
        """
        dossier, model_used = await self.analyze_deep(
            camera_code=camera_code,
            zone_name=zone_name,
            zone_sensitivity=zone_sensitivity,
            activity_type=activity_type,
            risk_score=risk_score,
            confidence=confidence,
            dwell_seconds=dwell_seconds,
            cameras_count=cameras_count,
            description=description,
            tracks=tracks,
            keyframe_bytes=keyframe_bytes,
            mode=mode,
        )
        vision_txt, brief_txt = format_dossier_text(dossier)
        return vision_txt, brief_txt, model_used, dossier

    async def ask_live_question(
        self,
        *,
        camera_code: str,
        question: str,
        clean_frame_bytes: Optional[bytes],
        tracks: Optional[List[dict]] = None,
        recent_timeline: Optional[List[dict]] = None,
        mode: str = "fast",
    ) -> Dict[str, Any]:
        """Answers any follow-up Duty Officer question (fast telemetry or full pixel vision scan)."""
        await self.refresh_status()
        vision_model = self._pick_vision_model()
        text_model = self._pick_text_model()
        tracks = tracks or []
        use_vision = mode.lower() == "vision"

        context = (
            f"Active tracks on {camera_code}: "
            + ("; ".join(t.get("summary", "") for t in tracks) if tracks else "No tracked objects")
            + "\nRecent timeline: "
            + ("; ".join(i.get("sentence", "") for i in (recent_timeline or [])[:6]) or "None")
        )

        if self.online and (vision_model or text_model):
            attach_image = bool(use_vision and vision_model and clean_frame_bytes)
            chosen = vision_model if attach_image else (text_model or vision_model)
            req_timeout = settings.ollama_vision_timeout_sec if attach_image else settings.ollama_timeout_sec
            pixel_note = (
                "Inspect the attached clean image directly and combine with telemetry."
                if attach_image
                else "You are in Fast Telemetry mode (no image attached). Do NOT guess clothing colors or unseen background objects; state clearly if Visual Scan mode is needed for pixel-level details."
            )
            prompt = (
                f"You are AEGIS Surveillance Intelligence AI answering an operator about live camera {camera_code}.\n"
                f"{pixel_note}\n"
                f"Telemetry context:\n{context}\n\n"
                f"Operator Question: {question.strip()}\n"
                f"Answer thoroughly and honestly. Clearly distinguish real security risk, distraction/decoy, or harmless everyday action."
            )
            payload: Dict[str, Any] = {
                "model": chosen,
                "stream": False,
                "keep_alive": "15m",
                "messages": [{"role": "user", "content": prompt}],
                "options": {"temperature": 0.2, "num_ctx": 2048, "num_predict": 320},
            }
            if attach_image and clean_frame_bytes:
                crisp_jpg = _downscale_jpeg_for_vlm(clean_frame_bytes, settings.ollama_max_image_width, quality=85)
                payload["messages"][0]["images"] = [base64.b64encode(crisp_jpg).decode("ascii")]
            try:
                async with self._sem:
                    async with httpx.AsyncClient(timeout=req_timeout) as client:
                        r = await client.post(f"{self.base_url}/api/chat", json=payload)
                        if r.status_code == 200:
                            mode_tag = "Vision Pixel Scan" if attach_image else "Fast Deep Intel"
                            return {
                                "camera_code": camera_code,
                                "question": question,
                                "answer": r.json().get("message", {}).get("content", "").strip(),
                                "model_used": f"{chosen} ({mode_tag})",
                            }
            except Exception as exc:
                logger.warning("Ollama Q&A (%s) failed: %r", mode, exc)

        return {
            "camera_code": camera_code,
            "question": question,
            "answer": (
                f"Ollama AI ({'Vision' if use_vision else 'Fast'}) timed out or is unreachable. Based on live YOLO11m + Pose telemetry on {camera_code}: "
                + ("; ".join(t.get("summary", "") for t in tracks) if tracks else "No person or object is currently detected in view.")
            ),
            "model_used": "AEGIS Telemetry Fallback",
        }
