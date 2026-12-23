import React, { useEffect, useRef, useState } from 'react';
import {
  BrainCircuit,
  Camera,
  CheckCircle2,
  Compass,
  Eye,
  FileBarChart2,
  Laptop,
  Maximize2,
  Moon,
  PencilRuler,
  Plus,
  Radio,
  RefreshCw,
  Smartphone,
  Timer,
  Trash2,
  Upload,
  UserCheck,
  Video,
  Wifi,
  X,
} from 'lucide-react';
import { apiDelete, apiGet, apiPost, apiPut, apiUploadForm } from '../api';
import { BEHAVIOR_LABELS } from '../humanize';
import IntelligenceDossierCard from './IntelligenceDossierCard';

const SOURCE_TABS = [
  { id: 'webcam', label: 'Laptop / USB Cam', icon: Laptop },
  { id: 'phone_ip', label: 'Phone Camera', icon: Smartphone },
  { id: 'rtsp', label: 'CCTV / RTSP IP', icon: Video },
  { id: 'video_file', label: 'Video File', icon: Upload },
];

const BEHAVIOR_BADGE = {
  PERSON_DOWN: 'bg-red-500/20 border-red-500/60 text-red-200',
  CROUCHING: 'bg-amber-500/20 border-amber-500/60 text-amber-200',
  HANDS_RAISED: 'bg-orange-500/20 border-orange-500/60 text-orange-200',
  HAND_RAISED: 'bg-cyan-500/20 border-cyan-500/50 text-cyan-200',
  ARM_EXTENDED: 'bg-orange-500/20 border-orange-500/60 text-orange-200',
  LEANING_LOW: 'bg-amber-500/20 border-amber-500/50 text-amber-200',
  SPRINTING: 'bg-red-500/20 border-red-500/50 text-red-200',
  RECON_SCANNING: 'bg-orange-500/20 border-orange-500/60 text-orange-200',
  PACING_ERRATIC: 'bg-amber-500/20 border-amber-500/50 text-amber-200',
  LOITERING: 'bg-yellow-500/20 border-yellow-500/50 text-yellow-200',
  WALKING: 'bg-emerald-500/15 border-emerald-500/40 text-emerald-200',
  STANDING: 'bg-emerald-500/10 border-emerald-500/30 text-emerald-300',
};

const CameraStreamImage = React.memo(function CameraStreamImage({ cameraCode, name }) {
  return (
    <img
      src={`/api/cameras/${cameraCode}/stream`}
      alt={name}
      className="w-full h-full object-contain"
    />
  );
});

const CameraCard = React.memo(function CameraCard({
  cam,
  camTele,
  onEditZones,
  onOpenReport,
  onExpand,
  onRestart,
  onDelete,
  onAskVision,
  visionLoading,
  visionNote,
}) {
  const tracks = camTele?.active_tracks || [];
  const fps = camTele?.current_fps ?? cam.current_fps ?? 0;
  const aiFps = camTele?.ai_fps ?? 0;
  const status = camTele?.status || cam.status;
  const nightMode = camTele?.night_mode ?? cam.night_mode;
  const integrityStatus = camTele?.camera_integrity_status || 'CLEAR';
  const liveSummary = camTele?.live_summary || 'Area clear. Scanning optical sector...';
  const personTracks = tracks.filter((t) => t.object_class === 'person');
  const otherTracks = tracks.filter((t) => t.object_class !== 'person');

  return (
    <div className="tactical-panel rounded-2xl overflow-hidden transition-all">
      {/* Camera Top Bar */}
      <div className="flex flex-wrap items-center justify-between gap-2 px-4 py-2.5 border-b border-slate-800/80 bg-slate-950/75">
        <div className="flex items-center gap-3">
          <span
            className={`inline-flex items-center gap-1.5 rounded-md px-2.5 py-1 text-[11px] font-mono font-bold border ${
              status === 'ONLINE'
                ? 'bg-emerald-500/15 text-emerald-300 border-emerald-500/40'
                : 'bg-amber-500/15 text-amber-300 border-amber-500/40'
            }`}
          >
            <span
              className={`w-2 h-2 rounded-full ${
                status === 'ONLINE' ? 'bg-emerald-400 animate-pulse' : 'bg-amber-400'
              }`}
            />
            {cam.camera_code}
          </span>
          <div>
            <div className="text-xs font-bold tracking-wide text-white">{cam.name}</div>
            <div className="text-[11px] text-slate-400">
              {cam.source_type.toUpperCase()} • {cam.location} • Sector {cam.sector}
            </div>
          </div>
        </div>

        <div className="flex items-center gap-1.5 text-[11px] font-mono">
          {nightMode && (
            <span className="inline-flex items-center gap-1 rounded-md bg-cyan-500/15 px-2 py-0.5 text-cyan-300 border border-cyan-500/30">
              <Moon className="w-3 h-3" /> NIGHT-CLAHE
            </span>
          )}
          {integrityStatus !== 'CLEAR' && integrityStatus !== 'NO_FRAME' && (
            <span
              title={camTele?.camera_integrity_note || integrityStatus}
              className={`inline-flex items-center gap-1 rounded-md px-2 py-0.5 border font-bold ${
                integrityStatus === 'OBSTRUCTED_DARK' || integrityStatus === 'OVEREXPOSED_GLARE' || integrityStatus === 'FROZEN'
                  ? 'bg-red-500/20 text-red-300 border-red-500/50 animate-pulse'
                  : 'bg-amber-500/15 text-amber-300 border-amber-500/40'
              }`}
            >
              {integrityStatus.replace('OBSTRUCTED_', '').replace('OVEREXPOSED_', '')}
            </span>
          )}
          <span className="rounded-md bg-slate-900 border border-slate-800 px-2 py-0.5 text-slate-200">
            {fps.toFixed(0)} FPS <span className="text-cyan-400">({aiFps.toFixed(1)} AI)</span>
          </span>
          <button
            onClick={() => onEditZones(cam)}
            title="Draw Restricted Zones"
            className="p-1.5 rounded-lg border border-transparent hover:border-amber-500/40 hover:bg-amber-500/10 text-amber-300 transition"
          >
            <PencilRuler className="w-3.5 h-3.5" />
          </button>
          <button
            onClick={() => onOpenReport(cam.camera_code)}
            title="Open Camera Report"
            className="p-1.5 rounded-lg border border-transparent hover:border-cyan-500/40 hover:bg-cyan-500/10 text-cyan-300 transition"
          >
            <FileBarChart2 className="w-3.5 h-3.5" />
          </button>
          <button
            onClick={() => onExpand(cam)}
            title="Expand Feed"
            className="p-1.5 rounded-lg border border-transparent hover:border-slate-700 hover:bg-slate-800 text-slate-300 transition"
          >
            <Maximize2 className="w-3.5 h-3.5" />
          </button>
          <button
            onClick={() => onRestart(cam.camera_code)}
            title="Reconnect / Restart Camera Feed"
            className="p-1.5 rounded-lg border border-transparent hover:border-emerald-500/40 hover:bg-emerald-500/10 text-emerald-300 transition"
          >
            <RefreshCw className="w-3.5 h-3.5" />
          </button>
          <button
            onClick={() => onDelete(cam.camera_code)}
            title="Disconnect Camera"
            className="p-1.5 rounded-lg border border-transparent hover:border-red-500/40 hover:bg-red-500/10 text-slate-400 hover:text-red-300 transition"
          >
            <Trash2 className="w-3.5 h-3.5" />
          </button>
        </div>
      </div>

      {/* Live Video Frame with Subtle Tactical Corner Reticles */}
      <div className="relative bg-black aspect-video group">
        <CameraStreamImage cameraCode={cam.camera_code} name={cam.name} />
        <div className="pointer-events-none absolute top-2 left-2 w-4 h-4 border-t-2 border-l-2 border-emerald-400/50" />
        <div className="pointer-events-none absolute top-2 right-2 w-4 h-4 border-t-2 border-r-2 border-emerald-400/50" />
        <div className="pointer-events-none absolute bottom-2 left-2 w-4 h-4 border-b-2 border-l-2 border-emerald-400/50" />
        <div className="pointer-events-none absolute bottom-2 right-2 w-4 h-4 border-b-2 border-r-2 border-emerald-400/50" />
      </div>

      {/* Plain-English Situation Summary & Structured Person Telemetry */}
      <div className="p-4 space-y-3.5 bg-slate-950/60 border-t border-slate-800/80">
        {(() => {
          const hasHigh = personTracks.some(
            (t) => t.has_weapon || t.behavior_label === 'PERSON_DOWN' || t.behavior_label === 'SPRINTING'
          );
          const hasCaution =
            !hasHigh &&
            personTracks.some(
              (t) =>
                ['CROUCHING', 'HANDS_RAISED', 'ARM_EXTENDED', 'RECON_SCANNING', 'PACING_ERRATIC', 'LOITERING'].includes(
                  t.behavior_label
                ) || t.has_phone_object
            );
          const stripCls = hasHigh
            ? 'border-red-500/40 bg-red-950/25'
            : hasCaution
              ? 'border-amber-500/35 bg-amber-950/20'
              : 'border-emerald-500/25 bg-emerald-950/15';
          const pillCls = hasHigh
            ? 'bg-red-500/25 border-red-500/50 text-red-200'
            : hasCaution
              ? 'bg-amber-500/20 border-amber-500/45 text-amber-200'
              : 'bg-emerald-500/20 border-emerald-500/45 text-emerald-200';
          const pillTxt = hasHigh ? 'ALERT' : hasCaution ? 'CAUTION' : 'ALL CLEAR';

          return (
            <div className={`flex flex-wrap sm:flex-nowrap items-start justify-between gap-3 rounded-xl border px-3.5 py-2.5 ${stripCls}`}>
              <div className="space-y-1 min-w-0">
                <div className="flex items-center gap-2">
                  <span className={`rounded-md border px-1.5 py-0.2 text-[9px] font-mono font-bold tracking-wider ${pillCls}`}>
                    {pillTxt}
                  </span>
                  <span className="font-mono text-[10px] uppercase tracking-wider text-slate-400">
                    Live Scene Summary
                  </span>
                </div>
                <p className="text-xs text-slate-100 leading-relaxed">{liveSummary}</p>
              </div>
              <button
                disabled={visionLoading}
                onClick={() => onAskVision(cam.camera_code)}
                className="shrink-0 inline-flex items-center gap-1.5 rounded-xl border border-cyan-500/45 bg-cyan-500/15 px-3 py-1.5 text-[11px] font-semibold text-cyan-200 hover:bg-cyan-500/25 disabled:opacity-50 transition"
              >
                <BrainCircuit className={`w-3.5 h-3.5 ${visionLoading ? 'animate-spin' : ''}`} />
                {visionLoading ? 'Analyzing…' : 'Deep AI Check'}
              </button>
            </div>
          );
        })()}

        {visionNote?.dossier ? (
          <IntelligenceDossierCard dossier={visionNote.dossier} modelUsed={visionNote.model} compact />
        ) : visionNote ? (
          <div className="rounded-xl border border-cyan-500/35 bg-cyan-950/25 px-3.5 py-2.5 text-xs text-cyan-50 leading-relaxed">
            <div className="text-[10px] font-mono uppercase tracking-wider text-cyan-300 font-semibold mb-1">
              Ollama Vision Assessment ({visionNote.model})
            </div>
            {visionNote.text}
          </div>
        ) : null}

        {/* Per-Person Behavioral Telemetry Cards */}
        {personTracks.length > 0 && (
          <div className="grid grid-cols-1 md:grid-cols-2 gap-2.5">
            {personTracks.map((t) => {
              const isHigh = t.has_weapon || t.behavior_label === 'PERSON_DOWN' || t.behavior_label === 'SPRINTING';
              const isWatch =
                !isHigh &&
                (['CROUCHING', 'HANDS_RAISED', 'ARM_EXTENDED', 'RECON_SCANNING', 'PACING_ERRATIC', 'LOITERING'].includes(
                  t.behavior_label
                ) ||
                  t.has_phone_object ||
                  t.head_scan_transitions >= 2);
              const accentBorder = isHigh
                ? 'border-l-red-500'
                : isWatch
                  ? 'border-l-amber-400'
                  : 'border-l-emerald-400';

              const chips = [];
              if (t.has_weapon) chips.push({ label: 'WEAPON', cls: 'bg-red-500/25 border-red-500/50 text-red-200' });
              if (t.has_phone_object && t.front_recording_stance)
                chips.push({ label: 'FILMING', cls: 'bg-amber-500/20 border-amber-500/45 text-amber-200' });
              else if (t.has_phone_object)
                chips.push({ label: 'PHONE', cls: 'bg-cyan-500/15 border-cyan-500/40 text-cyan-200' });
              if (t.head_scan_transitions >= 2)
                chips.push({ label: `SCAN ${t.head_scan_transitions}x`, cls: 'bg-orange-500/20 border-orange-500/45 text-orange-200' });
              if (t.wrist_speed_norm >= 1.65)
                chips.push({ label: 'AGITATED', cls: 'bg-red-500/20 border-red-500/40 text-red-200' });
              if (t.has_bag) chips.push({ label: 'BAG', cls: 'bg-slate-800 border-slate-700 text-slate-200' });
              if (t.wrist_near_waist)
                chips.push({ label: 'WAIST/POCKET', cls: 'bg-amber-500/15 border-amber-500/35 text-amber-200' });
              if (t.hand_near_ear && !t.has_phone_object)
                chips.push({ label: 'HAND/FACE', cls: 'bg-slate-800 border-slate-700 text-slate-300' });
              if (t.zone_name)
                chips.push({ label: t.zone_name, cls: 'bg-purple-500/15 border-purple-500/40 text-purple-200' });

              const confPct = Math.min(100, Math.round((t.confidence || 0) * 100));

              return (
                <div
                  key={`${cam.camera_code}-${t.local_track_id}`}
                  className={`rounded-xl border border-slate-800/90 border-l-4 ${accentBorder} bg-slate-900/75 p-3 space-y-2.5`}
                >
                  <div className="flex items-center justify-between gap-2">
                    <div className="flex items-center gap-1.5 font-mono text-xs font-bold text-white">
                      <UserCheck className="w-3.5 h-3.5 text-emerald-400" />
                      {t.global_track_id}
                    </div>
                    <span
                      className={`rounded-md border px-2 py-0.5 text-[10px] font-semibold ${
                        BEHAVIOR_BADGE[t.behavior_label] || BEHAVIOR_BADGE.STANDING
                      }`}
                    >
                      {BEHAVIOR_LABELS[t.behavior_label] || t.behavior_label}
                    </span>
                  </div>

                  {/* Confidence Bar */}
                  <div className="space-y-1">
                    <div className="flex justify-between text-[10px] font-mono text-slate-400 tabular-nums">
                      <span>Confidence</span>
                      <span className="text-emerald-300 font-semibold">{confPct}%</span>
                    </div>
                    <div className="h-1.5 rounded-full bg-slate-800 overflow-hidden">
                      <div
                        className="h-full bg-gradient-to-r from-emerald-500 to-cyan-400 rounded-full"
                        style={{ width: `${confPct}%` }}
                      />
                    </div>
                  </div>

                  {/* Scannable 3-column Metric Row */}
                  <div className="grid grid-cols-3 gap-1.5 text-[10px] font-mono text-slate-300 tabular-nums">
                    <div className="rounded-lg bg-slate-950/60 border border-slate-800/80 px-2 py-1 flex items-center gap-1 truncate">
                      <Compass className="w-3 h-3 text-cyan-400 shrink-0" />
                      <span className="truncate">{(t.movement_dir || 'STATIC').replace('MOVING_', '')}</span>
                    </div>
                    <div className="rounded-lg bg-slate-950/60 border border-slate-800/80 px-2 py-1 flex items-center gap-1 truncate">
                      <Eye className="w-3 h-3 text-amber-400 shrink-0" />
                      <span className="truncate">{(t.head_yaw || 'FWD').replace('LOOKING_', '').replace('FORWARD', 'FWD')}</span>
                    </div>
                    <div className="rounded-lg bg-slate-950/60 border border-slate-800/80 px-2 py-1 flex items-center gap-1 truncate">
                      <Timer className="w-3 h-3 text-emerald-400 shrink-0" />
                      <span>{t.dwell_seconds}s</span>
                    </div>
                  </div>

                  {/* Multi-Flag Behavior Chips */}
                  {chips.length > 0 && (
                    <div className="flex flex-wrap gap-1 pt-0.5">
                      {chips.map((c, idx) => (
                        <span
                          key={idx}
                          className={`rounded-md border px-1.5 py-0.5 text-[9px] font-mono font-bold tracking-wide ${c.cls}`}
                        >
                          {c.label}
                        </span>
                      ))}
                    </div>
                  )}
                </div>
              );
            })}
          </div>
        )}

        {otherTracks.length > 0 && (
          <div className="flex flex-wrap gap-1.5">
            {otherTracks.map((t) => (
              <span
                key={`${cam.camera_code}-${t.local_track_id}`}
                className="inline-flex items-center gap-1.5 rounded-md border border-slate-700 bg-slate-900 px-2.5 py-1 text-[11px] font-mono text-slate-200"
              >
                {t.global_track_id} • {t.object_class.toUpperCase()} ({Math.round((t.confidence || 0) * 100)}%)
              </span>
            ))}
          </div>
        )}
      </div>
    </div>
  );
});

export default function CameraGrid({ cameras, telemetry, onCameraChanged, onOpenReport, onToast }) {
  const [focusedCam, setFocusedCam] = useState(null);
  const [showAddModal, setShowAddModal] = useState(false);
  const [zoneEditorCam, setZoneEditorCam] = useState(null);
  const [zonePoints, setZonePoints] = useState([]);
  const [zoneName, setZoneName] = useState('Restricted Entry Zone');
  const [zoneSensitivity, setZoneSensitivity] = useState('RESTRICTED');

  const [visionNotes, setVisionNotes] = useState({});
  const [visionBusy, setVisionBusy] = useState({});

  const [discovered, setDiscovered] = useState({ local_webcams: [], lan_ip: '127.0.0.1' });
  const [scanning, setScanning] = useState(false);
  const [testResult, setTestResult] = useState(null);
  const [testing, setTesting] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [videoFile, setVideoFile] = useState(null);

  const [form, setForm] = useState({
    camera_code: 'CAM-02',
    name: 'Mobile Phone Tactical Cam',
    location: 'Forward Post / Mobile Unit',
    sector: 'BRAVO',
    source_type: 'phone_ip',
    source_uri: 'http://192.168.1.25:8080/video',
  });

  const zoneSvgRef = useRef(null);

  const handleAskVision = async (cameraCode) => {
    setVisionBusy((p) => ({ ...p, [cameraCode]: true }));
    try {
      const res = await apiPost(`/api/reports/camera/${cameraCode}/generate?minutes=15`, {});
      setVisionNotes((p) => ({
        ...p,
        [cameraCode]: { model: res.ai_model_used, text: res.ai_scene_summary, dossier: res.intelligence },
      }));
    } catch (err) {
      onToast(`Ollama Vision error: ${err.message}`, true);
    } finally {
      setVisionBusy((p) => ({ ...p, [cameraCode]: false }));
    }
  };

  const scanDevices = async () => {
    setScanning(true);
    try {
      const res = await apiGet('/api/cameras/discover');
      setDiscovered(res);
    } catch (err) {
      onToast(`Hardware scan failed: ${err.message}`, true);
    } finally {
      setScanning(false);
    }
  };

  useEffect(() => {
    if (showAddModal) {
      const nextNum = cameras.length + 1;
      setForm((prev) => ({
        ...prev,
        camera_code: `CAM-${String(nextNum).padStart(2, '0')}`,
      }));
      setTestResult(null);
      scanDevices();
    }
  }, [showAddModal, cameras.length]);

  const handleTestConnection = async () => {
    setTesting(true);
    setTestResult(null);
    try {
      const res = await apiPost('/api/cameras/test-connection', {
        source_type: form.source_type,
        source_uri: form.source_uri,
      });
      setTestResult(res);
      if (res.ok && res.resolved_uri) {
        setForm((f) => ({ ...f, source_uri: res.resolved_uri }));
      }
    } catch (err) {
      setTestResult({ ok: false, error: err.message });
    } finally {
      setTesting(false);
    }
  };

  const handleAddCamera = async (e) => {
    e.preventDefault();
    setSubmitting(true);
    try {
      if (form.source_type === 'video_file') {
        if (!videoFile) throw new Error('Please choose a video file first.');
        const fd = new FormData();
        fd.append('camera_code', form.camera_code);
        fd.append('name', form.name);
        fd.append('location', form.location);
        fd.append('sector', form.sector);
        fd.append('file', videoFile);
        await apiUploadForm('/api/cameras/upload-video', fd);
      } else {
        await apiPost('/api/cameras', {
          ...form,
          night_vision_enhance: true,
          zones: [],
        });
      }
      setShowAddModal(false);
      onCameraChanged();
      onToast(`Connected ${form.camera_code} (${form.name}) to live AI pipeline.`);
    } catch (err) {
      onToast(`Failed to connect camera: ${err.message}`, true);
    } finally {
      setSubmitting(false);
    }
  };

  const handleRestartCamera = async (cameraCode) => {
    try {
      await apiPost(`/api/cameras/${cameraCode}/restart`, {});
      onToast(`Reconnecting ${cameraCode}…`);
    } catch (err) {
      onToast(`Could not restart ${cameraCode}: ${err.message}`, true);
    }
  };

  const handleDeleteCamera = async (cameraCode) => {
    try {
      await apiDelete(`/api/cameras/${cameraCode}`);
      onCameraChanged();
      onToast(`Disconnected camera ${cameraCode}.`);
    } catch (err) {
      onToast(`Failed to remove camera: ${err.message}`, true);
    }
  };

  const handleZoneCanvasClick = (e) => {
    if (!zoneSvgRef.current) return;
    const rect = zoneSvgRef.current.getBoundingClientRect();
    const x = Math.max(0, Math.min(1, (e.clientX - rect.left) / rect.width));
    const y = Math.max(0, Math.min(1, (e.clientY - rect.top) / rect.height));
    setZonePoints((pts) => [...pts, [Number(x.toFixed(3)), Number(y.toFixed(3))]]);
  };

  const handleSaveZone = async () => {
    if (!zoneEditorCam || zonePoints.length < 3) {
      onToast('Click at least 3 points on the video to define a restricted zone polygon.', true);
      return;
    }
    const existing = zoneEditorCam.zones || [];
    const newZone = {
      zone_id: `Z-${zoneEditorCam.camera_code}-${Date.now().toString().slice(-4)}`,
      name: zoneName || 'Restricted Zone',
      sensitivity: zoneSensitivity,
      polygon: zonePoints,
    };
    try {
      await apiPut(`/api/cameras/${zoneEditorCam.camera_code}/zones`, {
        zones: [...existing, newZone],
      });
      setZonePoints([]);
      setZoneEditorCam(null);
      onCameraChanged();
      onToast(`Added ${zoneSensitivity} zone "${newZone.name}" to ${zoneEditorCam.camera_code}.`);
    } catch (err) {
      onToast(`Failed to save zone: ${err.message}`, true);
    }
  };

  const handleClearZones = async (cam) => {
    try {
      await apiPut(`/api/cameras/${cam.camera_code}/zones`, { zones: [] });
      setZoneEditorCam((prev) => (prev ? { ...prev, zones: [] } : null));
      onCameraChanged();
      onToast(`Cleared all zones on ${cam.camera_code}.`);
    } catch (err) {
      onToast(`Failed to clear zones: ${err.message}`, true);
    }
  };

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h2 className="text-sm font-bold uppercase tracking-wider text-emerald-300 flex items-center gap-2">
            <Radio className="w-4 h-4 animate-pulse text-emerald-400" />
            Live Multi-Device Surveillance Matrix
          </h2>
          <p className="text-xs text-slate-400">
            Hardware-accelerated YOLO11m + YOLO11s-Pose tracking across Laptop, Phone, and RTSP CCTV feeds.
          </p>
        </div>
        <button
          onClick={() => setShowAddModal(true)}
          className="inline-flex items-center gap-1.5 rounded-xl border border-emerald-500/50 bg-emerald-500/15 px-4 py-2 text-xs font-semibold text-emerald-200 hover:bg-emerald-500/25 transition shadow-lg shadow-emerald-950/30"
        >
          <Plus className="w-4 h-4" />
          Connect Laptop / Phone / CCTV
        </button>
      </div>

      {cameras.length === 0 ? (
        <div className="tactical-panel rounded-2xl p-10 text-center space-y-3">
          <Camera className="w-10 h-10 text-slate-500 mx-auto" />
          <div className="text-sm font-semibold text-slate-200">No Active Cameras Connected</div>
          <p className="text-xs text-slate-400 max-w-md mx-auto">
            Connect your Laptop Webcam, Phone Camera (IP Webcam / DroidCam), RTSP CCTV Camera, or upload a Video File.
          </p>
          <button
            onClick={() => setShowAddModal(true)}
            className="inline-flex items-center gap-1.5 rounded-xl bg-emerald-600 px-4 py-2 text-xs font-semibold text-white hover:bg-emerald-500"
          >
            <Plus className="w-4 h-4" /> Connect Camera
          </button>
        </div>
      ) : (
        <div className={`grid gap-4 ${cameras.length === 1 ? 'grid-cols-1' : 'grid-cols-1 xl:grid-cols-2'}`}>
          {cameras.map((cam) => (
            <CameraCard
              key={cam.camera_code}
              cam={cam}
              camTele={telemetry?.cameras?.[cam.camera_code]}
              onEditZones={(c) => {
                setZoneEditorCam(c);
                setZonePoints([]);
              }}
              onOpenReport={onOpenReport}
              onExpand={setFocusedCam}
              onRestart={handleRestartCamera}
              onDelete={handleDeleteCamera}
              onAskVision={handleAskVision}
              visionLoading={Boolean(visionBusy[cam.camera_code])}
              visionNote={visionNotes[cam.camera_code]}
            />
          ))}
        </div>
      )}

      {focusedCam && (
        <div className="fixed inset-0 z-50 bg-black/85 backdrop-blur-sm flex items-center justify-center p-4">
          <div className="w-full max-w-5xl rounded-2xl border border-slate-700 bg-slate-950 overflow-hidden shadow-2xl">
            <div className="flex items-center justify-between px-4 py-3 border-b border-slate-800">
              <div className="flex items-center gap-2">
                <Camera className="w-4 h-4 text-emerald-400" />
                <span className="font-mono text-sm font-semibold text-white">
                  {focusedCam.camera_code} — {focusedCam.name}
                </span>
              </div>
              <button
                onClick={() => setFocusedCam(null)}
                className="p-1.5 rounded-lg hover:bg-slate-800 text-slate-400 hover:text-white"
              >
                <X className="w-4 h-4" />
              </button>
            </div>
            <div className="bg-black aspect-video">
              <CameraStreamImage cameraCode={focusedCam.camera_code} name={focusedCam.name} />
            </div>
          </div>
        </div>
      )}

      {zoneEditorCam && (
        <div className="fixed inset-0 z-50 bg-black/85 backdrop-blur-sm flex items-center justify-center p-4">
          <div className="w-full max-w-4xl rounded-2xl border border-slate-700 bg-slate-900 p-5 space-y-4 shadow-2xl">
            <div className="flex items-center justify-between">
              <div>
                <h3 className="text-sm font-semibold uppercase tracking-wider text-amber-300 flex items-center gap-2">
                  <PencilRuler className="w-4 h-4" />
                  Draw Restricted Perimeter Zone — {zoneEditorCam.camera_code}
                </h3>
                <p className="text-xs text-slate-400">
                  Click 3 or more corners directly on the camera feed below, then click Save Zone.
                </p>
              </div>
              <button onClick={() => setZoneEditorCam(null)} className="text-slate-400 hover:text-white">
                <X className="w-5 h-5" />
              </button>
            </div>

            <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
              <input
                value={zoneName}
                onChange={(e) => setZoneName(e.target.value)}
                placeholder="Zone Name (e.g. Armory Door)"
                className="rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-xs text-white"
              />
              <select
                value={zoneSensitivity}
                onChange={(e) => setZoneSensitivity(e.target.value)}
                className="rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-xs text-white"
              >
                <option value="CRITICAL">CRITICAL (High Alert Breach)</option>
                <option value="RESTRICTED">RESTRICTED (Unauthorized Entry)</option>
                <option value="MONITORED">MONITORED (Loitering Watch)</option>
              </select>
              <div className="flex gap-2">
                <button
                  type="button"
                  onClick={() => setZonePoints([])}
                  className="flex-1 rounded-lg border border-slate-700 px-3 py-2 text-xs text-slate-300 hover:bg-slate-800"
                >
                  Reset ({zonePoints.length})
                </button>
                <button
                  type="button"
                  onClick={() => handleClearZones(zoneEditorCam)}
                  className="rounded-lg border border-red-500/40 bg-red-500/15 px-3 py-2 text-xs text-red-200 hover:bg-red-500/25"
                >
                  Clear All
                </button>
              </div>
            </div>

            <div className="relative bg-black rounded-xl overflow-hidden border border-slate-800 aspect-video select-none">
              <img
                src={`/api/cameras/${zoneEditorCam.camera_code}/stream`}
                alt={zoneEditorCam.name}
                className="w-full h-full object-fill pointer-events-none"
              />
              <svg
                ref={zoneSvgRef}
                onClick={handleZoneCanvasClick}
                viewBox="0 0 100 100"
                preserveAspectRatio="none"
                className="absolute inset-0 w-full h-full cursor-crosshair"
              >
                {zonePoints.length >= 2 && (
                  <polygon
                    points={zonePoints.map(([x, y]) => `${x * 100},${y * 100}`).join(' ')}
                    fill="rgba(245, 158, 11, 0.25)"
                    stroke="#fbbf24"
                    strokeWidth="0.6"
                  />
                )}
                {zonePoints.map(([x, y], idx) => (
                  <circle key={idx} cx={x * 100} cy={y * 100} r="1.2" fill="#34d399" />
                ))}
              </svg>
            </div>

            <div className="flex justify-end gap-2">
              <button
                type="button"
                onClick={() => setZoneEditorCam(null)}
                className="rounded-lg border border-slate-700 px-4 py-2 text-xs text-slate-300"
              >
                Cancel
              </button>
              <button
                type="button"
                onClick={handleSaveZone}
                className="rounded-lg bg-amber-500 px-4 py-2 text-xs font-semibold text-slate-950 hover:bg-amber-400"
              >
                Save Zone Polygon
              </button>
            </div>
          </div>
        </div>
      )}

      {showAddModal && (
        <div className="fixed inset-0 z-50 bg-black/80 backdrop-blur-sm flex items-center justify-center p-4">
          <form
            onSubmit={handleAddCamera}
            className="w-full max-w-2xl max-h-[92vh] overflow-y-auto rounded-2xl border border-slate-700 bg-slate-900 p-5 space-y-4 shadow-2xl"
          >
            <div className="flex items-center justify-between">
              <h3 className="text-sm font-semibold uppercase tracking-wider text-emerald-300">
                Connect Real Camera (Laptop / Phone / RTSP CCTV / Video)
              </h3>
              <button
                type="button"
                onClick={() => setShowAddModal(false)}
                className="text-slate-400 hover:text-white"
              >
                <X className="w-4 h-4" />
              </button>
            </div>

            <div className="grid grid-cols-2 sm:grid-cols-4 gap-2">
              {SOURCE_TABS.map((tab) => {
                const Icon = tab.icon;
                const active = form.source_type === tab.id;
                return (
                  <button
                    key={tab.id}
                    type="button"
                    onClick={() => {
                      setTestResult(null);
                      setForm((f) => ({
                        ...f,
                        source_type: tab.id,
                        name:
                          tab.id === 'webcam'
                            ? 'Laptop / USB Camera'
                            : tab.id === 'phone_ip'
                            ? 'Mobile Phone Tactical Cam'
                            : tab.id === 'rtsp'
                            ? 'Sector Perimeter IP CCTV'
                            : 'Recorded CCTV Footage',
                        source_uri:
                          tab.id === 'webcam'
                            ? '0'
                            : tab.id === 'phone_ip'
                            ? 'http://192.168.1.25:8080/video'
                            : tab.id === 'rtsp'
                            ? 'rtsp://admin:password@192.168.1.100:554/stream1'
                            : '',
                      }));
                    }}
                    className={`flex flex-col items-center gap-1 rounded-xl border p-2.5 text-xs font-semibold transition ${
                      active
                        ? 'border-emerald-400 bg-emerald-500/20 text-emerald-200'
                        : 'border-slate-800 bg-slate-950 text-slate-400 hover:text-white'
                    }`}
                  >
                    <Icon className="w-4 h-4" />
                    <span>{tab.label}</span>
                  </button>
                );
              })}
            </div>

            {form.source_type === 'webcam' && (
              <div className="rounded-xl border border-slate-800 bg-slate-950/70 p-3 space-y-2">
                <div className="flex items-center justify-between text-xs">
                  <span className="font-semibold text-slate-300">Auto-Detected Laptop / USB Webcams</span>
                  <button
                    type="button"
                    onClick={scanDevices}
                    className="inline-flex items-center gap-1 text-emerald-300 hover:underline"
                  >
                    <RefreshCw className={`w-3 h-3 ${scanning ? 'animate-spin' : ''}`} /> Rescan
                  </button>
                </div>
                {discovered.local_webcams.length > 0 ? (
                  <div className="flex flex-wrap gap-2">
                    {discovered.local_webcams.map((hw) => (
                      <button
                        key={hw.index}
                        type="button"
                        onClick={() =>
                          setForm((f) => ({
                            ...f,
                            source_uri: String(hw.index),
                            name: hw.label,
                          }))
                        }
                        className={`rounded-lg border px-3 py-1.5 text-xs font-mono ${
                          form.source_uri === String(hw.index)
                            ? 'border-emerald-400 bg-emerald-500/20 text-emerald-200'
                            : 'border-slate-700 bg-slate-900 text-slate-300'
                        }`}
                      >
                        Index {hw.index}: {hw.label} ({hw.resolution})
                      </button>
                    ))}
                  </div>
                ) : (
                  <p className="text-[11px] text-amber-300">
                    No free webcam detected (it may already be in use by CAM-01 or another app).
                  </p>
                )}
              </div>
            )}

            {form.source_type === 'phone_ip' && (
              <div className="rounded-xl border border-cyan-500/30 bg-cyan-950/20 p-3 text-[11px] text-cyan-100 space-y-1">
                <div className="font-semibold text-cyan-300 flex items-center gap-1.5">
                  <Wifi className="w-3.5 h-3.5" /> Phone Camera Setup (Same Wi-Fi as Laptop: {discovered.lan_ip})
                </div>
                <p>
                  1. On Android/iPhone, open <strong>IP Webcam</strong> (tap <em>Start server</em>) or <strong>DroidCam</strong>.
                </p>
                <p>
                  2. Enter the IP &amp; port shown on your phone (e.g. <code className="text-emerald-300">http://192.168.1.25:8080</code>) — AEGIS resolves <code>/video</code>, <code>/videofeed</code>, or <code>/shot.jpg</code> automatically.
                </p>
              </div>
            )}

            <div className="grid grid-cols-3 gap-3">
              <div>
                <label className="block text-xs text-slate-400 mb-1">Camera Code</label>
                <input
                  required
                  value={form.camera_code}
                  onChange={(e) => setForm({ ...form, camera_code: e.target.value })}
                  className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-xs font-mono text-white"
                />
              </div>
              <div>
                <label className="block text-xs text-slate-400 mb-1">Sector</label>
                <input
                  required
                  value={form.sector}
                  onChange={(e) => setForm({ ...form, sector: e.target.value })}
                  className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-xs text-white"
                />
              </div>
              <div>
                <label className="block text-xs text-slate-400 mb-1">Location</label>
                <input
                  required
                  value={form.location}
                  onChange={(e) => setForm({ ...form, location: e.target.value })}
                  className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-xs text-white"
                />
              </div>
            </div>

            <div>
              <label className="block text-xs text-slate-400 mb-1">Camera Name</label>
              <input
                required
                value={form.name}
                onChange={(e) => setForm({ ...form, name: e.target.value })}
                className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-xs text-white"
              />
            </div>

            {form.source_type === 'video_file' ? (
              <div>
                <label className="block text-xs text-slate-400 mb-1">CCTV Video File</label>
                <label className="flex items-center justify-center gap-2 rounded-lg border border-dashed border-slate-700 bg-slate-950 p-4 text-xs text-slate-300 cursor-pointer hover:border-emerald-500/60">
                  <Upload className="w-4 h-4 text-emerald-400" />
                  <span>{videoFile ? videoFile.name : 'Choose .mp4 / .avi surveillance footage'}</span>
                  <input
                    type="file"
                    accept="video/*"
                    className="hidden"
                    onChange={(e) => setVideoFile(e.target.files?.[0] || null)}
                  />
                </label>
              </div>
            ) : (
              <div className="space-y-2">
                <label className="block text-xs text-slate-400">
                  {form.source_type === 'webcam'
                    ? 'Webcam Device Index (0, 1, ...)'
                    : form.source_type === 'phone_ip'
                    ? 'Phone Camera IP / Stream URL'
                    : 'RTSP / HTTP CCTV Stream URL'}
                </label>
                <div className="flex gap-2">
                  <input
                    required
                    value={form.source_uri}
                    onChange={(e) => setForm({ ...form, source_uri: e.target.value })}
                    className="flex-1 rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-xs font-mono text-white"
                  />
                  <button
                    type="button"
                    disabled={testing}
                    onClick={handleTestConnection}
                    className="rounded-lg border border-cyan-500/40 bg-cyan-500/15 px-3 py-2 text-xs font-semibold text-cyan-200 hover:bg-cyan-500/25 disabled:opacity-50"
                  >
                    {testing ? 'Testing...' : 'Test Feed'}
                  </button>
                </div>

                {testResult && (
                  <div
                    className={`rounded-xl border p-3 text-xs space-y-2 ${
                      testResult.ok
                        ? 'border-emerald-500/40 bg-emerald-950/25 text-emerald-200'
                        : 'border-red-500/50 bg-red-950/30 text-red-200'
                    }`}
                  >
                    <div className="flex items-center gap-2 font-semibold">
                      <CheckCircle2 className="w-4 h-4" />
                      {testResult.ok
                        ? `Connected (${testResult.resolution}) — ${testResult.resolved_uri}`
                        : testResult.error}
                    </div>
                    {testResult.preview_b64 && (
                      <img
                        src={`data:image/jpeg;base64,${testResult.preview_b64}`}
                        alt="Live Test Preview"
                        className="rounded-lg border border-slate-700 max-h-44 object-contain"
                      />
                    )}
                  </div>
                )}
              </div>
            )}

            <div className="flex justify-end gap-2 pt-2">
              <button
                type="button"
                onClick={() => setShowAddModal(false)}
                className="rounded-lg border border-slate-700 px-4 py-2 text-xs text-slate-300 hover:bg-slate-800"
              >
                Cancel
              </button>
              <button
                disabled={submitting}
                type="submit"
                className="rounded-lg bg-emerald-600 px-4 py-2 text-xs font-semibold text-white hover:bg-emerald-500 disabled:opacity-50"
              >
                {submitting ? 'Connecting...' : 'Add & Start AI Pipeline'}
              </button>
            </div>
          </form>
        </div>
      )}
    </div>
  );
}
