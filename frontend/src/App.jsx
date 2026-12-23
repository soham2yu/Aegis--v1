import React, { useCallback, useEffect, useState } from 'react';
import {
  Activity,
  AlertTriangle,
  Bell,
  Camera,
  Cpu,
  Database,
  FileBarChart2,
  FileWarning,
  HardDrive,
  Lock,
  Moon,
  Radar,
  Search,
  Shield,
  ShieldAlert,
  Sun,
  Volume2,
  VolumeX,
  Zap,
} from 'lucide-react';
import { apiGet, createLiveSocket } from './api';
import AlertsPanel from './components/AlertsPanel';
import BlockchainVault from './components/BlockchainVault';
import CameraGrid from './components/CameraGrid';
import CameraReportsPanel from './components/CameraReportsPanel';
import CrossCameraTracker from './components/CrossCameraTracker';
import IncidentPanel from './components/IncidentPanel';
import SearchAndTracePanel from './components/SearchAndTracePanel';
import StorageAndOpsPanel from './components/StorageAndOpsPanel';

const TABS = [
  { id: 'live', label: 'Live Command', icon: Camera },
  { id: 'reports', label: 'Intel Reports', icon: FileBarChart2 },
  { id: 'search', label: 'Search & Agents', icon: Search },
  { id: 'tracking', label: 'Cross-Cam Re-ID', icon: Radar },
  { id: 'incidents', label: 'Incidents', icon: FileWarning },
  { id: 'blockchain', label: 'Evidence Vault', icon: Lock },
  { id: 'storage', label: 'Storage & Ops', icon: HardDrive },
];

function playAlertChime() {
  try {
    const AudioCtx = window.AudioContext || window.webkitAudioContext;
    if (!AudioCtx) return;
    const ctx = new AudioCtx();
    const osc = ctx.createOscillator();
    const gain = ctx.createGain();
    osc.type = 'triangle';
    osc.frequency.setValueAtTime(740, ctx.currentTime);
    osc.frequency.setValueAtTime(980, ctx.currentTime + 0.12);
    gain.gain.setValueAtTime(0.08, ctx.currentTime);
    gain.gain.exponentialRampToValueAtTime(0.001, ctx.currentTime + 0.35);
    osc.connect(gain);
    gain.connect(ctx.destination);
    osc.start();
    osc.stop(ctx.currentTime + 0.36);
  } catch {
    // browser autoplay policy may block until first click
  }
}

function KpiTile({ icon: Icon, label, value, sublabel, accent = 'emerald' }) {
  const palette = {
    emerald: 'text-emerald-400 bg-emerald-500/10 border-emerald-500/25',
    cyan: 'text-cyan-400 bg-cyan-500/10 border-cyan-500/25',
    red: 'text-red-400 bg-red-500/10 border-red-500/25',
    amber: 'text-amber-400 bg-amber-500/10 border-amber-500/25',
    slate: 'text-slate-300 bg-slate-800/70 border-slate-700/60',
  }[accent] || 'text-emerald-400 bg-emerald-500/10 border-emerald-500/25';

  const valueColor = {
    emerald: 'text-emerald-300',
    cyan: 'text-cyan-300',
    red: 'text-red-300',
    amber: 'text-amber-300',
    slate: 'text-white',
  }[accent] || 'text-white';

  return (
    <div className="surface-card rounded-2xl px-4 py-3 flex items-center gap-3.5">
      <div className={`w-10 h-10 rounded-xl border flex items-center justify-center shrink-0 ${palette}`}>
        <Icon className="w-4 h-4" />
      </div>
      <div className="min-w-0">
        <div className="text-[10px] font-mono uppercase tracking-wider text-slate-400 truncate">
          {label}
        </div>
        <div className="flex items-baseline gap-2">
          <span className={`text-xl font-bold font-mono tabular-nums leading-tight ${valueColor}`}>
            {value}
          </span>
          {sublabel && (
            <span className="text-[11px] text-slate-500 truncate">{sublabel}</span>
          )}
        </div>
      </div>
    </div>
  );
}

function StatusPill({ icon: Icon, label, value, online = true }) {
  return (
    <div className="inline-flex items-center gap-2 rounded-xl border border-slate-800/90 bg-slate-900/75 px-3 py-1.5 text-[11px]">
      <span
        className={`w-1.5 h-1.5 rounded-full shrink-0 ${
          online ? 'bg-emerald-400 shadow-[0_0_8px_rgba(52,211,153,0.75)]' : 'bg-amber-400'
        }`}
      />
      <Icon className="w-3.5 h-3.5 text-slate-400 shrink-0" />
      <span className="text-slate-500 font-medium hidden sm:inline">{label}</span>
      <span className="font-mono text-slate-200 truncate max-w-[180px]" title={value}>
        {value}
      </span>
    </div>
  );
}

export default function App() {
  const [activeTab, setActiveTab] = useState('live');
  const [health, setHealth] = useState(null);
  const [stats, setStats] = useState(null);
  const [cameras, setCameras] = useState([]);
  const [alerts, setAlerts] = useState([]);
  const [incidents, setIncidents] = useState([]);
  const [evidenceList, setEvidenceList] = useState([]);
  const [telemetry, setTelemetry] = useState({ cameras: {}, total_active_tracks: 0, recent_transits: [] });
  const [highlightedEvidence, setHighlightedEvidence] = useState(null);
  const [reportCamera, setReportCamera] = useState('');
  const [toast, setToast] = useState(null);
  const [soundEnabled, setSoundEnabled] = useState(false);
  const soundRef = React.useRef(false);
  soundRef.current = soundEnabled;

  const showToast = useCallback((message, isError = false) => {
    setToast({ message, isError });
    setTimeout(() => setToast(null), 4000);
  }, []);

  const fetchAll = useCallback(async () => {
    try {
      const [h, s, c, a, inc, ev] = await Promise.all([
        apiGet('/api/health'),
        apiGet('/api/stats/summary'),
        apiGet('/api/cameras'),
        apiGet('/api/alerts?limit=40'),
        apiGet('/api/incidents?limit=60'),
        apiGet('/api/blockchain/evidence?limit=60'),
      ]);
      setHealth(h);
      setStats(s);
      setCameras(c);
      setAlerts(a);
      setIncidents(inc);
      setEvidenceList(ev);
    } catch {
      // backend starting up
    }
  }, []);

  useEffect(() => {
    fetchAll();
    const poll = setInterval(async () => {
      try {
        const [h, s] = await Promise.all([apiGet('/api/health'), apiGet('/api/stats/summary')]);
        setHealth(h);
        setStats(s);
      } catch {
        // ignore transient errors
      }
    }, 15000);
    const ws = createLiveSocket((msg) => {
      if (msg.type === 'telemetry_update') {
        setTelemetry(msg.data);
      } else if (
        msg.type === 'alert_created' ||
        msg.type === 'incident_created' ||
        msg.type === 'incident_ai_updated' ||
        msg.type === 'alert_acknowledged' ||
        msg.type === 'evidence_anchored'
      ) {
        fetchAll();
        if (msg.type === 'alert_created') {
          showToast(`ALERT: ${msg.data.title}`, msg.data.severity === 'HIGH');
          if (soundRef.current && msg.data.severity === 'HIGH') {
            playAlertChime();
          }
        }
      }
    });
    return () => {
      clearInterval(poll);
      ws.close();
    };
  }, [fetchAll, showToast]);

  const unackCount = stats?.unacknowledged_alerts || 0;
  const highCount = stats?.risk_breakdown?.HIGH || 0;
  const medCount = stats?.risk_breakdown?.MEDIUM || 0;
  const blockCount = stats?.blockchain_blocks || 0;
  const onlineCams = Object.values(telemetry.cameras || {}).filter((c) => c.status === 'ONLINE').length || cameras.filter((c) => c.status === 'ONLINE').length;

  const shortAcc = health?.ai_accelerator
    ? health.ai_accelerator
        .replace('NVIDIA GeForce ', '')
        .replace(' Laptop GPU', '')
    : 'Loading…';

  return (
    <div className="min-h-screen text-slate-100 flex flex-col">
      {/* Clean Sticky Command Header */}
      <header className="border-b border-slate-800/80 bg-[#050912]/88 backdrop-blur-xl sticky top-0 z-30">
        <div className="max-w-[1640px] mx-auto px-4 lg:px-6 pt-3 pb-2.5 space-y-3">
          {/* Brand + Live System Health Strip */}
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div className="flex items-center gap-3">
              <div className="w-10 h-10 rounded-xl bg-gradient-to-br from-emerald-500/25 via-emerald-500/10 to-cyan-500/20 border border-emerald-500/40 flex items-center justify-center shadow-lg shadow-emerald-950/50">
                <Shield className="w-5 h-5 text-emerald-400" />
              </div>
              <div>
                <div className="flex items-center gap-2">
                  <h1 className="text-base font-extrabold tracking-[0.14em] text-white leading-none">
                    AEGIS C2
                  </h1>
                  <span className="rounded-full bg-emerald-500/15 border border-emerald-500/35 px-2 py-0.5 text-[10px] font-mono font-semibold text-emerald-300 tracking-wide">
                    v3.0 LIVE
                  </span>
                </div>
                <p className="text-[11px] text-slate-400 mt-0.5">
                  AI Surveillance &amp; Threat Intelligence Command Center
                </p>
              </div>
            </div>

            <div className="flex flex-wrap items-center gap-2">
              <StatusPill icon={Zap} label="Compute" value={shortAcc} online={Boolean(health?.yolo_ready)} />
              <StatusPill
                icon={Cpu}
                label="Vision"
                value={health?.yolo_model ? `${health.yolo_model.replace('.pt', '')} + Pose` : 'Loading…'}
                online={Boolean(health?.yolo_ready && health?.pose_ready)}
              />
              <StatusPill
                icon={Activity}
                label="LLM"
                value={
                  health?.ollama?.online
                    ? health.ollama.text_model || 'Online'
                    : 'Offline'
                }
                online={Boolean(health?.ollama?.online)}
              />
              <StatusPill
                icon={Database}
                label="DB"
                value={(health?.database_engine || 'connecting').replace(' (postgres-ready)', '')}
                online={Boolean(health?.database_engine)}
              />
              {health?.shift_context && (
                <StatusPill
                  icon={health.shift_context.is_high_alert_hours ? Moon : Sun}
                  label="Shift"
                  value={health.shift_context.label}
                  online={true}
                />
              )}
              <button
                type="button"
                onClick={() => setSoundEnabled((s) => !s)}
                title={soundEnabled ? 'Mute Urgent Alert Chime' : 'Enable Urgent Alert Chime'}
                className={`inline-flex items-center gap-1.5 rounded-xl border px-3 py-1.5 text-[11px] font-medium transition ${
                  soundEnabled
                    ? 'border-emerald-500/45 bg-emerald-500/15 text-emerald-200'
                    : 'border-slate-800 bg-slate-900/75 text-slate-400 hover:text-white'
                }`}
              >
                {soundEnabled ? <Volume2 className="w-3.5 h-3.5" /> : <VolumeX className="w-3.5 h-3.5" />}
                <span className="hidden sm:inline">{soundEnabled ? 'Sound On' : 'Muted'}</span>
              </button>
            </div>
          </div>

          {/* Segmented Navigation Bar */}
          <nav className="flex items-center gap-1 overflow-x-auto pb-0.5">
            {TABS.map((t) => {
              const Icon = t.icon;
              const active = activeTab === t.id;
              const badge =
                t.id === 'live' && unackCount > 0
                  ? { count: unackCount, cls: 'bg-red-500 text-white' }
                  : t.id === 'incidents' && incidents.length > 0
                    ? { count: incidents.length, cls: 'bg-slate-700 text-slate-200' }
                    : null;
              return (
                <button
                  key={t.id}
                  onClick={() => setActiveTab(t.id)}
                  className={`relative inline-flex items-center gap-2 rounded-xl px-3.5 py-2 text-xs font-semibold whitespace-nowrap transition ${
                    active
                      ? 'bg-emerald-500/15 text-emerald-200 border border-emerald-500/45 shadow-sm'
                      : 'text-slate-400 border border-transparent hover:text-slate-100 hover:bg-slate-800/60'
                  }`}
                >
                  <Icon className="w-3.5 h-3.5" />
                  {t.label}
                  {badge && (
                    <span className={`rounded-full px-1.5 py-0.2 text-[10px] font-mono font-bold tabular-nums ${badge.cls}`}>
                      {badge.count}
                    </span>
                  )}
                </button>
              );
            })}
          </nav>
        </div>
      </header>

      {/* Main Content */}
      <main className="flex-1 max-w-[1640px] w-full mx-auto px-4 lg:px-6 py-5 space-y-5">
        {/* Executive KPI Summary Strip */}
        <section className="grid grid-cols-2 md:grid-cols-3 xl:grid-cols-5 gap-3">
          <KpiTile
            icon={Camera}
            label="Active Cameras"
            value={`${onlineCams}/${cameras.length}`}
            sublabel={onlineCams === cameras.length && cameras.length > 0 ? 'All online' : 'Monitoring'}
            accent="emerald"
          />
          <KpiTile
            icon={Radar}
            label="Tracked Entities"
            value={telemetry.total_active_tracks || 0}
            sublabel="Live Re-ID"
            accent="cyan"
          />
          <KpiTile
            icon={ShieldAlert}
            label="High-Risk Incidents"
            value={highCount}
            sublabel={highCount > 0 ? 'Action needed' : 'Clear'}
            accent={highCount > 0 ? 'red' : 'slate'}
          />
          <KpiTile
            icon={AlertTriangle}
            label="Medium Watch"
            value={medCount}
            sublabel="Review queue"
            accent={medCount > 0 ? 'amber' : 'slate'}
          />
          <KpiTile
            icon={Lock}
            label="Evidence Blocks"
            value={blockCount}
            sublabel="SHA-256 sealed"
            accent="emerald"
          />
        </section>

        {activeTab === 'live' && (
          <div className="grid grid-cols-1 2xl:grid-cols-12 gap-5 items-start">
            <div className="2xl:col-span-8">
              <CameraGrid
                cameras={cameras}
                telemetry={telemetry}
                onCameraChanged={fetchAll}
                onOpenReport={(camCode) => {
                  setReportCamera(camCode);
                  setActiveTab('reports');
                }}
                onToast={showToast}
              />
            </div>
            <div className="2xl:col-span-4 2xl:sticky 2xl:top-[136px]">
              <AlertsPanel alerts={alerts} onAcknowledge={fetchAll} onToast={showToast} />
            </div>
          </div>
        )}

        {activeTab === 'reports' && (
          <CameraReportsPanel
            cameras={cameras}
            telemetry={telemetry}
            selectedCamera={reportCamera}
            onSelectCamera={setReportCamera}
            onToast={showToast}
          />
        )}

        {activeTab === 'tracking' && <CrossCameraTracker telemetry={telemetry} />}

        {activeTab === 'search' && (
          <SearchAndTracePanel
            cameras={cameras}
            onSelectEvidence={(evId) => {
              setHighlightedEvidence(evId);
              setActiveTab('blockchain');
            }}
            onToast={showToast}
          />
        )}

        {activeTab === 'incidents' && (
          <IncidentPanel
            incidents={incidents}
            onRefresh={fetchAll}
            onSelectEvidence={(evId) => {
              setHighlightedEvidence(evId);
              setActiveTab('blockchain');
            }}
            onToast={showToast}
          />
        )}

        {activeTab === 'blockchain' && (
          <BlockchainVault
            evidenceList={evidenceList}
            highlightedId={highlightedEvidence}
            onRefresh={fetchAll}
            onToast={showToast}
          />
        )}

        {activeTab === 'storage' && (
          <StorageAndOpsPanel cameras={cameras} onToast={showToast} />
        )}
      </main>

      {toast && (
        <div
          className={`animate-toast fixed bottom-5 right-5 z-50 flex items-center gap-2.5 rounded-xl border px-4 py-3 text-xs font-semibold shadow-2xl max-w-md ${
            toast.isError
              ? 'border-red-500/60 bg-red-950/95 text-red-100'
              : 'border-emerald-500/50 bg-slate-900/95 text-emerald-200'
          }`}
        >
          <Bell className="w-4 h-4 shrink-0" />
          <span className="leading-snug">{toast.message}</span>
        </div>
      )}
    </div>
  );
}
