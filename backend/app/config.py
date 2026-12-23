from pathlib import Path
from pydantic_settings import BaseSettings, SettingsConfigDict


BASE_DIR = Path(__file__).resolve().parent.parent


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="AEGIS_", env_file=".env")

    app_name: str = "AEGIS – AI-Powered Military Surveillance System"
    version: str = "3.0.0"

    # Database: prefers PostgreSQL, falls back cleanly to SQLite if Postgres is unavailable locally
    database_url: str = "postgresql+psycopg2://aegis:aegis_secure_password@localhost:5432/aegis_surveillance"
    sqlite_fallback_url: str = f"sqlite:///{(BASE_DIR / 'aegis_local.db').as_posix()}"

    # AI / Computer Vision (CUDA FP16 on NVIDIA GPU -> OpenVINO GPU -> PyTorch CPU)
    yolo_model: str = "yolo11m.pt"
    yolo_pose_model: str = "yolo11s-pose.pt"
    yolo_confidence: float = 0.34
    yolo_iou: float = 0.45
    yolo_imgsz: int = 640
    yolo_pose_imgsz: int = 640
    use_cuda: bool = True
    use_openvino_gpu: bool = True
    enable_pose_behavior: bool = True
    enable_motion_gating: bool = True

    # Ollama Free Local AI (Vision + Deep Tactical Intelligence)
    ollama_base_url: str = "http://localhost:11434"
    ollama_vision_model: str = "qwen2.5vl:3b"
    ollama_text_model: str = "qwen2.5:1.5b"
    ollama_fallback_text_model: str = "llama3:latest"
    ollama_timeout_sec: float = 65.0
    ollama_vision_timeout_sec: float = 180.0
    ollama_max_image_width: int = 512
    ollama_num_predict: int = 440
    ollama_vision_num_predict: int = 380

    # Behavioral Analysis Thresholds
    loiter_seconds_threshold: float = 10.0
    unattended_seconds_threshold: float = 6.0
    unattended_owner_distance_norm: float = 0.18
    sprint_speed_norm_threshold: float = 0.30
    crowd_min_count: int = 3
    crowd_radius_norm: float = 0.22
    crowd_seconds_threshold: float = 3.5
    altercation_dist_norm: float = 0.16
    altercation_wrist_speed_threshold: float = 1.65
    tailgate_window_seconds: float = 3.5
    recon_scan_transitions: int = 3
    rapid_collapse_drop_norm: float = 0.22
    tamper_seconds_threshold: float = 5.0
    freeze_seconds_threshold: float = 6.0
    theft_displacement_norm: float = 0.13
    pickpocket_dist_norm: float = 0.14
    enable_openvocab_threats: bool = True
    openvocab_interval_seconds: float = 2.0
    openvocab_conf_threshold: float = 0.42
    alert_cooldown_seconds: float = 15.0
    behavior_log_interval_seconds: float = 2.0

    # Hyperledger Fabric / Evidence Vault
    evidence_dir: Path = BASE_DIR / "evidence_vault"
    uploads_dir: Path = BASE_DIR / "uploads"
    fabric_channel: str = "aegis-surveillance-channel"
    fabric_chaincode: str = "aegis-evidence"
    fabric_gateway_url: str = ""
    fabric_mode: str = "hybrid"

    # Stream settings (decoupled 24 FPS live video + OpenVINO GPU AI)
    target_fps: float = 24.0
    clip_buffer_seconds: int = 6


settings = Settings()
settings.evidence_dir.mkdir(parents=True, exist_ok=True)
settings.uploads_dir.mkdir(parents=True, exist_ok=True)
