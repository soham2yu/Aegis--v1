# AEGIS – AI-Powered Military Surveillance System

AEGIS converts existing CCTV cameras into an intelligent AI surveillance & Command-and-Control (C2) system for monitoring military bases, restricted areas, and sensitive installations.

## End-to-End Architecture
`Real Cameras (Laptop/USB Webcam / Phone IP / RTSP CCTV / Video Upload)` → `YOLO11m + YOLO11s-Pose (OpenVINO FP16 GPU + Night-CLAHE)` → `DeepSORT + Cross-Camera Re-ID` → `Behavior & Optical Integrity Engine` → `Deep Intelligence (Real Risk vs Fake Alarm vs Distraction)` → `Real-Time Alerts (WebSocket)` → `React Tactical C2 Dashboard + Hybrid Ollama AI + Hyperledger Fabric Evidence Ledger`

## Technology Stack
- **AI & Computer Vision**: Python, **YOLO11m** + **YOLO11s-Pose** (`ultralytics`, **OpenVINO FP16** Intel Iris Xe GPU acceleration), **OpenCV** (CLAHE low-light enhancement, optical glare/blur/obstruction checks, polygon zones), **DeepSORT** (`deep-sort-realtime`) + 132-dim HSV/spatial Cross-Camera Re-ID
- **Deep Intelligence & Free Local AI**: **Ollama** Hybrid Pipeline — **`qwen2.5:1.5b`** (default Fast Deep Intel, ~20–24s structured JSON dossiers & live Q&A) + **`qwen2.5vl:3b`** (on-demand Vision Pixel Scan on unannotated frames) with real-vs-fake / distraction / reconnaissance pre-screening and deterministic fallback
- **Backend & Real-Time Alerts**: **FastAPI**, Uvicorn, WebSockets (`/ws/live`, `/ws/ingest/{camera_code}`), MJPEG Live Streams
- **Database**: **PostgreSQL** (`SQLAlchemy` + `psycopg2`/`asyncpg`, automatic SQLite fallback & column auto-migration)
- **Frontend Dashboard**: **React 19**, Vite, Tailwind CSS
- **Blockchain Security**: **Hyperledger Fabric** Go Smart Contract (`blockchain/chaincode/aegis-evidence/evidence_contract.go`) + SHA-256 / Merkle Root / ECDSA P-256 Evidence Vault (`backend/app/blockchain/evidence_service.py`)

See [AEGIS_COMPLETE_GUIDE_AND_REQUIREMENTS.md](./AEGIS_COMPLETE_GUIDE_AND_REQUIREMENTS.md) for the complete requirements, migration guide, environment variables, and API reference.

## Quick Start (Windows PowerShell)
```powershell
# 1. Start Ollama (optional, for local Vision + Tactical LLM)
ollama serve

# 2. Start Backend
cd backend
..\.venv\Scripts\python.exe -m uvicorn app.main:app --host 0.0.0.0 --port 8000

# 3. Start Frontend (in another terminal)
cd frontend
npm run dev
```
Or run `./start_aegis.ps1`.
Open **http://localhost:5173** in your browser.

## Docker Compose (PostgreSQL + Ollama + Backend + Frontend)
```bash
docker compose up --build
```
