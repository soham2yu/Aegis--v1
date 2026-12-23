# AEGIS – AI-Powered Military Surveillance System

AEGIS converts existing CCTV cameras into an intelligent AI surveillance & Command-and-Control (C2) system for monitoring military bases, restricted areas, and sensitive installations.

## End-to-End Architecture
`CCTV Cameras (RTSP / Webcam / Video / Synthetic)` → `YOLOv8 + Night-CLAHE Detection` → `DeepSORT + Cross-Camera Re-ID` → `Suspicious Activity Analysis` → `Risk Assessment (LOW / MEDIUM / HIGH)` → `Real-Time Alerts (WebSocket)` → `React Tactical Dashboard + Ollama Vision/LLM + Hyperledger Fabric Evidence Ledger`

## Technology Stack
- **AI & Computer Vision**: Python, **YOLOv8** (`ultralytics`), **OpenCV** (CLAHE low-light enhancement + polygon zone analytics), **DeepSORT** (`deep-sort-realtime`) + 132-dim HSV/spatial Cross-Camera Re-ID
- **Free Local GenAI / Vision AI**: **Ollama** (`qwen2.5vl:3b` / `llava` multimodal keyframe inspection + `qwen2.5:1.5b` / `llama3` tactical SOP brief generation) with deterministic SOP fallback
- **Backend & Real-Time Alerts**: **FastAPI**, Uvicorn, WebSockets (`/ws/live`), MJPEG Live Streams
- **Database**: **PostgreSQL** (`SQLAlchemy` + `psycopg2`/`asyncpg`, with automatic SQLite fallback if local PostgreSQL isn't running)
- **Frontend Dashboard**: **React**, Vite, Tailwind CSS
- **Blockchain Security**: **Hyperledger Fabric** Go Smart Contract (`blockchain/chaincode/aegis-evidence/evidence_contract.go`) + SHA-256 / Merkle Root / ECDSA P-256 Evidence Vault (`backend/app/blockchain/evidence_service.py`)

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
