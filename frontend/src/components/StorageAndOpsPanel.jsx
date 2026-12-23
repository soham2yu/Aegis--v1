import React, { useCallback, useEffect, useState } from 'react';
import {
  Archive,
  ClipboardCheck,
  Database,
  Download,
  Flame,
  HardDrive,
  Printer,
  RefreshCw,
  RotateCcw,
  Save,
  ShieldCheck,
  Trash2,
} from 'lucide-react';
import { apiGet, apiPost, apiPut } from '../api';
import { ACTIVITY_INFO } from '../humanize';

const STORAGE_MODES = [
  {
    id: 'LOCAL_VAULT',
    title: 'Local Vault (Default)',
    desc: 'Stores photos, clips, and database on this laptop SSD.',
  },
  {
    id: 'CUSTOM_PATH',
    title: 'Mirror to External Drive / Folder',
    desc: 'Saves local vault plus copies exported bundles to your chosen folder or USB drive.',
  },
  {
    id: 'ARCHIVE_ZIP',
    title: 'Forensic Archive Mode',
    desc: 'Packages sealed evidence with SHA256 checksums for offline court/handover storage.',
  },
];

function UsageBar({ label, mb, totalMb, colorClass }) {
  const pct = Math.max(mb > 0 ? 2 : 0, Math.min(100, (mb / Math.max(1, totalMb)) * 100));
  return (
    <div className="space-y-1">
      <div className="flex justify-between text-xs">
        <span className="text-slate-300">{label}</span>
        <span className="font-mono text-slate-200 tabular-nums">{mb.toFixed(1)} MB</span>
      </div>
      <div className="h-2 rounded-full bg-slate-800/90 overflow-hidden">
        <div className={`h-full rounded-full ${colorClass}`} style={{ width: `${pct}%` }} />
      </div>
    </div>
  );
}

export default function StorageAndOpsPanel({ cameras, onToast }) {
  const [status, setStatus] = useState(null);
  const [policy, setPolicy] = useState(null);
  const [saving, setSaving] = useState(false);
  const [cleaning, setCleaning] = useState(false);

  const [sitrepHours, setSitrepHours] = useState(8);
  const [sitrep, setSitrep] = useState(null);
  const [loadingSitrep, setLoadingSitrep] = useState(false);

  const [heatmapStamp, setHeatmapStamp] = useState(Date.now());
  const [heatmapCam, setHeatmapCam] = useState(cameras[0]?.camera_code || '');

  const loadStorage = useCallback(async () => {
    try {
      const data = await apiGet('/api/storage/status');
      setStatus(data);
      setPolicy(data.policy);
    } catch {
      // ignore transient error
    }
  }, []);

  const loadSitrep = useCallback(async (hrs = sitrepHours) => {
    setLoadingSitrep(true);
    try {
      const data = await apiGet(`/api/reports/sitrep?hours=${hrs}`);
      setSitrep(data);
    } catch (err) {
      onToast(`Could not load shift summary: ${err.message}`, true);
    } finally {
      setLoadingSitrep(false);
    }
  }, [sitrepHours, onToast]);

  useEffect(() => {
    loadStorage();
    loadSitrep(sitrepHours);
  }, [loadStorage, loadSitrep, sitrepHours]);

  useEffect(() => {
    if (!heatmapCam && cameras[0]?.camera_code) {
      setHeatmapCam(cameras[0].camera_code);
    }
  }, [cameras, heatmapCam]);

  const handleSavePolicy = async () => {
    if (!policy) return;
    setSaving(true);
    try {
      const updated = await apiPut('/api/storage/policy', policy);
      setPolicy(updated);
      await loadStorage();
      onToast('Storage settings saved.');
    } catch (err) {
      onToast(`Could not save settings: ${err.message}`, true);
    } finally {
      setSaving(false);
    }
  };

  const handleCleanup = async () => {
    setCleaning(true);
    try {
      const res = await apiPost('/api/storage/cleanup', {
        older_than_days: policy?.retention_days ?? 30,
      });
      await loadStorage();
      onToast(
        `Cleaned ${res.deleted_observations} old log(s) and freed ${res.freed_mb} MB. Sealed evidence kept safe.`
      );
    } catch (err) {
      onToast(`Cleanup failed: ${err.message}`, true);
    } finally {
      setCleaning(false);
    }
  };

  const handleDownloadSitrep = () => {
    if (!sitrep?.markdown) return;
    const blob = new Blob([sitrep.markdown], { type: 'text/markdown;charset=utf-8' });
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = `AEGIS_Shift_Briefing_${sitrep.window_hours}h.md`;
    a.click();
    URL.revokeObjectURL(url);
  };

  const handleResetHeatmap = async () => {
    if (!heatmapCam) return;
    try {
      await apiPost(`/api/cameras/${heatmapCam}/heatmap/reset`, {});
      setHeatmapStamp(Date.now());
      onToast(`Reset movement heatmap for ${heatmapCam}.`);
    } catch (err) {
      onToast(`Reset failed: ${err.message}`, true);
    }
  };

  const usage = status?.usage;

  return (
    <div className="space-y-5 max-w-[1400px] mx-auto">
      {/* Row 1: Storage Usage + Backup Actions */}
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-5">
        <div className="lg:col-span-5 tactical-panel rounded-2xl p-5 space-y-4">
          <div className="flex items-center justify-between">
            <div>
              <h2 className="text-sm font-bold text-emerald-300 flex items-center gap-2">
                <HardDrive className="w-4 h-4" /> Storage Overview
              </h2>
              <p className="text-xs text-slate-400 mt-0.5">Live disk usage for videos, snapshots, and logs.</p>
            </div>
            <button
              onClick={loadStorage}
              className="p-2 rounded-lg border border-slate-700 bg-slate-900 hover:bg-slate-800 text-slate-300"
              title="Refresh usage"
            >
              <RefreshCw className="w-3.5 h-3.5" />
            </button>
          </div>

          {usage ? (
            <>
              <div className="rounded-xl border border-slate-800 bg-slate-950/60 p-3.5 space-y-2">
                <div className="flex items-baseline justify-between">
                  <span className="text-xs text-slate-400">AEGIS Used / Quota</span>
                  <span className="font-mono text-sm font-bold text-white tabular-nums">
                    {usage.total_project_mb.toFixed(1)} MB / {usage.quota_gb} GB
                  </span>
                </div>
                <div className="h-2.5 rounded-full bg-slate-800 overflow-hidden">
                  <div
                    className={`h-full rounded-full ${
                      usage.quota_warning
                        ? 'bg-gradient-to-r from-amber-500 to-red-500'
                        : 'bg-gradient-to-r from-emerald-500 to-cyan-400'
                    }`}
                    style={{ width: `${Math.max(2, usage.quota_used_pct)}%` }}
                  />
                </div>
                <div className="flex justify-between text-[11px] text-slate-400 font-mono tabular-nums">
                  <span>{usage.quota_used_pct}% of limit</span>
                  <span>{usage.disk_free_gb} GB free on drive</span>
                </div>
              </div>

              <div className="space-y-2.5">
                <UsageBar label="Video Clips (MP4)" mb={usage.clips_mb} totalMb={usage.total_project_mb} colorClass="bg-cyan-500" />
                <UsageBar label="Annotated Snapshots" mb={usage.keyframes_mb} totalMb={usage.total_project_mb} colorClass="bg-emerald-500" />
                <UsageBar label="Clean AI Frames" mb={usage.clean_frames_mb} totalMb={usage.total_project_mb} colorClass="bg-teal-400" />
                <UsageBar label="Uploaded Videos" mb={usage.uploads_mb} totalMb={usage.total_project_mb} colorClass="bg-amber-400" />
                <UsageBar label="Database & Logs" mb={usage.database_mb} totalMb={usage.total_project_mb} colorClass="bg-purple-400" />
              </div>

              <div className="pt-2 border-t border-slate-800/80 grid grid-cols-1 sm:grid-cols-2 gap-2">
                <a
                  href="/api/storage/export-bundle"
                  className="inline-flex items-center justify-center gap-1.5 rounded-xl bg-emerald-600/20 border border-emerald-500/45 px-3 py-2 text-xs font-semibold text-emerald-200 hover:bg-emerald-600/30 transition"
                >
                  <Archive className="w-3.5 h-3.5" /> Export Vault (.ZIP)
                </a>
                <a
                  href="/api/storage/backup-db"
                  className="inline-flex items-center justify-center gap-1.5 rounded-xl bg-cyan-600/20 border border-cyan-500/45 px-3 py-2 text-xs font-semibold text-cyan-200 hover:bg-cyan-600/30 transition"
                >
                  <Database className="w-3.5 h-3.5" /> Backup Database (.DB)
                </a>
              </div>

              <button
                disabled={cleaning}
                onClick={handleCleanup}
                className="w-full inline-flex items-center justify-center gap-1.5 rounded-xl border border-slate-700 bg-slate-900 hover:border-amber-500/45 hover:text-amber-200 px-3 py-2 text-xs font-semibold text-slate-300 disabled:opacity-50 transition"
              >
                <Trash2 className="w-3.5 h-3.5" />
                {cleaning ? 'Cleaning…' : 'Clean Old Logs Now (Keeps Sealed Evidence Safe)'}
              </button>
            </>
          ) : (
            <div className="text-xs text-slate-500 py-8 text-center">Loading storage stats…</div>
          )}
        </div>

        {/* Storage Options Form */}
        <div className="lg:col-span-7 tactical-panel rounded-2xl p-5 space-y-4">
          <div className="flex items-center justify-between gap-2">
            <div>
              <h2 className="text-sm font-bold text-cyan-300 flex items-center gap-2">
                <ShieldCheck className="w-4 h-4" /> Storage Options &amp; Retention Policy
              </h2>
              <p className="text-xs text-slate-400 mt-0.5">Choose what AEGIS saves, how long to keep it, and where to export backups.</p>
            </div>
            <button
              disabled={saving || !policy}
              onClick={handleSavePolicy}
              className="inline-flex items-center gap-1.5 rounded-xl bg-emerald-600 hover:bg-emerald-500 px-4 py-2 text-xs font-semibold text-white disabled:opacity-50 transition"
            >
              <Save className="w-3.5 h-3.5" /> {saving ? 'Saving…' : 'Save Settings'}
            </button>
          </div>

          {policy && (
            <div className="space-y-4">
              <div className="grid grid-cols-1 md:grid-cols-3 gap-2.5">
                {STORAGE_MODES.map((m) => {
                  const active = policy.storage_mode === m.id;
                  return (
                    <button
                      key={m.id}
                      type="button"
                      onClick={() => setPolicy({ ...policy, storage_mode: m.id })}
                      className={`text-left rounded-xl border p-3 transition ${
                        active
                          ? 'border-emerald-500/60 bg-emerald-950/30 text-white'
                          : 'border-slate-800 bg-slate-950/50 text-slate-300 hover:border-slate-700'
                      }`}
                    >
                      <div className="text-xs font-bold">{m.title}</div>
                      <p className="text-[11px] text-slate-400 mt-1 leading-snug">{m.desc}</p>
                    </button>
                  );
                })}
              </div>

              {policy.storage_mode !== 'LOCAL_VAULT' && (
                <div className="space-y-1">
                  <label className="text-[11px] font-medium text-slate-300">
                    Backup / External Drive Folder Path
                  </label>
                  <input
                    value={policy.custom_export_path || ''}
                    onChange={(e) => setPolicy({ ...policy, custom_export_path: e.target.value })}
                    placeholder="e.g. D:\AEGIS_Evidence_Backup"
                    className="w-full rounded-xl border border-slate-700 bg-slate-950 px-3 py-2 text-xs font-mono text-white"
                  />
                </div>
              )}

              <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                <div className="space-y-1">
                  <label className="text-[11px] font-medium text-slate-300">Keep History For (Days)</label>
                  <select
                    value={policy.retention_days}
                    onChange={(e) => setPolicy({ ...policy, retention_days: Number(e.target.value) })}
                    className="w-full rounded-xl border border-slate-700 bg-slate-950 px-3 py-2 text-xs text-white"
                  >
                    <option value={7}>7 days</option>
                    <option value={14}>14 days</option>
                    <option value={30}>30 days (Recommended)</option>
                    <option value={90}>90 days</option>
                    <option value={365}>1 year</option>
                  </select>
                </div>

                <div className="space-y-1">
                  <label className="text-[11px] font-medium text-slate-300">Storage Limit Warning (GB)</label>
                  <input
                    type="number"
                    min="0.5"
                    step="0.5"
                    value={policy.max_quota_gb}
                    onChange={(e) => setPolicy({ ...policy, max_quota_gb: Number(e.target.value) })}
                    className="w-full rounded-xl border border-slate-700 bg-slate-950 px-3 py-2 text-xs font-mono text-white"
                  />
                </div>
              </div>

              <div className="grid grid-cols-1 sm:grid-cols-2 gap-2.5 pt-1">
                {[
                  { key: 'save_video_clips', label: 'Save Incident Video Clips (MP4)' },
                  { key: 'save_annotated_keyframes', label: 'Save Snapshots with Boxes' },
                  { key: 'save_clean_frames', label: 'Save Clean AI Frames (no boxes)' },
                  { key: 'keep_sealed_evidence', label: 'Protect Sealed Evidence During Cleanup' },
                ].map((opt) => (
                  <label
                    key={opt.key}
                    className="flex items-center gap-2.5 rounded-xl border border-slate-800 bg-slate-950/55 px-3 py-2.5 text-xs text-slate-200 cursor-pointer hover:border-slate-700"
                  >
                    <input
                      type="checkbox"
                      checked={Boolean(policy[opt.key])}
                      onChange={(e) => setPolicy({ ...policy, [opt.key]: e.target.checked })}
                      className="rounded accent-emerald-500"
                    />
                    <span>{opt.label}</span>
                  </label>
                ))}
              </div>
            </div>
          )}
        </div>
      </div>

      {/* Row 2: Unique Features — Live Activity Heatmap + Shift Handover Briefing */}
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-5">
        <div className="lg:col-span-6 tactical-panel rounded-2xl p-5 space-y-3.5">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div>
              <h2 className="text-sm font-bold text-amber-300 flex items-center gap-2">
                <Flame className="w-4 h-4" /> Activity Hotspot Heatmap
              </h2>
              <p className="text-xs text-slate-400 mt-0.5">
                Shows where people spend the most time (red = busiest spots, blue = quiet).
              </p>
            </div>
            <div className="flex items-center gap-1.5">
              <select
                value={heatmapCam}
                onChange={(e) => setHeatmapCam(e.target.value)}
                className="rounded-lg border border-slate-700 bg-slate-900 px-2.5 py-1.5 text-xs font-mono text-white"
              >
                {cameras.map((c) => (
                  <option key={c.camera_code} value={c.camera_code}>
                    {c.camera_code}
                  </option>
                ))}
              </select>
              <button
                onClick={() => setHeatmapStamp(Date.now())}
                className="p-1.5 rounded-lg border border-slate-700 bg-slate-900 hover:bg-slate-800 text-slate-300"
                title="Refresh heatmap"
              >
                <RefreshCw className="w-3.5 h-3.5" />
              </button>
              <button
                onClick={handleResetHeatmap}
                className="p-1.5 rounded-lg border border-slate-700 bg-slate-900 hover:border-red-500/40 hover:text-red-300 text-slate-300"
                title="Reset heatmap"
              >
                <RotateCcw className="w-3.5 h-3.5" />
              </button>
            </div>
          </div>

          <div className="rounded-xl overflow-hidden border border-slate-800 bg-black aspect-video flex items-center justify-center">
            {heatmapCam ? (
              <img
                src={`/api/cameras/${heatmapCam}/heatmap?t=${heatmapStamp}`}
                alt={`Activity heatmap ${heatmapCam}`}
                className="w-full h-full object-contain"
              />
            ) : (
              <span className="text-xs text-slate-500">Connect a camera to build heatmaps.</span>
            )}
          </div>
        </div>

        {/* Shift Handover Briefing (SITREP) */}
        <div className="lg:col-span-6 tactical-panel rounded-2xl p-5 space-y-3.5 flex flex-col">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div>
              <h2 className="text-sm font-bold text-emerald-300 flex items-center gap-2">
                <ClipboardCheck className="w-4 h-4" /> Shift Handover Briefing
              </h2>
              <p className="text-xs text-slate-400 mt-0.5">
                Instant plain-English summary across all cameras for the next officer on duty.
              </p>
            </div>
            <div className="flex items-center gap-1.5">
              <select
                value={sitrepHours}
                onChange={(e) => setSitrepHours(Number(e.target.value))}
                className="rounded-lg border border-slate-700 bg-slate-900 px-2.5 py-1.5 text-xs text-white"
              >
                <option value={8}>Last 8 hours</option>
                <option value={24}>Last 24 hours</option>
                <option value={72}>Last 3 days</option>
              </select>
              <button
                onClick={() => loadSitrep(sitrepHours)}
                className="p-1.5 rounded-lg border border-slate-700 bg-slate-900 hover:bg-slate-800 text-slate-300"
                title="Refresh briefing"
              >
                <RefreshCw className={`w-3.5 h-3.5 ${loadingSitrep ? 'animate-spin' : ''}`} />
              </button>
            </div>
          </div>

          {sitrep ? (
            <div className="flex-1 flex flex-col justify-between gap-3">
              <div className="space-y-3">
                <div className="rounded-xl border border-slate-800 bg-slate-950/65 p-3.5 space-y-1.5">
                  <span
                    className={`inline-block rounded-md border px-2 py-0.5 text-[10px] font-bold ${
                      sitrep.condition === 'HIGH ALERT'
                        ? 'bg-red-500/20 border-red-500/50 text-red-200'
                        : sitrep.condition.includes('WATCH')
                          ? 'bg-amber-500/20 border-amber-500/45 text-amber-200'
                          : 'bg-emerald-500/20 border-emerald-500/45 text-emerald-200'
                    }`}
                  >
                    {sitrep.condition}
                  </span>
                  <p className="text-xs text-slate-100 leading-relaxed">{sitrep.summary}</p>
                </div>

                {sitrep.top_activities?.length > 0 && (
                  <div className="space-y-1.5">
                    <div className="text-[11px] font-semibold text-slate-400">Most Frequent Events</div>
                    <div className="flex flex-wrap gap-1.5">
                      {sitrep.top_activities.map((a) => (
                        <span
                          key={a.activity}
                          className="rounded-lg border border-slate-800 bg-slate-900 px-2.5 py-1 text-[11px] text-slate-200"
                        >
                          {ACTIVITY_INFO[a.activity]?.title || a.activity.replace(/_/g, ' ')}{' '}
                          <strong className="font-mono text-cyan-300 ml-1">×{a.count}</strong>
                        </span>
                      ))}
                    </div>
                  </div>
                )}
              </div>

              <div className="flex flex-wrap gap-2 pt-2 border-t border-slate-800/80">
                <button
                  onClick={handleDownloadSitrep}
                  className="inline-flex items-center gap-1.5 rounded-xl border border-emerald-500/40 bg-emerald-500/15 px-3 py-2 text-xs font-semibold text-emerald-200 hover:bg-emerald-500/25 transition"
                >
                  <Download className="w-3.5 h-3.5" /> Download Briefing (.MD)
                </button>
                <button
                  onClick={() => window.print()}
                  className="inline-flex items-center gap-1.5 rounded-xl border border-slate-700 bg-slate-900 px-3 py-2 text-xs text-slate-200 hover:bg-slate-800 transition"
                >
                  <Printer className="w-3.5 h-3.5" /> Print
                </button>
              </div>
            </div>
          ) : (
            <div className="text-xs text-slate-500 py-8 text-center">Generating shift briefing…</div>
          )}
        </div>
      </div>
    </div>
  );
}
