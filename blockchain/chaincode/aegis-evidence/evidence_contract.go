package main

import (
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"fmt"
	"time"

	"github.com/hyperledger/fabric-contract-api-go/contractapi"
)

// SmartContract provides tamper-proof evidence anchoring and verification for AEGIS.
type SmartContract struct {
	contractapi.Contract
}

// EvidenceRecord represents an immutable military surveillance incident record on Hyperledger Fabric.
type EvidenceRecord struct {
	EvidenceID     string `json:"evidence_id"`
	IncidentID     string `json:"incident_id"`
	CameraID       string `json:"camera_id"`
	ZoneName       string `json:"zone_name"`
	RiskLevel      string `json:"risk_level"`
	RiskScore      int    `json:"risk_score"`
	ActivityType   string `json:"activity_type"`
	GlobalTrackID  string `json:"global_track_id"`
	VideoSHA256    string `json:"video_sha256"`
	FrameSHA256    string `json:"frame_sha256"`
	MetadataSHA256 string `json:"metadata_sha256"`
	RecordedAt     string `json:"recorded_at"`
	AnchoredBy     string `json:"anchored_by"`
	Status         string `json:"status"`
}

// VerificationResult reports cryptographic integrity check results against the Fabric world state.
type VerificationResult struct {
	EvidenceID      string `json:"evidence_id"`
	IsAuthentic     bool   `json:"is_authentic"`
	StoredVideoHash string `json:"stored_video_hash"`
	GivenVideoHash  string `json:"given_video_hash"`
	StoredFrameHash string `json:"stored_frame_hash"`
	GivenFrameHash  string `json:"given_frame_hash"`
	TamperDetected  bool   `json:"tamper_detected"`
	VerifiedAt      string `json:"verified_at"`
	Message         string `json:"message"`
}

// AnchorEvidence writes a new immutable surveillance evidence record to the Hyperledger Fabric ledger.
func (s *SmartContract) AnchorEvidence(
	ctx contractapi.TransactionContextInterface,
	evidenceID string,
	incidentID string,
	cameraID string,
	zoneName string,
	riskLevel string,
	riskScore int,
	activityType string,
	globalTrackID string,
	videoSHA256 string,
	frameSHA256 string,
	metadataJSON string,
	recordedAt string,
) (*EvidenceRecord, error) {
	exists, err := s.EvidenceExists(ctx, evidenceID)
	if err != nil {
		return nil, err
	}
	if exists {
		return nil, fmt.Errorf("evidence %s already anchored on ledger", evidenceID)
	}

	metaSum := sha256.Sum256([]byte(metadataJSON))
	clientID, err := ctx.GetClientIdentity().GetID()
	if err != nil {
		clientID = "AEGIS-COMMAND-MSP"
	}

	record := EvidenceRecord{
		EvidenceID:     evidenceID,
		IncidentID:     incidentID,
		CameraID:       cameraID,
		ZoneName:       zoneName,
		RiskLevel:      riskLevel,
		RiskScore:      riskScore,
		ActivityType:   activityType,
		GlobalTrackID:  globalTrackID,
		VideoSHA256:    videoSHA256,
		FrameSHA256:    frameSHA256,
		MetadataSHA256: hex.EncodeToString(metaSum[:]),
		RecordedAt:     recordedAt,
		AnchoredBy:     clientID,
		Status:         "ANCHORED_VERIFIED",
	}

	recordBytes, err := json.Marshal(record)
	if err != nil {
		return nil, err
	}

	if err := ctx.GetStub().PutState(evidenceID, recordBytes); err != nil {
		return nil, fmt.Errorf("failed to write evidence to world state: %w", err)
	}

	_ = ctx.GetStub().SetEvent("EvidenceAnchored", recordBytes)
	return &record, nil
}

// VerifyEvidence compares supplied SHA-256 digests against the immutable ledger record.
func (s *SmartContract) VerifyEvidence(
	ctx contractapi.TransactionContextInterface,
	evidenceID string,
	givenVideoSHA256 string,
	givenFrameSHA256 string,
) (*VerificationResult, error) {
	record, err := s.QueryEvidence(ctx, evidenceID)
	if err != nil {
		return nil, err
	}

	videoMatch := record.VideoSHA256 == givenVideoSHA256
	frameMatch := givenFrameSHA256 == "" || record.FrameSHA256 == givenFrameSHA256
	authentic := videoMatch && frameMatch

	msg := "Cryptographic hashes match immutable Hyperledger Fabric ledger record."
	if !authentic {
		msg = "TAMPERING ALERT: Supplied evidence hash does not match anchored ledger digest!"
	}

	return &VerificationResult{
		EvidenceID:      evidenceID,
		IsAuthentic:     authentic,
		StoredVideoHash: record.VideoSHA256,
		GivenVideoHash:  givenVideoSHA256,
		StoredFrameHash: record.FrameSHA256,
		GivenFrameHash:  givenFrameSHA256,
		TamperDetected:  !authentic,
		VerifiedAt:      time.Now().UTC().Format(time.RFC3339),
		Message:         msg,
	}, nil
}

// QueryEvidence retrieves an anchored evidence record from the world state.
func (s *SmartContract) QueryEvidence(ctx contractapi.TransactionContextInterface, evidenceID string) (*EvidenceRecord, error) {
	data, err := ctx.GetStub().GetState(evidenceID)
	if err != nil {
		return nil, fmt.Errorf("failed to read world state: %w", err)
	}
	if data == nil {
		return nil, fmt.Errorf("evidence %s does not exist", evidenceID)
	}

	var record EvidenceRecord
	if err := json.Unmarshal(data, &record); err != nil {
		return nil, err
	}
	return &record, nil
}

// GetEvidenceHistory returns full Hyperledger Fabric transaction provenance for an evidence ID.
func (s *SmartContract) GetEvidenceHistory(ctx contractapi.TransactionContextInterface, evidenceID string) ([]map[string]interface{}, error) {
	iter, err := ctx.GetStub().GetHistoryForKey(evidenceID)
	if err != nil {
		return nil, err
	}
	defer iter.Close()

	var history []map[string]interface{}
	for iter.HasNext() {
		mod, err := iter.Next()
		if err != nil {
			return nil, err
		}
		var rec EvidenceRecord
		_ = json.Unmarshal(mod.Value, &rec)
		history = append(history, map[string]interface{}{
			"tx_id":     mod.TxId,
			"timestamp": time.Unix(mod.Timestamp.Seconds, int64(mod.Timestamp.Nanos)).UTC().Format(time.RFC3339),
			"is_delete": mod.IsDelete,
			"record":    rec,
		})
	}
	return history, nil
}

// EvidenceExists checks whether an evidence key is present on the ledger.
func (s *SmartContract) EvidenceExists(ctx contractapi.TransactionContextInterface, evidenceID string) (bool, error) {
	data, err := ctx.GetStub().GetState(evidenceID)
	if err != nil {
		return false, err
	}
	return data != nil, nil
}

func main() {
	cc, err := contractapi.NewChaincode(&SmartContract{})
	if err != nil {
		panic(fmt.Sprintf("Error creating AEGIS evidence chaincode: %v", err))
	}
	if err := cc.Start(); err != nil {
		panic(fmt.Sprintf("Error starting AEGIS evidence chaincode: %v", err))
	}
}
