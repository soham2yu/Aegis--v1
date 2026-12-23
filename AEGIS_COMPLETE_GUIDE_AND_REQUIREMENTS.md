# AEGIS – Complete Project Requirements, Architecture & New Laptop Migration Guide

**Version:** 3.0.0  
**Purpose:** Convert existing CCTV cameras, laptop webcams, mobile phone cameras, and recorded surveillance videos into an AI-powered military surveillance & Command-and-Control (C2) system for monitoring bases, restricted perimeters, and sensitive installations.

---

## 1. End-to-End Working Flow
1. **Camera Ingestion (`backend/app/cctv/stream_manager.py`):** Connects to Laptop/USB webcams (`CAP_DSHOW`), Phone IP cameras (`IP Webcam` / `DroidCam` MJPEG/HTTP snapshot auto-discovery), RTSP IP CCTV streams (FFMPEG TCP), uploaded `.mp4`/`.avi` footage, or browser WebSocket uplinks at **24 FPS** decoupled capture.
2. **AI Object & Skeletal Pose Detection (`backend/app/ai/detector.py`):** Runs **YOLO11m** (`yolo11m.pt`) for high-accuracy detection (`person`, `car`, `truck`, `bus`, `motorcycle`, `bicycle`, `backpack`, `handbag`, `suitcase`, `knife`, `cell phone`) + **YOLO11s-Pose** (`yolo11s-pose.pt`, 17 COCO keypoints), accelerated via **Intel Iris Xe OpenVINO FP16 (`device="xpu"`)** with automatic PyTorch CPU fallback and low-light **CLAHE** enhancement + **Frigate-style Motion Gating**.
3. **Tracking & Cross-Camera Re-ID (`backend/app/ai/tracker.py`):** Runs **DeepSORT** (`deep_sort_realtime`) with EMA keypoint smoothing, 5-frame posture majority voting, trajectory jitter filtering, and 132-dim HSV + spatial/geometric **Cross-Camera Re-Identification** (`GLB-P-...`, `GLB-V-...`).
4. **Behavior & Activity Analysis (`backend/app/ai/activity_analyzer.py`):**
   - **Postures & Kinematics:** `STANDING`, `WALKING`, `SPRINTING`, `LOITERING` *(restricted/monitored zones only)*, `PACING_ERRATIC`, `CROUCHING`, `HANDS_RAISED`, `HAND_RAISED`, `ARM_EXTENDED`, `LEANING_LOW`, `PERSON_DOWN` *(requires visible torso angle or lower-body keypoints — no false triggers on cropped head+shoulders webcams)*, `APPROACHING` / `MOVING_AWAY`, `LOOKING_LEFT` / `LOOKING_RIGHT`.
   - **Tactical Threats:** `PERIMETER_BREACH`, `UNAUTHORIZED_ENTRY`, `UNATTENDED_OBJECT`, `PHONE_RECORDING_SUSPECTED` *(requires confirmed YOLO `cell phone` object, distinguished from unconfirmed `hand_near_ear`)*, `WEAPON_DETECTED`, `CROSS_CAMERA_EVASION`.
5. **Risk Assessment (`backend/app/ai/risk_engine.py`):** Weighted multi-factor scoring (`0–100`) classifying incidents into **LOW** (<40), **MEDIUM** (40–69), or **HIGH** (≥70).
6. **Deep Intelligence Engine & Hybrid Local Ollama AI (`backend/app/ai/intelligence_engine.py`, `backend/app/ai/ollama_advisor.py`, `backend/app/ai/report_generator.py`):**
   - **Optical Integrity & Pre-Screener:** Computes brightness, Laplacian sharpness, glare %, and dark % (`CLEAR`, `LOW_LIGHT`, `BLURRED`, `OBSTRUCTED_DARK`, `OVEREXPOSED_GLARE`) and flags real threat vs benign/false alarm vs split-attention distraction/decoy vs left-right head-scanning reconnaissance.
   - **Hybrid Local Ollama Modes (serialized via `asyncio.Semaphore(1)`):**
     - **Fast Deep Intel (`mode="fast"`, default):** `qwen2.5:1.5b` (~1 GB RAM) with strict `format: "json"` on rich telemetry (**~20–24s** on CPU, reliable zero timeouts, anti-hallucination prompt).
     - **Vision Pixel Scan (`mode="vision"`, on-demand):** `qwen2.5vl:3b` (~2.9 GB RAM) inspecting unannotated `_clean.jpg` frames (`180s` timeout, ~95s on CPU because `qwen2.5vl:3b` internally scales images to `1,063` tokens).
   - **Interactive Q&A:** Duty Officers can ask follow-up questions about any live camera feed via `POST /api/reports/camera/{camera_code}/ask` in either Fast or Vision mode.
7. **Real-Time Alerts & C2 Dashboard (`backend/app/alerts/alert_manager.py` & `frontend/`):** FastAPI + WebSockets (`/ws/live`) pushing live telemetry and alerts to the React + Vite + Tailwind C2 dashboard.
8. **Database & Blockchain Evidence (`backend/app/db/` & `backend/app/blockchain/evidence_service.py` & `blockchain/`):** Primary **PostgreSQL** storage (with automatic local SQLite fallback) and **Hyperledger Fabric** Go smart contract + SHA-256 / Merkle Root / ECDSA P-256 tamper-verification vault.

---

## 2. Software Prerequisites for New Laptop

Install these tools on your new laptop before running the project:

| Tool | Recommended Version | Purpose | Download / Install Link |
| :--- | :--- | :--- | :--- |
| **Python** | 3.11 – 3.14 (64-bit) | Backend, FastAPI, YOLO11, OpenCV, DeepSORT, OpenVINO | https://www.python.org/downloads/ (check *"Add Python to PATH"*) |
| **Node.js & npm** | Node v20+ / v24+ | React + Vite + Tailwind C2 Dashboard | https://nodejs.org/ |
| **Ollama** | Latest (0.34+) | Free local Vision-Language & Tactical LLM AI | https://ollama.com/download |
| **Git** *(optional)* | Latest | Version control / cloning | https://git-scm.com/ |
| **Docker Desktop** *(optional)* | Latest | Containerized PostgreSQL + Ollama + Full Stack | https://www.docker.com/products/docker-desktop/ |
| **PostgreSQL** *(optional)* | 16+ | Production DB (auto-falls back to SQLite if absent) | https://www.postgresql.org/download/ (or via `docker-compose.yml`) |
| **Go** *(optional)* | 1.22+ | Only needed if compiling/deploying Hyperledger Fabric chaincode | https://go.dev/dl/ |

### Hardware Notes
- **Minimum:** 8-core CPU, 16 GB RAM, 10 GB free SSD space, integrated webcam or external camera.
- **Intel iGPU Acceleration (e.g., Intel Iris Xe / Arc):** Automatically enabled via `openvino` (`device="xpu"` FP16) — delivers **~3x–4x faster** YOLO11 inference (`~34–42 ms/frame`) without needing an NVIDIA GPU.
- **16 GB RAM Tip:** AEGIS warms up `qwen2.5:1.5b` (~1 GB RAM) for fast deep telemetry intelligence and loads `qwen2.5vl:3b` (~2.9 GB RAM) only on demand for Vision Pixel Scans. Avoid running `llama3` or `llava` simultaneously alongside 4 cameras on 16 GB RAM.

---

## 3. Complete Dependency List

### A. Python Backend (`backend/requirements.txt`)
Installed inside `.venv` (verified working on Python 3.14.5):
- **AI / Computer Vision:** `ultralytics>=8.3.0` (`8.4.254`), `torch>=2.5.0` (`2.16.0`), `torchvision>=0.20.0` (`0.29.2`), `openvino>=2025.0` (`2026.5.1`), `opencv-python>=4.10.0` (`5.1.0.95`), `deep-sort-realtime>=1.3.2` (`1.3.2`), `pillow>=10.4.0` (`13.0.0`), `numpy>=1.26.0` (`2.5.5`), `scipy>=1.13.0` (`1.18.1`), `scikit-learn>=1.5.0` (`1.10.0`)
- **Backend / API / Realtime:** `fastapi>=0.115.0` (`0.168.4`), `uvicorn[standard]>=0.32.0` (`0.58.0`), `websockets>=13.1` (`17.4`), `httpx>=0.27.2` (`0.29.0`), `python-multipart>=0.0.17` (`0.0.37`), `pydantic>=2.9.0` (`2.14.4`), `pydantic-settings>=2.6.0` (`2.16.4`)
- **Database:** `sqlalchemy>=2.0.35` (`2.1.10`), `psycopg2-binary>=2.9.9` (`2.9.13`), `asyncpg>=0.30.0` (`0.32.0`), `aiosqlite>=0.20.0` (`0.22.1`)
- **Blockchain Cryptography & Testing:** `cryptography>=43.0.0` (`51.0.1`), `pytest>=8.3.0` (`9.2.0`)

### B. Frontend (`frontend/package.json`)
- **Dependencies:** `react@^19.0.0`, `react-dom@^19.0.0`, `lucide-react@^0.469.0`
- **DevDependencies:** `vite@^6.0.6`, `@vitejs/plugin-react@^4.3.4`, `tailwindcss@^3.4.17`, `autoprefixer@^10.4.20`, `postcss@^10.4.49`

### C. Local AI Models (Ollama + YOLO Weights)
1. **Ollama Models (run on the new laptop):**
   ```powershell
   ollama pull qwen2.5:1.5b    # Default Fast Deep Intel AI (~1 GB RAM, ~20-24s JSON dossier)
   ollama pull qwen2.5vl:3b    # On-demand Vision Pixel Scan AI (~2.9 GB RAM, ~95s on CPU)
   ```
   *(Optional larger models if you have 32 GB+ RAM: `ollama pull llama3`, `ollama pull llava`)*
2. **YOLO Models (auto-downloaded on first run, or copy `backend/*.pt` + `backend/*_openvino_model/`):**
   - `yolo11m.pt` (~39 MB) + `yolo11m_openvino_model/`
   - `yolo11s-pose.pt` (~19 MB) + `yolo11s-pose_openvino_model/`
   - *(Test suite also uses `yolov8n.pt` + `yolov8n-pose.pt`)*

### D. Hyperledger Fabric Chaincode (`blockchain/chaincode/aegis-evidence/go.mod`)
- Go `1.22`
- `github.com/hyperledger/fabric-contract-api-go v1.2.2`

---

## 4. Project Directory Structure

```text
Aegis - v1/
├── AEGIS_COMPLETE_GUIDE_AND_REQUIREMENTS.md   # This full project & migration guide
├── README.md                                  # Quick start overview
├── docker-compose.yml                         # PostgreSQL 16 + Ollama + Backend + Frontend
├── setup_new_laptop.ps1                       # One-click installer for a new Windows laptop
├── start_aegis.ps1                            # One-click launcher (Ollama + Backend + Frontend)
├── backend/
│   ├── Dockerfile
│   ├── requirements.txt
│   ├── prepare_assets.py                      # Sprite/asset preparation utility
│   ├── app/
│   │   ├── main.py                            # FastAPI server, MJPEG streams, WebSockets, APIs
│   │   ├── config.py                          # All AEGIS_* environment settings
│   │   ├── ai/
│   │   │   ├── detector.py                    # YOLO11m + YOLO11s-Pose + OpenVINO GPU + CLAHE
│   │   │   ├── tracker.py                     # DeepSORT + EMA smoothing + Cross-Camera Re-ID
│   │   │   ├── activity_analyzer.py           # Posture, movement, phone/weapon/zone anomaly engine
│   │   │   ├── risk_engine.py                 # Weighted 0-100 risk scorer (LOW/MEDIUM/HIGH)
│   │   │   ├── intelligence_engine.py         # Optical integrity + real vs fake vs distraction pre-screener
│   │   │   ├── ollama_advisor.py              # Hybrid Fast (qwen2.5:1.5b) + Vision (qwen2.5vl:3b) AI & Q&A
│   │   │   └── report_generator.py            # Deep camera intelligence dossier & timeline generator
│   │   ├── alerts/
│   │   │   └── alert_manager.py               # Real-time WebSocket alert hub & unit routing
│   │   ├── blockchain/
│   │   │   └── evidence_service.py            # SHA-256 + Merkle Root + ECDSA P-256 + Fabric gateway
│   │   ├── cctv/
│   │   │   └── stream_manager.py              # 24fps capture + clean frames + AI threads + Phone/RTSP/Webcam
│   │   └── db/
│   │       ├── database.py                    # PostgreSQL + SQLite fallback + schema auto-migration + webcam discovery
│   │       ├── models.py                      # Camera, BehaviorObservation, Incident (+ai_verdict/scores/json), Alert, EvidenceLedger
│   │       └── schemas.py                     # Pydantic v2 API schemas
│   ├── evidence_vault/                        # Captured keyframes, _clean.jpg, MP4 clips, ECDSA signing keys
│   ├── uploads/                               # Uploaded CCTV video files
│   └── tests/
│       └── test_aegis_pipeline.py             # 7 end-to-end pytest verification tests
├── blockchain/
│   ├── README.md                              # Hyperledger Fabric 2.5 deployment instructions
│   └── chaincode/aegis-evidence/
│       ├── evidence_contract.go               # AnchorEvidence, VerifyEvidence, QueryEvidence, History
│       └── go.mod
└── frontend/
    ├── Dockerfile / package.json / vite.config.js / tailwind.config.js / postcss.config.js / index.html
    └── src/
        ├── main.jsx
        ├── index.css                          # Obsidian tactical C2 styling
        ├── api.js                             # REST + WebSocket helpers
        ├── App.jsx                            # Main C2 layout & WebSocket state
        └── components/
            ├── CameraGrid.jsx                 # Live video matrix, per-person telemetry, zone editor, cam wizard
            ├── AlertsPanel.jsx                # Radial Base Threat Condition gauge & live command alerts
            ├── CameraReportsPanel.jsx         # Deep intelligence reports, Fast/Vision selector, live AI Q&A & .MD export
            ├── IntelligenceDossierCard.jsx    # Reusable verdict banner, 3-way risk bars, evidence & optical card
            ├── CrossCameraTracker.jsx         # Global track identities & cross-camera handoffs
            ├── IncidentPanel.jsx              # Risk-filtered table with AI Verdict badge, Fast AI/Vision Scan & replay modal
            └── BlockchainVault.jsx            # Ledger verification, tamper simulation & file hash check
```

---

## 5. Configuration & Environment Variables (`AEGIS_*`)

Configured in `backend/app/config.py` (or via `backend/.env`):

| Variable | Default | Description |
| :--- | :--- | :--- |
| `AEGIS_DATABASE_URL` | `postgresql+psycopg2://aegis:aegis_secure_password@localhost:5432/aegis_surveillance` | Primary PostgreSQL connection URL (falls back to `aegis_local.db` if Postgres is offline) |
| `AEGIS_YOLO_MODEL` | `yolo11m.pt` | Object detection model (`yolo11n.pt`, `yolo11s.pt`, `yolo11m.pt`) |
| `AEGIS_YOLO_POSE_MODEL` | `yolo11s-pose.pt` | Pose estimation model (`yolo11n-pose.pt`, `yolo11s-pose.pt`) |
| `AEGIS_USE_OPENVINO_GPU` | `true` | Enables Intel Iris Xe / Arc OpenVINO FP16 acceleration when available |
| `AEGIS_ENABLE_MOTION_GATING` | `true` | Skips redundant AI frames when scene is completely static |
| `AEGIS_OLLAMA_BASE_URL` | `http://localhost:11434` | Local Ollama API endpoint |
| `AEGIS_OLLAMA_VISION_MODEL` | `qwen2.5vl:3b` | On-demand multimodal VLM for pixel-level Vision Scan |
| `AEGIS_OLLAMA_TEXT_MODEL` | `qwen2.5:1.5b` | Default Fast Deep Intel model warmed up at startup (~1 GB RAM) |
| `AEGIS_OLLAMA_TIMEOUT_SEC` | `65.0` | Timeout for Fast Deep Intel (`qwen2.5:1.5b`) requests |
| `AEGIS_OLLAMA_VISION_TIMEOUT_SEC` | `180.0` | Timeout for Vision Pixel Scan (`qwen2.5vl:3b`) requests |
| `AEGIS_OLLAMA_MAX_IMAGE_WIDTH` | `512` | Clean frame resize width for VLM uploads |
| `AEGIS_OLLAMA_NUM_PREDICT` | `440` | Max tokens for Fast Deep Intel JSON dossiers |
| `AEGIS_OLLAMA_VISION_NUM_PREDICT` | `380` | Max tokens for Vision Pixel Scan JSON dossiers |
| `AEGIS_FABRIC_MODE` | `hybrid` | `hybrid` (local ECDSA + Merkle chain) or `fabric-gateway` |
| `AEGIS_FABRIC_GATEWAY_URL` | `""` | Optional live Hyperledger Fabric Gateway REST endpoint |

---

## 6. How to Migrate to Your New Laptop

### Step 1: What to Copy
Copy the **`Aegis - v1`** project folder to your new laptop (via USB drive, ZIP, or Git).
- **Skip copying** `.venv/` and `frontend/node_modules/` (they are platform-specific and recreated cleanly in Step 2).
- **Optional to copy:** `backend/*.pt`, `backend/*_openvino_model/`, and `backend/evidence_vault/keys/` (if not copied, models auto-download and keys auto-generate on first launch).

### Step 2: Automated Setup (Recommended)
On your new Windows laptop (after installing **Python**, **Node.js**, and **Ollama**):
```powershell
cd "path\to\Aegis - v1"
.\setup_new_laptop.ps1
```
This script creates `.venv`, installs all Python dependencies (`backend/requirements.txt`), installs all Node.js packages (`frontend/`), pulls `qwen2.5vl:3b` and `qwen2.5:1.5b` in Ollama, builds the frontend, and runs `pytest`.

### Step 3: Manual Setup (Alternative)
```powershell
# 1. Python virtual environment & backend packages
py -m venv .venv
.\.venv\Scripts\python.exe -m pip install --upgrade pip
.\.venv\Scripts\python.exe -m pip install -r backend\requirements.txt

# 2. Frontend packages & build check
cd frontend
npm install
npm run build
cd ..

# 3. Pull free local Ollama models
ollama pull qwen2.5vl:3b
ollama pull qwen2.5:1.5b

# 4. Run verification tests
cd backend
..\.venv\Scripts\python.exe -m pytest -v tests/test_aegis_pipeline.py
```

### Step 4: Launch AEGIS
Run `.\start_aegis.ps1` (starts Ollama + Backend on port `8000` + Frontend on port `5173`), then open:
- **Dashboard:** `http://127.0.0.1:5173/` (or `http://localhost:5173/`)
- **API Docs (Swagger):** `http://127.0.0.1:8000/docs`

---

## 7. Connecting Real Cameras
1. **Laptop / USB Webcam:** Auto-detected on startup as `CAM-01` via DirectShow (`CAP_DSHOW`). If another app (Zoom/Teams/Camera app) is holding the webcam, close it first.
2. **Phone Camera (Wi-Fi):**
   - Install **IP Webcam** (Android — tap *Start server*) or **DroidCam** on the same Wi-Fi network as your laptop.
   - Click **+ Connect Laptop / Phone / CCTV** → **Phone Camera**, enter the phone URL (e.g. `http://192.168.1.25:8080`), click **Test Feed** (AEGIS auto-probes `/video`, `/videofeed`, `/mjpeg`, `/shot.jpg`), then **Add & Start AI Pipeline**.
3. **RTSP IP CCTV Camera:** Select **CCTV / RTSP IP**, enter `rtsp://user:password@camera-ip:554/stream1`, click **Test Feed**, and connect.
4. **Uploaded Video Footage:** Select **Video File** to upload `.mp4`/`.avi` surveillance clips for AI detection & reporting.

---

## 8. Key API Endpoints Reference
- **System:** `GET /api/health`, `GET /api/stats/summary`
- **Cameras & Zones:** `GET /api/cameras`, `GET /api/cameras/discover`, `POST /api/cameras/test-connection`, `POST /api/cameras`, `POST /api/cameras/upload-video`, `DELETE /api/cameras/{camera_code}`, `PUT /api/cameras/{camera_code}/zones`, `GET /api/cameras/{camera_code}/stream`
- **Behavior, Reports & Live AI Q&A:** `GET /api/reports/camera/{camera_code}`, `POST /api/reports/camera/{camera_code}/generate?minutes=30&mode=fast|vision`, `POST /api/reports/camera/{camera_code}/ask` *(body: `{"question": "...", "mode": "fast"|"vision"}`)*
- **Tracking & Incidents:** `GET /api/tracking/telemetry`, `GET /api/incidents`, `GET /api/incidents/{id}/replay`, `PATCH /api/incidents/{id}/status`, `POST /api/incidents/{id}/reanalyze?mode=fast|vision`
- **Alerts & WebSocket:** `GET /api/alerts`, `POST /api/alerts/{id}/acknowledge`, `WS /ws/live`, `WS /ws/ingest/{camera_code}`
- **Blockchain:** `GET /api/blockchain/evidence`, `POST /api/blockchain/verify`, `POST /api/blockchain/verify-upload`
