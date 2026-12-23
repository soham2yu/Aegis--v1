from datetime import datetime
from typing import Any, List, Optional
from pydantic import BaseModel, Field


class ZoneSchema(BaseModel):
    zone_id: str
    name: str
    sensitivity: str = Field(default="RESTRICTED", pattern="^(CRITICAL|RESTRICTED|MONITORED)$")
    polygon: List[List[float]]


class CameraCreate(BaseModel):
    camera_code: str
    name: str
    location: str
    sector: str = "ALPHA"
    source_type: str = Field(default="webcam", pattern="^(webcam|phone_ip|rtsp|video_file|browser_uplink)$")
    source_uri: str
    night_vision_enhance: bool = True
    zones: List[ZoneSchema] = Field(default_factory=list)


class CameraTestRequest(BaseModel):
    source_type: str = Field(pattern="^(webcam|phone_ip|rtsp)$")
    source_uri: str


class CameraZonesUpdate(BaseModel):
    zones: List[ZoneSchema]


class CameraOut(BaseModel):
    id: int
    camera_code: str
    name: str
    location: str
    sector: str
    source_type: str
    source_uri: str
    status: str
    fps: float
    resolution: str
    night_vision_enhance: bool
    zones: List[ZoneSchema] = Field(default_factory=list)
    active_tracks: int = 0
    current_fps: float = 0.0
    night_mode: bool = False
    error_message: Optional[str] = None


class IncidentOut(BaseModel):
    id: int
    incident_code: str
    camera_code: str
    global_track_id: str
    object_class: str
    zone_name: str
    activity_type: str
    risk_level: str
    risk_score: int
    confidence: float
    description: str
    ai_vision_analysis: Optional[str] = None
    ai_tactical_brief: Optional[str] = None
    ai_model_used: Optional[str] = None
    ai_verdict: Optional[str] = "NEEDS_VERIFICATION"
    ai_real_risk_score: Optional[int] = 0
    ai_false_alarm_pct: Optional[int] = 0
    ai_distraction_pct: Optional[int] = 0
    ai_intelligence: Optional[dict[str, Any]] = None
    status: str
    acknowledged_by: Optional[str] = None
    keyframe_url: Optional[str] = None
    clip_url: Optional[str] = None
    evidence_id: Optional[str] = None
    created_at: datetime


class IncidentStatusUpdate(BaseModel):
    status: str = Field(pattern="^(ACTIVE|ACKNOWLEDGED|RESOLVED|FALSE_POSITIVE)$")
    acknowledged_by: Optional[str] = "DUTY_OFFICER"


class AlertOut(BaseModel):
    id: int
    alert_code: str
    incident_id: int
    camera_code: str
    severity: str
    title: str
    message: str
    recipient_unit: str
    acknowledged: bool
    acknowledged_by: Optional[str] = None
    acknowledged_at: Optional[datetime] = None
    created_at: datetime


class AlertAckRequest(BaseModel):
    acknowledged_by: str = "COL. R. SHARMA (DUTY OFFICER)"


class EvidenceOut(BaseModel):
    id: int
    evidence_id: str
    incident_code: str
    camera_code: str
    tx_id: str
    block_number: int
    prev_block_hash: str
    block_hash: str
    merkle_root: str
    video_sha256: str
    frame_sha256: str
    metadata_sha256: str
    fabric_channel: str
    fabric_chaincode: str
    fabric_mode: str
    verified_count: int
    tamper_status: str
    anchored_at: datetime
    payload: Optional[dict[str, Any]] = None


class EvidenceVerifyRequest(BaseModel):
    evidence_id: str
    simulate_tamper: bool = False
    custom_video_sha256: Optional[str] = None


class CameraQuestionRequest(BaseModel):
    question: str = Field(min_length=2, max_length=500)
    mode: str = Field(default="fast", pattern="^(fast|vision)$")
