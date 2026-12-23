import asyncio
import json
import logging
import uuid
from datetime import datetime, timezone
from typing import Any, Dict, Set
from fastapi import WebSocket
from sqlalchemy.orm import Session

from app.db.models import Alert

logger = logging.getLogger("aegis.alerts")


class AlertHub:
    """Manages live WebSocket connections and dispatches real-time tactical alerts."""

    def __init__(self):
        self._connections: Set[WebSocket] = set()
        self._lock = asyncio.Lock()

    async def connect(self, ws: WebSocket):
        await ws.accept()
        async with self._lock:
            self._connections.add(ws)
        logger.info("Command Dashboard WebSocket connected (%d active)", len(self._connections))

    async def disconnect(self, ws: WebSocket):
        async with self._lock:
            self._connections.discard(ws)

    async def broadcast(self, event_type: str, payload: Dict[str, Any]):
        message = json.dumps(
            {
                "type": event_type,
                "timestamp": datetime.now(timezone.utc).isoformat(),
                "data": payload,
            },
            default=str,
        )
        async with self._lock:
            targets = list(self._connections)

        dead = []
        for ws in targets:
            try:
                await ws.send_text(message)
            except Exception:
                dead.append(ws)
        if dead:
            async with self._lock:
                for ws in dead:
                    self._connections.discard(ws)


def route_recipient_unit(activity_type: str, risk_level: str) -> str:
    if activity_type == "UNATTENDED_OBJECT":
        return "EOD_BOMB_DISPOSAL_SQUAD"
    if activity_type == "FIRE_OR_SMOKE_DETECTED":
        return "FIRE_AND_EMERGENCY_UNIT"
    if activity_type == "CAMERA_TAMPERING":
        return "TECHNICAL_SECURITY_UNIT"
    if activity_type in ("RAPID_COLLAPSE", "PERSON_DOWN"):
        return "QRF_AND_MEDICAL_TEAM"
    if activity_type in (
        "ALTERCATION_SUSPECTED", "WEAPON_DETECTED", "TAILGATING_SUSPECTED",
        "THEFT_SNATCH_AND_RUN", "SURRENDER_OR_HOLDUP", "BREAK_IN_PRYING",
        "MASKED_SUSPECT_DETECTED", "OBJECT_DISPLACEMENT_THEFT",
    ):
        return "QRF_RAPID_RESPONSE_TEAM"
    if activity_type in ("PICKPOCKET_PROXIMITY", "CONCEALMENT_SUSPECTED", "PROLONGED_CASING", "FLEEING_SCENE"):
        return "SECURITY_INTERCEPTION_PATROL"
    if risk_level == "HIGH":
        return "QRF_RAPID_RESPONSE_TEAM"
    if risk_level == "MEDIUM":
        return "SECTOR_COMMAND_DUTY_OFFICER"
    return "PERIMETER_PATROL_SENTRY"


def create_alert_record(
    db: Session,
    *,
    incident_id: int,
    camera_code: str,
    risk_level: str,
    activity_type: str,
    zone_name: str,
    description: str,
) -> Alert:
    alert_code = f"ALT-{uuid.uuid4().hex[:8].upper()}"
    unit = route_recipient_unit(activity_type, risk_level)
    title = f"[{risk_level}] {activity_type.replace('_', ' ')} — {camera_code} ({zone_name})"
    alert = Alert(
        alert_code=alert_code,
        incident_id=incident_id,
        camera_code=camera_code,
        severity=risk_level,
        title=title,
        message=description,
        recipient_unit=unit,
        acknowledged=False,
    )
    db.add(alert)
    db.commit()
    db.refresh(alert)
    return alert
