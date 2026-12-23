# AEGIS Hyperledger Fabric Evidence Chaincode & Network

This module provides the immutable blockchain security layer for **AEGIS – AI-Powered Military Surveillance System**.

## Components
1. **Go Smart Contract (`chaincode/aegis-evidence/evidence_contract.go`)**
   - `AnchorEvidence`: Records `evidence_id`, `incident_id`, `camera_id`, `zone_name`, `risk_level`, `risk_score`, `activity_type`, `global_track_id`, `video_sha256`, `frame_sha256`, `metadata_sha256`, and `recorded_at` on the Hyperledger Fabric world state and emits the `EvidenceAnchored` event.
   - `VerifyEvidence`: Compares supplied SHA-256 digests of the evidence video clip and keyframe against the immutable ledger record and flags tampering immediately.
   - `QueryEvidence` & `GetEvidenceHistory`: Retrieves full Fabric transaction provenance (`TxId`, timestamp, state mutations).

2. **Hybrid Cryptographic Ledger Gateway (`backend/app/blockchain/evidence_service.py`)**
   - Automatically anchors every incident's video clip + keyframe + canonical metadata using **SHA-256**, **Merkle Root**, **Block Hash Chaining**, and **ECDSA P-256 signatures**.
   - When `AEGIS_FABRIC_GATEWAY_URL` is configured to point at a live Hyperledger Fabric 2.5 Gateway / REST adapter, transactions are also submitted directly to channel `aegis-surveillance-channel` and chaincode `aegis-evidence`.

## Deploying to Hyperledger Fabric 2.5 Test Network
```bash
# Inside your fabric-samples/test-network directory:
./network.sh up createChannel -c aegis-surveillance-channel -ca
./network.sh deployCC -c aegis-surveillance-channel -ccn aegis-evidence \
  -ccp ../../blockchain/chaincode/aegis-evidence -ccl go
```
