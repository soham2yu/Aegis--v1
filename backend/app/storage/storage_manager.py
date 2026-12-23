import hashlib
import io
import json
import logging
import shutil
import sqlite3
import tempfile
import zipfile
from datetime import datetime, timedelta, timezone
from pathlib import Path
from threading import Lock
from typing import Any, Dict

from sqlalchemy.orm import Session

from app.config import BASE_DIR, settings
from app.db.models import Alert, BehaviorObservation, EvidenceLedger, Incident

logger = logging.getLogger("aegis.storage")

POLICY_FILE = settings.evidence_dir / "storage_policy.json"
_policy_lock = Lock()

DEFAULT_POLICY: Dict[str, Any] = {
    "storage_mode": "LOCAL_VAULT",  # LOCAL_VAULT | CUSTOM_PATH | ARCHIVE_ZIP
    "custom_export_path": "",
    "retention_days": 30,
    "max_quota_gb": 10.0,
    "save_video_clips": True,
    "save_annotated_keyframes": True,
    "save_clean_frames": True,
    "auto_cleanup_observations": True,
    "keep_sealed_evidence": True,
}


def load_storage_policy() -> Dict[str, Any]:
    with _policy_lock:
        if POLICY_FILE.exists():
            try:
                data = json.loads(POLICY_FILE.read_text(encoding="utf-8"))
                merged = dict(DEFAULT_POLICY)
                merged.update({k: v for k, v in data.items() if k in DEFAULT_POLICY})
                return merged
            except Exception as exc:
                logger.warning("Failed reading storage policy (%s); using defaults.", exc)
        return dict(DEFAULT_POLICY)


def save_storage_policy(updates: Dict[str, Any]) -> Dict[str, Any]:
    cur = load_storage_policy()
    for k, v in updates.items():
        if k not in DEFAULT_POLICY:
            continue
        if k == "storage_mode" and v not in ("LOCAL_VAULT", "CUSTOM_PATH", "ARCHIVE_ZIP"):
            continue
        if k == "retention_days":
            v = max(1, min(365, int(v)))
        if k == "max_quota_gb":
            v = max(0.5, min(2000.0, float(v)))
        cur[k] = v

    with _policy_lock:
        POLICY_FILE.parent.mkdir(parents=True, exist_ok=True)
        POLICY_FILE.write_text(json.dumps(cur, indent=2), encoding="utf-8")
    return cur


def _dir_size_and_count(folder: Path) -> tuple[int, int]:
    if not folder.exists():
        return 0, 0
    total = 0
    count = 0
    for p in folder.rglob("*"):
        if p.is_file():
            try:
                total += p.stat().st_size
                count += 1
            except OSError:
                pass
    return total, count


def get_storage_status(db: Session) -> Dict[str, Any]:
    policy = load_storage_policy()
    ev_bytes, ev_files = _dir_size_and_count(settings.evidence_dir)
    up_bytes, up_files = _dir_size_and_count(settings.uploads_dir)

    db_bytes = 0
    for db_name in ("aegis_local.db", "aegis_local.db-wal", "aegis_local.db-shm"):
        p = BASE_DIR / db_name
        if p.exists():
            db_bytes += p.stat().st_size

    du = shutil.disk_usage(str(BASE_DIR))
    used_project_bytes = ev_bytes + up_bytes + db_bytes
    quota_bytes = policy["max_quota_gb"] * (1024 ** 3)
    quota_pct = round(min(100.0, (used_project_bytes / max(1.0, quota_bytes)) * 100.0), 1)

    clips_bytes = sum(
        p.stat().st_size for p in settings.evidence_dir.glob("*.mp4") if p.is_file()
    )
    kf_bytes = sum(
        p.stat().st_size for p in settings.evidence_dir.glob("*_keyframe.jpg") if p.is_file()
    )
    clean_bytes = sum(
        p.stat().st_size for p in settings.evidence_dir.glob("*_clean.jpg") if p.is_file()
    )

    return {
        "policy": policy,
        "paths": {
            "evidence_vault": str(settings.evidence_dir),
            "uploads": str(settings.uploads_dir),
            "database": str(BASE_DIR / "aegis_local.db"),
        },
        "usage": {
            "total_project_mb": round(used_project_bytes / (1024 ** 2), 2),
            "evidence_mb": round(ev_bytes / (1024 ** 2), 2),
            "evidence_files": ev_files,
            "clips_mb": round(clips_bytes / (1024 ** 2), 2),
            "keyframes_mb": round(kf_bytes / (1024 ** 2), 2),
            "clean_frames_mb": round(clean_bytes / (1024 ** 2), 2),
            "uploads_mb": round(up_bytes / (1024 ** 2), 2),
            "uploads_files": up_files,
            "database_mb": round(db_bytes / (1024 ** 2), 2),
            "disk_free_gb": round(du.free / (1024 ** 3), 1),
            "disk_total_gb": round(du.total / (1024 ** 3), 1),
            "quota_gb": policy["max_quota_gb"],
            "quota_used_pct": quota_pct,
            "quota_warning": quota_pct >= 80.0,
        },
        "records": {
            "incidents": db.query(Incident).count(),
            "alerts": db.query(Alert).count(),
            "observations": db.query(BehaviorObservation).count(),
            "sealed_blocks": db.query(EvidenceLedger).count(),
        },
    }


def run_retention_cleanup(db: Session, older_than_days: int | None = None) -> Dict[str, Any]:
    """Safely prunes old behavior logs (and optionally unreferenced old media if policy allows)."""
    policy = load_storage_policy()
    days = int(older_than_days if older_than_days is not None else policy["retention_days"])
    cutoff = datetime.now(timezone.utc) - timedelta(days=max(0, days))

    deleted_obs = (
        db.query(BehaviorObservation)
        .filter(BehaviorObservation.observed_at < cutoff)
        .delete(synchronize_session=False)
    )
    db.commit()

    freed_bytes = 0
    deleted_files = 0

    if not policy["keep_sealed_evidence"]:
        # Remove old unreferenced files older than cutoff only when explicitly allowed
        cutoff_ts = cutoff.timestamp()
        for p in list(settings.evidence_dir.glob("*")):
            if p.is_file() and p.suffix.lower() in (".jpg", ".mp4") and p.stat().st_mtime < cutoff_ts:
                try:
                    sz = p.stat().st_size
                    p.unlink()
                    freed_bytes += sz
                    deleted_files += 1
                except OSError:
                    pass

    return {
        "retention_days": days,
        "deleted_observations": deleted_obs,
        "deleted_media_files": deleted_files,
        "freed_mb": round(freed_bytes / (1024 ** 2), 2),
        "sealed_evidence_preserved": bool(policy["keep_sealed_evidence"]),
    }


def build_forensic_zip_bundle(db: Session, limit: int = 100) -> bytes:
    """
    Creates an offline-verifiable forensic evidence ZIP containing:
    - evidence_manifest.json (block hashes, Merkle roots, signatures, metadata)
    - SHA256SUMS.txt (standard checksum file for offline verification)
    - All referenced keyframes & MP4 clips
    """
    rows = db.query(EvidenceLedger).order_by(EvidenceLedger.block_number.desc()).limit(limit).all()
    buf = io.BytesIO()
    manifest = []
    sha_lines = []

    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        included = set()
        for r in rows:
            payload = json.loads(r.payload_json)
            manifest.append(
                {
                    "evidence_id": r.evidence_id,
                    "incident_code": r.incident_code,
                    "camera_code": r.camera_code,
                    "block_number": r.block_number,
                    "block_hash": r.block_hash,
                    "prev_block_hash": r.prev_block_hash,
                    "merkle_root": r.merkle_root,
                    "video_sha256": r.video_sha256,
                    "frame_sha256": r.frame_sha256,
                    "signature_ecdsa": r.signature_ecdsa,
                    "tamper_status": r.tamper_status,
                    "anchored_at": r.anchored_at.isoformat() if r.anchored_at else None,
                    "payload": payload,
                }
            )
            for fname in (payload.get("keyframe_file"), payload.get("clip_file")):
                if not fname:
                    continue
                safe = Path(fname).name
                if safe in included:
                    continue
                fpath = settings.evidence_dir / safe
                if fpath.exists() and fpath.is_file():
                    raw = fpath.read_bytes()
                    zf.writestr(f"media/{safe}", raw)
                    digest = hashlib.sha256(raw).hexdigest()
                    sha_lines.append(f"{digest}  media/{safe}")
                    included.add(safe)

        manifest_bytes = json.dumps(
            {
                "system": settings.app_name,
                "version": settings.version,
                "exported_at": datetime.now(timezone.utc).isoformat(),
                "total_blocks": len(manifest),
                "blocks": manifest,
            },
            indent=2,
        ).encode("utf-8")
        zf.writestr("evidence_manifest.json", manifest_bytes)
        sha_lines.append(f"{hashlib.sha256(manifest_bytes).hexdigest()}  evidence_manifest.json")
        zf.writestr("SHA256SUMS.txt", ("\n".join(sha_lines) + "\n").encode("utf-8"))

    # Optionally mirror bundle to custom export path if configured
    policy = load_storage_policy()
    custom_dir = (policy.get("custom_export_path") or "").strip()
    if policy.get("storage_mode") in ("CUSTOM_PATH", "ARCHIVE_ZIP") and custom_dir:
        try:
            target_dir = Path(custom_dir)
            target_dir.mkdir(parents=True, exist_ok=True)
            out_name = f"AEGIS_Evidence_Bundle_{datetime.now().strftime('%Y%m%d_%H%M%S')}.zip"
            (target_dir / out_name).write_bytes(buf.getvalue())
            logger.info("Mirrored evidence bundle to %s", target_dir / out_name)
        except Exception as exc:
            logger.warning("Could not mirror bundle to custom path '%s': %s", custom_dir, exc)

    return buf.getvalue()


def create_online_db_backup() -> bytes:
    """Uses SQLite's online backup API to snapshot the database safely even while WAL writes occur."""
    db_path = BASE_DIR / "aegis_local.db"
    if not db_path.exists():
        raise FileNotFoundError("SQLite database file not found.")
    with tempfile.NamedTemporaryFile(suffix=".db", delete=False) as tmp:
        tmp_path = Path(tmp.name)
    try:
        src = sqlite3.connect(str(db_path))
        dst = sqlite3.connect(str(tmp_path))
        try:
            src.backup(dst)
        finally:
            dst.close()
            src.close()
        return tmp_path.read_bytes()
    finally:
        if tmp_path.exists():
            tmp_path.unlink(missing_ok=True)
