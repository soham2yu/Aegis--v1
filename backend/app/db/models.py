from datetime import datetime, timezone
from sqlalchemy import (
    Boolean,
    Column,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    String,
    Text,
)
from sqlalchemy.orm import declarative_base, relationship

Base = declarative_base()


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class Camera(Base):
    __tablename__ = "cameras"

    id = Column(Integer, primary_key=True, index=True)
    camera_code = Column(String(32), unique=True, nullable=False, index=True)
    name = Column(String(120), nullable=False)
    location = Column(String(160), nullable=False)
    sector = Column(String(80), nullable=False, default="ALPHA")
    source_type = Column(String(32), nullable=False, default="webcam")  # webcam, phone_ip, rtsp, video_file, browser_uplink
    source_uri = Column(String(512), nullable=False, default="0")
    status = Column(String(32), nullable=False, default="ONLINE")
    fps = Column(Float, nullable=False, default=8.0)
    resolution = Column(String(32), nullable=False, default="640x480")
    night_vision_enhance = Column(Boolean, nullable=False, default=True)
    zones_json = Column(Text, nullable=False, default="[]")
    created_at = Column(DateTime(timezone=True), default=utcnow)

    incidents = relationship("Incident", back_populates="camera", cascade="all, delete-orphan")


class BehaviorObservation(Base):
    __tablename__ = "behavior_observations"

    id = Column(Integer, primary_key=True, index=True)
    camera_code = Column(String(32), nullable=False, index=True)
    global_track_id = Column(String(64), nullable=False, index=True)
    object_class = Column(String(64), nullable=False, default="person")
    behavior_label = Column(String(64), nullable=False, index=True)
    posture = Column(String(64), nullable=False, default="UPRIGHT")
    speed_norm = Column(Float, nullable=False, default=0.0)
    dwell_seconds = Column(Float, nullable=False, default=0.0)
    zone_name = Column(String(120), nullable=True)
    has_phone = Column(Boolean, nullable=False, default=False)
    has_bag = Column(Boolean, nullable=False, default=False)
    details = Column(String(256), nullable=True)
    observed_at = Column(DateTime(timezone=True), default=utcnow, index=True)


class Incident(Base):
    __tablename__ = "incidents"

    id = Column(Integer, primary_key=True, index=True)
    incident_code = Column(String(64), unique=True, nullable=False, index=True)
    camera_id = Column(Integer, ForeignKey("cameras.id", ondelete="CASCADE"), nullable=False)
    camera_code = Column(String(32), nullable=False, index=True)
    global_track_id = Column(String(64), nullable=False, index=True)
    object_class = Column(String(64), nullable=False, default="person")
    zone_name = Column(String(120), nullable=False, default="Active Field of View")
    activity_type = Column(String(64), nullable=False)
    risk_level = Column(String(16), nullable=False, index=True)
    risk_score = Column(Integer, nullable=False)
    confidence = Column(Float, nullable=False)
    description = Column(Text, nullable=False)
    ai_vision_analysis = Column(Text, nullable=True)
    ai_tactical_brief = Column(Text, nullable=True)
    ai_model_used = Column(String(80), nullable=True)
    ai_verdict = Column(String(40), nullable=True, default="NEEDS_VERIFICATION")
    ai_real_risk_score = Column(Integer, nullable=True, default=0)
    ai_false_alarm_pct = Column(Integer, nullable=True, default=0)
    ai_distraction_pct = Column(Integer, nullable=True, default=0)
    ai_intelligence_json = Column(Text, nullable=True)
    status = Column(String(32), nullable=False, default="ACTIVE")
    acknowledged_by = Column(String(120), nullable=True)
    keyframe_path = Column(String(512), nullable=True)
    clip_path = Column(String(512), nullable=True)
    evidence_id = Column(String(64), nullable=True, index=True)
    created_at = Column(DateTime(timezone=True), default=utcnow, index=True)
    updated_at = Column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)

    camera = relationship("Camera", back_populates="incidents")
    alerts = relationship("Alert", back_populates="incident", cascade="all, delete-orphan")


class Alert(Base):
    __tablename__ = "alerts"

    id = Column(Integer, primary_key=True, index=True)
    alert_code = Column(String(64), unique=True, nullable=False, index=True)
    incident_id = Column(Integer, ForeignKey("incidents.id", ondelete="CASCADE"), nullable=False)
    camera_code = Column(String(32), nullable=False, index=True)
    severity = Column(String(16), nullable=False)
    title = Column(String(200), nullable=False)
    message = Column(Text, nullable=False)
    recipient_unit = Column(String(120), nullable=False, default="DUTY_OFFICER_QRF")
    acknowledged = Column(Boolean, nullable=False, default=False)
    acknowledged_by = Column(String(120), nullable=True)
    acknowledged_at = Column(DateTime(timezone=True), nullable=True)
    created_at = Column(DateTime(timezone=True), default=utcnow, index=True)

    incident = relationship("Incident", back_populates="alerts")


class EvidenceLedger(Base):
    __tablename__ = "evidence_ledger"

    id = Column(Integer, primary_key=True, index=True)
    evidence_id = Column(String(64), unique=True, nullable=False, index=True)
    incident_code = Column(String(64), nullable=False, index=True)
    camera_code = Column(String(32), nullable=False)
    tx_id = Column(String(128), unique=True, nullable=False)
    block_number = Column(Integer, nullable=False, index=True)
    prev_block_hash = Column(String(128), nullable=False)
    block_hash = Column(String(128), unique=True, nullable=False)
    merkle_root = Column(String(128), nullable=False)
    video_sha256 = Column(String(128), nullable=False)
    frame_sha256 = Column(String(128), nullable=False)
    metadata_sha256 = Column(String(128), nullable=False)
    signature_ecdsa = Column(Text, nullable=False)
    public_key_pem = Column(Text, nullable=False)
    fabric_channel = Column(String(128), nullable=False)
    fabric_chaincode = Column(String(128), nullable=False)
    fabric_mode = Column(String(64), nullable=False)
    payload_json = Column(Text, nullable=False)
    verified_count = Column(Integer, nullable=False, default=0)
    tamper_status = Column(String(32), nullable=False, default="VERIFIED")
    anchored_at = Column(DateTime(timezone=True), default=utcnow)
