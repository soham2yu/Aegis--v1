import React, { useCallback, useEffect, useState } from 'react';
import {
  Activity,
  Bell,
  Camera,
  Cpu,
  Database,
  FileBarChart2,
  FileWarning,
  Lock,
  Radar,
  Shield,
  Zap,
} from 'lucide-react';
import { apiGet, createLiveSocket } from './api';
import AlertsPanel from './components/AlertsPanel';
import BlockchainVault from './components/BlockchainVault';
import CameraGrid from './components/CameraGrid';
import CameraReportsPanel from './components/CameraReportsPanel';
import CrossCameraTracker from './components/CrossCameraTracker';
import IncidentPanel from './components/IncidentPanel';

const TABS = [
  { id: 'live', label: 'Command Live Feeds', icon: Camera },
  { id: 'reports', label: 'Live Summaries & Reports', icon: FileBarChart2 },
  { id: 'tracking', label: 'Multi-Camera Re-ID', icon: Radar },
  { id: 'incidents', label: 'Incidents & Forensics', icon: FileWarning },
  { id: 'blockchain', label: 'Blockchain Vault', icon: Lock },
];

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
        }
      }
    });
    return () => {
      clearInterval(poll);
      ws.close();
    };
  }, [fetchAll, showToast]);

  return (
    <div className="min-h-screen text-slate-100 flex flex-col">
      {/* Top Tactical Command Header */}
      <header className="border-b border-slate-800/90 bg-slate-950/90 backdrop-blur-xl sticky top-0 z-30">
        <div className="max-w-[1640px] mx-auto px-4 py-3 flex flex-wrap items-center justify-between gap-4">
          <div className="flex items-center gap-3">
            <div className="w-11 h-11 rounded-2xl bg-gradient-to-br from-emerald-500/25 to-cyan-500/15 border border-emerald-500/40 flex items-center justify-center shadow-lg shadow-emerald-950/50">
              <Shield className="w-6 h-6 text-emerald-400" />
            </div>
            <div>
              <div className="flex items-center gap-2.5">
                <h1 className="text-base font-extrabold tracking-widest text-white">AEGIS C2</h1>
                <span className="rounded-md bg-emerald-500/15 border border-emerald-500/40 px-2 py-0.5 text-[10px] font-mono font-bold text-emerald-300">
                  INDIAN ARMY AI SURVEILLANCE v3
                </span>
              </div>
              <p className="text-[11px] text-slate-400">
                YOLO11m + YOLO11s-Pose Kinematics • DeepSORT Re-ID • Ollama Vision • Hyperledger Fabric
              </p>
            </div>
          </div>

          <div className="flex flex-wrap items-center gap-2 text-[11px] font-mono">
            <span className="inline-flex items-center gap-1.5 rounded-xl border border-emerald-500/30 bg-emerald-950/25 px-3 py-1.5 text-emerald-200">
              <Zap className="w-3.5 h-3.5 text-emerald-400" />
              {health?.ai_accelerator || 'Initializing...'}
            </span>
            <span className="inline-flex items-center gap-1.5 rounded-xl border border-slate-800 bg-slate-900/90 px-3 py-1.5 text-slate-300">
              <Cpu className="w-3.5 h-3.5 text-cyan-400" />
              {health?.yolo_model || 'yolo11m'} + Pose
            </span>
            <span className="inline-flex items-center gap-1.5 rounded-xl border border-slate-800 bg-slate-900/90 px-3 py-1.5 text-slate-300">
              <Activity className="w-3.5 h-3.5 text-cyan-400" />
              Ollama:{' '}
              {health?.ollama?.online
                ? [health.ollama.text_model, health.ollama.vision_model].filter(Boolean).join(' + ') || 'ONLINE'
                : 'Standby'}
            </span>
            <span className="inline-flex items-center gap-1.5 rounded-xl border border-slate-800 bg-slate-900/90 px-3 py-1.5 text-slate-300">
              <Database className="w-3.5 h-3.5 text-amber-400" />
              {health?.database_engine || 'connecting'}
            </span>
          </div>
        </div>

        {/* Navigation Tabs + KPI Strip */}
        <div className="max-w-[1640px] mx-auto px-4 pb-3 flex flex-wrap items-center justify-between gap-3">
          <div className="flex flex-wrap gap-1.5">
            {TABS.map((t) => {
              const Icon = t.icon;
              const active = activeTab === t.id;
              return (
                <button
                  key={t.id}
                  onClick={() => setActiveTab(t.id)}
                  className={`inline-flex items-center gap-2 rounded-xl px-3.5 py-2 text-xs font-semibold transition border ${
                    active
                      ? 'border-emerald-500/60 bg-emerald-500/15 text-emerald-200 shadow-inner'
                      : 'border-slate-800/80 bg-slate-900/60 text-slate-400 hover:text-white hover:border-slate-700'
                  }`}
                >
                  <Icon className="w-3.5 h-3.5" />
                  {t.label}
                  {t.id === 'live' && (stats?.unacknowledged_alerts || 0) > 0 && (
                    <span className="rounded-full bg-red-500 px-1.5 py-0.2 text-[10px] text-white">
                      {stats.unacknowledged_alerts}
                    </span>
                  )}
                </button>
              );
            })}
          </div>

          <div className="flex flex-wrap items-center gap-2 text-[11px] font-mono">
            <span className="rounded-lg bg-slate-900/90 border border-slate-800 px-2.5 py-1 text-slate-300">
              CAMERAS <strong className="text-emerald-300 ml-1">{cameras.length}</strong>
            </span>
            <span className="rounded-lg bg-slate-900/90 border border-slate-800 px-2.5 py-1 text-slate-300">
              TRACKS <strong className="text-cyan-300 ml-1">{telemetry.total_active_tracks}</strong>
            </span>
            <span className="rounded-lg bg-slate-900/90 border border-slate-800 px-2.5 py-1 text-red-300">
              HIGH <strong className="ml-1">{stats?.risk_breakdown?.HIGH || 0}</strong>
            </span>
            <span className="rounded-lg bg-slate-900/90 border border-slate-800 px-2.5 py-1 text-amber-300">
              MED <strong className="ml-1">{stats?.risk_breakdown?.MEDIUM || 0}</strong>
            </span>
            <span className="rounded-lg bg-slate-900/90 border border-slate-800 px-2.5 py-1 text-emerald-300">
              BLOCKS <strong className="ml-1">{stats?.blockchain_blocks || 0}</strong>
            </span>
          </div>
        </div>
      </header>

      <main className="flex-1 max-w-[1640px] w-full mx-auto px-4 py-5">
        {activeTab === 'live' && (
          <div className="grid grid-cols-1 2xl:grid-cols-12 gap-5">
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
            <div className="2xl:col-span-4">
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
      </main>

      {toast && (
        <div
          className={`fixed bottom-5 right-5 z-50 flex items-center gap-2 rounded-xl border px-4 py-3 text-xs font-semibold shadow-2xl ${
            toast.isError
              ? 'border-red-500/60 bg-red-950/95 text-red-100'
              : 'border-emerald-500/50 bg-slate-900/95 text-emerald-200'
          }`}
        >
          <Bell className="w-4 h-4 shrink-0" />
          <span>{toast.message}</span>
        </div>
      )}
    </div>
  );
}
