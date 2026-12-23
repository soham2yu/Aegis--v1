import base64
import hashlib
import json
import logging
import threading
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional, Tuple

import httpx
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from sqlalchemy.orm import Session

from app.config import settings
from app.db.models import EvidenceLedger

logger = logging.getLogger("aegis.blockchain")


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _sha256_str(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _compute_merkle_root(video_hash: str, frame_hash: str, metadata_hash: str) -> str:
    left = _sha256_str(f"{video_hash}:{frame_hash}")
    return _sha256_str(f"{left}:{metadata_hash}")


class FabricEvidenceService:
    """
    Hyperledger Fabric-compatible Evidence Anchoring & Tamper Verification Ledger.
    - Signs every evidence block with ECDSA P-256 military authority key.
    - Chains blocks via prev_block_hash + Merkle Root of (video, frame, metadata).
    - Optionally forwards AnchorEvidence / VerifyEvidence to a live Hyperledger Fabric
      Gateway REST endpoint when AEGIS_FABRIC_GATEWAY_URL is configured.
    """

    def __init__(self):
        self.key_dir = settings.evidence_dir / "keys"
        self.key_dir.mkdir(parents=True, exist_ok=True)
        self.priv_key_path = self.key_dir / "command_msp_ecdsa.pem"
        self.pub_key_path = self.key_dir / "command_msp_ecdsa_pub.pem"
        self._private_key, self._public_key_pem = self._load_or_create_keys()
        self._chain_lock = threading.Lock()

    def _load_or_create_keys(self) -> Tuple[ec.EllipticCurvePrivateKey, str]:
        if self.priv_key_path.exists() and self.pub_key_path.exists():
            priv = serialization.load_pem_private_key(
                self.priv_key_path.read_bytes(), password=None
            )
            pub_pem = self.pub_key_path.read_text(encoding="utf-8")
            return priv, pub_pem

        priv = ec.generate_private_key(ec.SECP256R1())
        priv_pem = priv.private_bytes(
            encoding=serialization.Encoding.PEM,
            format=serialization.PrivateFormat.PKCS8,
            encryption_algorithm=serialization.NoEncryption(),
        )
        pub_pem = priv.public_key().public_bytes(
            encoding=serialization.Encoding.PEM,
            format=serialization.PublicFormat.SubjectPublicKeyInfo,
        ).decode("utf-8")
        self.priv_key_path.write_bytes(priv_pem)
        self.pub_key_path.write_text(pub_pem, encoding="utf-8")
        return priv, pub_pem

    def _sign(self, message: str) -> str:
        sig = self._private_key.sign(message.encode("utf-8"), ec.ECDSA(hashes.SHA256()))
        return base64.b64encode(sig).decode("ascii")

    def _verify_signature(self, message: str, signature_b64: str, pub_pem: str) -> bool:
        try:
            pub = serialization.load_pem_public_key(pub_pem.encode("utf-8"))
            sig = base64.b64decode(signature_b64.encode("ascii"))
            pub.verify(sig, message.encode("utf-8"), ec.ECDSA(hashes.SHA256()))
            return True
        except Exception:
            return False

    async def anchor_evidence(
        self,
        db: Session,
        *,
        incident_code: str,
        camera_code: str,
        zone_name: str,
        risk_level: str,
        risk_score: int,
        activity_type: str,
        global_track_id: str,
        keyframe_path: Optional[Path],
        clip_path: Optional[Path],
        extra_metadata: dict,
    ) -> EvidenceLedger:
        evidence_id = f"EVD-{uuid.uuid4().hex[:10].upper()}"
        frame_bytes = keyframe_path.read_bytes() if keyframe_path and keyframe_path.exists() else b""
        clip_bytes = clip_path.read_bytes() if clip_path and clip_path.exists() else frame_bytes

        # Ensure vault copies exist inside settings.evidence_dir for tamper verification
        vault_frame_name = None
        if keyframe_path and keyframe_path.exists():
            vault_frame_name = f"{evidence_id}_{keyframe_path.name}" if keyframe_path.parent.resolve() != settings.evidence_dir.resolve() else keyframe_path.name
            target_kf = settings.evidence_dir / vault_frame_name
            if not target_kf.exists():
                target_kf.write_bytes(frame_bytes)

        vault_clip_name = None
        if clip_path and clip_path.exists():
            vault_clip_name = f"{evidence_id}_{clip_path.name}" if clip_path.parent.resolve() != settings.evidence_dir.resolve() else clip_path.name
            target_clip = settings.evidence_dir / vault_clip_name
            if not target_clip.exists():
                target_clip.write_bytes(clip_bytes)

        frame_sha256 = _sha256_bytes(frame_bytes)
        video_sha256 = _sha256_bytes(clip_bytes)

        payload_obj = {
            "evidence_id": evidence_id,
            "incident_code": incident_code,
            "camera_code": camera_code,
            "zone_name": zone_name,
            "risk_level": risk_level,
            "risk_score": risk_score,
            "activity_type": activity_type,
            "global_track_id": global_track_id,
            "video_sha256": video_sha256,
            "frame_sha256": frame_sha256,
            "keyframe_file": vault_frame_name,
            "clip_file": vault_clip_name,
            "recorded_at": datetime.now(timezone.utc).isoformat(),
            "details": extra_metadata,
        }
        payload_canonical = json.dumps(payload_obj, sort_keys=True, separators=(",", ":"))
        metadata_sha256 = _sha256_str(payload_canonical)
        merkle_root = _compute_merkle_root(video_sha256, frame_sha256, metadata_sha256)

        with self._chain_lock:
            last_block = db.query(EvidenceLedger).order_by(EvidenceLedger.block_number.desc()).first()
            block_number = (last_block.block_number + 1) if last_block else 1
            prev_block_hash = last_block.block_hash if last_block else ("0" * 64)

            tx_id = f"fabric-tx-{uuid.uuid4().hex[:16]}"
            block_header = f"{block_number}|{prev_block_hash}|{tx_id}|{merkle_root}|{payload_obj['recorded_at']}"
            block_hash = _sha256_str(block_header)
            signature = self._sign(block_hash)

            record = EvidenceLedger(
                evidence_id=evidence_id,
                incident_code=incident_code,
                camera_code=camera_code,
                tx_id=tx_id,
                block_number=block_number,
                prev_block_hash=prev_block_hash,
                block_hash=block_hash,
                merkle_root=merkle_root,
                video_sha256=video_sha256,
                frame_sha256=frame_sha256,
                metadata_sha256=metadata_sha256,
                signature_ecdsa=signature,
                public_key_pem=self._public_key_pem,
                fabric_channel=settings.fabric_channel,
                fabric_chaincode=settings.fabric_chaincode,
                fabric_mode=settings.fabric_mode,
                payload_json=payload_canonical,
                verified_count=1,
                tamper_status="VERIFIED",
            )
            db.add(record)
            db.commit()
            db.refresh(record)

        if settings.fabric_gateway_url:
            try:
                async with httpx.AsyncClient(timeout=4.0) as client:
                    resp = await client.post(
                        f"{settings.fabric_gateway_url.rstrip('/')}/invoke/AnchorEvidence",
                        json={
                            "channel": settings.fabric_channel,
                            "chaincode": settings.fabric_chaincode,
                            "args": payload_obj,
                        },
                    )
                    if resp.status_code < 300:
                        record.fabric_mode = "hyperledger-fabric-gateway"
                        db.commit()
            except Exception as exc:
                logger.warning("Fabric gateway unreachable (%s); anchored on local cryptographic ledger.", exc)

        return record

    def verify_evidence(
        self,
        db: Session,
        evidence_id: str,
        *,
        simulate_tamper: bool = False,
        custom_video_sha256: Optional[str] = None,
    ) -> dict:
        rec = db.query(EvidenceLedger).filter(EvidenceLedger.evidence_id == evidence_id).first()
        if not rec:
            raise ValueError(f"Evidence {evidence_id} not found on ledger.")

        payload = json.loads(rec.payload_json)
        clip_name = payload.get("clip_file")
        frame_name = payload.get("keyframe_file")

        clip_path = (settings.evidence_dir / Path(clip_name).name) if clip_name else None
        frame_path = (settings.evidence_dir / Path(frame_name).name) if frame_name else None

        # Missing evidence files MUST fail verification rather than silently passing!
        frame_missing = bool(frame_name and (frame_path is None or not frame_path.exists()))
        clip_missing = bool(clip_name and (clip_path is None or not clip_path.exists()))

        actual_frame_hash = (
            "MISSING_FILE"
            if frame_missing
            else (_sha256_bytes(frame_path.read_bytes()) if frame_path and frame_path.exists() else rec.frame_sha256)
        )
        actual_video_hash = (
            "MISSING_FILE"
            if clip_missing
            else (_sha256_bytes(clip_path.read_bytes()) if clip_path and clip_path.exists() else actual_frame_hash)
        )

        if custom_video_sha256:
            actual_video_hash = custom_video_sha256.strip()
        if simulate_tamper:
            # Flip leading hex chars to demonstrate cryptographic mismatch detection
            actual_video_hash = ("deadbeef" + actual_video_hash[8:])

        actual_meta_hash = _sha256_str(rec.payload_json)
        expected_merkle = _compute_merkle_root(actual_video_hash, actual_frame_hash, actual_meta_hash)

        sig_ok = self._verify_signature(rec.block_hash, rec.signature_ecdsa, rec.public_key_pem)
        chain_ok = True
        if rec.block_number > 1:
            prev_rec = db.query(EvidenceLedger).filter(EvidenceLedger.block_number == rec.block_number - 1).first()
            if prev_rec and prev_rec.block_hash != rec.prev_block_hash:
                chain_ok = False

        video_ok = actual_video_hash == rec.video_sha256
        frame_ok = actual_frame_hash == rec.frame_sha256
        merkle_ok = expected_merkle == rec.merkle_root
        is_authentic = bool(video_ok and frame_ok and merkle_ok and sig_ok and chain_ok)

        # Do NOT permanently mark a real evidence block as TAMPERED during a drill/simulation
        if not simulate_tamper and not custom_video_sha256:
            rec.verified_count += 1
            rec.tamper_status = "VERIFIED" if is_authentic else "TAMPERED"
            db.commit()

        return {
            "evidence_id": rec.evidence_id,
            "incident_code": rec.incident_code,
            "block_number": rec.block_number,
            "tx_id": rec.tx_id,
            "simulated": simulate_tamper,
            "is_authentic": is_authentic,
            "tamper_detected": not is_authentic,
            "checks": {
                "video_sha256_match": video_ok,
                "frame_sha256_match": frame_ok,
                "merkle_root_match": merkle_ok,
                "ecdsa_signature_valid": sig_ok,
                "prev_block_chain_valid": chain_ok,
            },
            "stored_video_sha256": rec.video_sha256,
            "computed_video_sha256": actual_video_hash,
            "stored_frame_sha256": rec.frame_sha256,
            "computed_frame_sha256": actual_frame_hash,
            "merkle_root": rec.merkle_root,
            "verified_at": datetime.now(timezone.utc).isoformat(),
            "message": (
                "SIMULATED TAMPER DETECTED (Drill only — original evidence remains intact)."
                if (simulate_tamper and not is_authentic)
                else "AUTHENTIC: Video clip, keyframe, ECDSA signature, and Merkle chain verified."
                if is_authentic
                else "TAMPERING DETECTED: Missing file or hash mismatch against immutable ledger!"
            ),
        }
