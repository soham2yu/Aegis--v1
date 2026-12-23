import json
import logging
import os
from contextlib import contextmanager
from typing import List

import cv2
from sqlalchemy import create_engine, text
from sqlalchemy.orm import sessionmaker, Session

from app.config import settings
from app.db.models import Base, Camera

logger = logging.getLogger("aegis.db")

ACTIVE_DB_ENGINE_NAME = "postgresql"


def _create_engine_with_fallback():
    global ACTIVE_DB_ENGINE_NAME
    try:
        pg_engine = create_engine(
            settings.database_url,
            pool_pre_ping=True,
            connect_args={"connect_timeout": 2},
        )
        with pg_engine.connect() as conn:
            conn.execute(text("SELECT 1"))
        ACTIVE_DB_ENGINE_NAME = "postgresql"
        logger.info("Connected to PostgreSQL primary database.")
        return pg_engine
    except Exception as exc:
        logger.warning(
            "PostgreSQL unavailable (%s). Activating local SQLite fallback at %s.",
            exc,
            settings.sqlite_fallback_url,
        )
        ACTIVE_DB_ENGINE_NAME = "sqlite (postgres-ready)"
        sq_engine = create_engine(
            settings.sqlite_fallback_url,
            connect_args={"check_same_thread": False, "timeout": 15},
        )
        from sqlalchemy import event

        @event.listens_for(sq_engine, "connect")
        def _set_sqlite_pragmas(dbapi_conn, _conn_record):
            cur = dbapi_conn.cursor()
            cur.execute("PRAGMA journal_mode=WAL;")
            cur.execute("PRAGMA synchronous=NORMAL;")
            cur.execute("PRAGMA busy_timeout=5000;")
            cur.execute("PRAGMA foreign_keys=ON;")
            cur.close()

        return sq_engine


engine = _create_engine_with_fallback()
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


@contextmanager
def db_session() -> Session:
    db = SessionLocal()
    try:
        yield db
        db.commit()
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


def discover_local_webcams(max_indices: int = 3) -> List[dict]:
    """Probes real local laptop/USB webcams via DirectShow on Windows (or default on Linux)."""
    found: List[dict] = []
    backend = cv2.CAP_DSHOW if os.name == "nt" else cv2.CAP_ANY
    for idx in range(max_indices):
        cap = cv2.VideoCapture(idx, backend)
        if cap.isOpened():
            ok, _ = cap.read()
            w = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH)) or 640
            h = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT)) or 480
            cap.release()
            if ok:
                found.append(
                    {
                        "index": idx,
                        "label": "Laptop Integrated Camera" if idx == 0 else f"USB / External Camera #{idx}",
                        "resolution": f"{w}x{h}",
                    }
                )
    return found


def _migrate_incident_columns():
    """Safely adds deep-intelligence columns to existing SQLite/PostgreSQL incidents tables."""
    new_cols = [
        ("ai_verdict", "VARCHAR(40) DEFAULT 'NEEDS_VERIFICATION'"),
        ("ai_real_risk_score", "INTEGER DEFAULT 0"),
        ("ai_false_alarm_pct", "INTEGER DEFAULT 0"),
        ("ai_distraction_pct", "INTEGER DEFAULT 0"),
        ("ai_intelligence_json", "TEXT"),
    ]
    from sqlalchemy import inspect

    insp = inspect(engine)
    if "incidents" not in insp.get_table_names():
        return
    existing = {c["name"] for c in insp.get_columns("incidents")}
    with engine.begin() as conn:
        for col_name, col_type in new_cols:
            if col_name not in existing:
                conn.execute(text(f"ALTER TABLE incidents ADD COLUMN {col_name} {col_type}"))
                logger.info("Migrated incidents table: added column %s.", col_name)
        # Ensure fast query indexes exist across high-churn surveillance tables
        for stmt in (
            "CREATE INDEX IF NOT EXISTS idx_incidents_created_at ON incidents (created_at)",
            "CREATE INDEX IF NOT EXISTS idx_alerts_ack_created ON alerts (acknowledged, created_at)",
            "CREATE INDEX IF NOT EXISTS idx_beh_cam_time ON behavior_observations (camera_code, observed_at)",
        ):
            try:
                conn.execute(text(stmt))
            except Exception:
                pass


def init_db():
    Base.metadata.create_all(bind=engine)
    _migrate_incident_columns()
    with db_session() as db:
        # Purge any legacy simulated/fake cameras from earlier prototypes
        fake_cams = db.query(Camera).filter(Camera.source_type == "simulated").all()
        for fc in fake_cams:
            db.delete(fc)
        if fake_cams:
            db.commit()
            logger.info("Removed %d legacy simulated camera entries.", len(fake_cams))

        # Auto-register real hardware laptop/USB webcam if no real cameras exist yet
        if db.query(Camera).count() == 0:
            local_cams = discover_local_webcams(max_indices=2)
            for i, hw in enumerate(local_cams):
                cam_code = f"CAM-{i + 1:02d}"
                db.add(
                    Camera(
                        camera_code=cam_code,
                        name=hw["label"],
                        location="Command Workstation Local Optical Feed",
                        sector="ALPHA",
                        source_type="webcam",
                        source_uri=str(hw["index"]),
                        status="ONLINE",
                        fps=settings.target_fps,
                        resolution=hw["resolution"],
                        night_vision_enhance=True,
                        zones_json=json.dumps([]),
                    )
                )
                logger.info("Auto-registered real hardware camera %s (%s).", cam_code, hw["label"])
