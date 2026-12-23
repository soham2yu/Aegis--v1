import json
import logging
from pathlib import Path
from threading import Lock
from typing import Any, Dict

from app.config import settings

logger = logging.getLogger("aegis.ai.feedback")

FEEDBACK_FILE = settings.evidence_dir / "feedback_profile.json"


class FeedbackLearner:
    """
    Human-in-the-loop Feedback / Learn engine (matches Slide 2 'Feedback / Learn').
    Learns per (camera_code, activity_type) from officer verdicts:
    - FALSE_POSITIVE markings nudge confidence threshold up & lower risk slightly.
    - CONFIRMED / RESOLVED markings reinforce sensitivity & slightly boost risk.
    """

    def __init__(self, file_path: Path | None = None):
        self.file_path = file_path or FEEDBACK_FILE
        self._lock = Lock()
        self._data: Dict[str, Any] = self._load()

    def _load(self) -> Dict[str, Any]:
        if self.file_path.exists():
            try:
                raw = json.loads(self.file_path.read_text(encoding="utf-8"))
                if isinstance(raw, dict):
                    raw.setdefault("stats", {})
                    raw.setdefault("total_feedback", 0)
                    return raw
            except Exception as exc:
                logger.warning("Failed reading feedback profile (%s); resetting.", exc)
        return {"stats": {}, "total_feedback": 0}

    def _save(self):
        try:
            self.file_path.parent.mkdir(parents=True, exist_ok=True)
            self.file_path.write_text(json.dumps(self._data, indent=2), encoding="utf-8")
        except Exception as exc:
            logger.warning("Failed saving feedback profile: %s", exc)

    def record_verdict(self, camera_code: str, activity_type: str, status: str) -> Dict[str, Any]:
        st = (status or "").upper().strip()
        if st not in ("FALSE_POSITIVE", "CONFIRMED", "ESCALATED", "RESOLVED", "INVESTIGATING"):
            return self.get_adjustment(camera_code, activity_type)

        key = f"{camera_code}::{activity_type.upper()}"
        with self._lock:
            entry = self._data["stats"].setdefault(
                key,
                {"camera_code": camera_code, "activity_type": activity_type.upper(), "false_positive": 0, "confirmed": 0},
            )
            if st == "FALSE_POSITIVE":
                entry["false_positive"] += 1
            elif st in ("CONFIRMED", "ESCALATED", "RESOLVED"):
                entry["confirmed"] += 1
            self._data["total_feedback"] = int(self._data.get("total_feedback", 0)) + 1
            self._save()
        return self.get_adjustment(camera_code, activity_type)

    def get_adjustment(self, camera_code: str, activity_type: str) -> Dict[str, Any]:
        key = f"{camera_code}::{activity_type.upper()}"
        with self._lock:
            entry = self._data["stats"].get(key)
        if not entry:
            return {"risk_offset": 0, "conf_boost_required": 0.0, "false_positive_rate": 0.0, "samples": 0}

        fp = int(entry.get("false_positive", 0))
        cf = int(entry.get("confirmed", 0))
        total = fp + cf
        if total == 0:
            return {"risk_offset": 0, "conf_boost_required": 0.0, "false_positive_rate": 0.0, "samples": 0}

        fp_rate = fp / total
        # Smoothed feedback signal capped safely so real threats are never completely muted
        risk_offset = 0
        conf_boost = 0.0
        if fp >= 2 and fp_rate >= 0.60:
            risk_offset = -min(16, fp * 3)
            conf_boost = min(0.18, fp * 0.03)
        elif cf >= 2 and fp_rate <= 0.25:
            risk_offset = min(12, cf * 2)

        return {
            "risk_offset": risk_offset,
            "conf_boost_required": round(conf_boost, 2),
            "false_positive_rate": round(fp_rate, 2),
            "samples": total,
        }

    def get_summary(self) -> Dict[str, Any]:
        with self._lock:
            items = list(self._data["stats"].values())
            total = int(self._data.get("total_feedback", 0))
        tuned_rules = []
        for it in items:
            adj = self.get_adjustment(it["camera_code"], it["activity_type"])
            tuned_rules.append({**it, **adj})
        tuned_rules.sort(key=lambda x: x["samples"], reverse=True)
        return {
            "total_feedback": total,
            "learned_rules_count": len(tuned_rules),
            "rules": tuned_rules[:30],
        }

    def reset(self):
        with self._lock:
            self._data = {"stats": {}, "total_feedback": 0}
            self._save()


global_feedback_learner = FeedbackLearner()
