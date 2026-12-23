import React, { useCallback, useEffect, useState } from 'react';
import {
  Activity,
  BrainCircuit,
  Clock,
  Download,
  FileText,
  Printer,
  RefreshCw,
} from 'lucide-react';
import { apiGet, apiPost } from '../api';

export default function CameraReportsPanel({ cameras, telemetry, selectedCamera, onSelectCamera, onToast }) {
  const [minutes, setMinutes] = useState(30);
  const [reportData, setReportData] = useState(null);
  const [aiScene, setAiScene] = useState(null);
  const [loading, setLoading] = useState(false);
  const [generating, setGenerating] = useState(false);

  const activeCam = selectedCamera || cameras[0]?.camera_code || '';
  const liveSummaryNow = telemetry?.cameras?.[activeCam]?.live_summary;

  const loadReport = useCallback(async () => {
    if (!activeCam) return;
    setLoading(true);
    try {
      const data = await apiGet(`/api/reports/camera/${activeCam}?minutes=${minutes}`);
      setReportData(data);
    } catch {
      setReportData(null);
    } finally {
      setLoading(false);
    }
  }, [activeCam, minutes]);

  useEffect(() => {
    loadReport();
    setAiScene(null);
  }, [loadReport]);

  const handleExplainNow = async () => {
    if (!activeCam) return;
    setGenerating(true);
    try {
      const res = await apiPost(`/api/reports/camera/${activeCam}/generate?minutes=${minutes}`, {});
      setAiScene({ model: res.ai_model_used, text: res.ai_scene_summary });
      setReportData(res);
      onToast(`Live scene explained by ${res.ai_model_used}`);
    } catch (err) {
      onToast(`AI summary error: ${err.message}`, true);
    } finally {
      setGenerating(false);
    }
  };

  const handleDownload = () => {
    if (!reportData) return;
    const timelineLines = (reportData.timeline || [])
      .map((t) => `- ${new Date(t.time).toLocaleTimeString()} — ${t.sentence}`)
      .join('\n');
    const md =
      `# AEGIS Camera Live Summary & Activity Report\n` +
      `- **Camera:** ${reportData.camera_code} (${reportData.camera_name})\n` +
      `- **Window:** Last ${reportData.window_minutes} minutes\n\n` +
      `## What Is Happening\n${aiScene?.text || liveSummaryNow || reportData.plain_summary}\n\n` +
      `## Activity Timeline\n${timelineLines || '- No activity recorded'}\n`;
    const blob = new Blob([md], { type: 'text/markdown;charset=utf-8' });
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = `AEGIS_${reportData.camera_code}_Summary.md`;
    a.click();
    URL.revokeObjectURL(url);
  };

  const behEntries = Object.entries(reportData?.behavior_breakdown || {});
  const totalObs = Math.max(1, reportData?.total_observations || 0);

  return (
    <div className="space-y-5 max-w-6xl mx-auto">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h2 className="text-sm font-bold uppercase tracking-wider text-emerald-300 flex items-center gap-2">
            <FileText className="w-4 h-4 text-cyan-400" />
            Live Camera Summary &amp; Behavior Intelligence
          </h2>
          <p className="text-xs text-slate-400">
            Plain-English explanation of who is on camera, what they are doing, and how they are moving.
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <select
            value={activeCam}
            onChange={(e) => onSelectCamera(e.target.value)}
            className="rounded-xl border border-slate-700 bg-slate-900 px-3 py-2 text-xs font-mono text-white"
          >
            {cameras.map((c) => (
              <option key={c.camera_code} value={c.camera_code}>
                {c.camera_code} — {c.name}
              </option>
            ))}
          </select>

          <select
            value={minutes}
            onChange={(e) => setMinutes(Number(e.target.value))}
            className="rounded-xl border border-slate-700 bg-slate-900 px-3 py-2 text-xs font-mono text-white"
          >
            <option value={15}>Last 15 min</option>
            <option value={30}>Last 30 min</option>
            <option value={120}>Last 2 hours</option>
          </select>

          <button
            onClick={loadReport}
            className="inline-flex items-center gap-1 rounded-xl border border-slate-700 bg-slate-900 px-3 py-2 text-xs text-slate-200 hover:bg-slate-800"
          >
            <RefreshCw className={`w-3.5 h-3.5 ${loading ? 'animate-spin' : ''}`} /> Refresh
          </button>

          {reportData && (
            <>
              <button
                onClick={handleDownload}
                className="inline-flex items-center gap-1 rounded-xl border border-emerald-500/40 bg-emerald-500/15 px-3 py-2 text-xs font-semibold text-emerald-200 hover:bg-emerald-500/25"
              >
                <Download className="w-3.5 h-3.5" /> Save .MD
              </button>
              <button
                onClick={() => window.print()}
                className="inline-flex items-center gap-1 rounded-xl border border-slate-700 bg-slate-900 px-3 py-2 text-xs text-slate-200 hover:bg-slate-800"
              >
                <Printer className="w-3.5 h-3.5" /> Print
              </button>
            </>
          )}
        </div>
      </div>

      {!activeCam ? (
        <div className="tactical-panel rounded-2xl p-8 text-center text-xs text-slate-400">
          Connect a camera first to see its live summary and activity report.
        </div>
      ) : (
        <div className="space-y-4">
          <div className="tactical-panel rounded-2xl p-5 space-y-4">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="text-xs font-bold uppercase tracking-wider text-emerald-300">
                What Is Happening Right Now ({activeCam})
              </div>
              <button
                disabled={generating}
                onClick={handleExplainNow}
                className="inline-flex items-center gap-1.5 rounded-xl bg-gradient-to-r from-cyan-600 to-emerald-600 px-4 py-2 text-xs font-semibold text-white hover:brightness-110 disabled:opacity-50"
              >
                <BrainCircuit className={`w-4 h-4 ${generating ? 'animate-pulse' : ''}`} />
                {generating ? 'Ollama Vision Reading Frame...' : 'Explain Scene with Ollama Vision'}
              </button>
            </div>

            <p className="text-sm text-white leading-relaxed">
              {liveSummaryNow || reportData?.plain_summary || 'Monitoring camera...'}
            </p>

            {aiScene && (
              <div className="rounded-xl border border-cyan-500/35 bg-cyan-950/25 p-4 text-xs text-cyan-50 leading-relaxed space-y-1">
                <div className="font-semibold text-cyan-300">
                  Ollama Vision Assessment ({aiScene.model}):
                </div>
                <div>{aiScene.text}</div>
              </div>
            )}

            {reportData && (
              <div className="grid grid-cols-2 sm:grid-cols-4 gap-3 pt-1">
                <div className="rounded-xl border border-slate-800 bg-slate-950/70 p-3">
                  <div className="text-[11px] text-slate-400">Persons Observed</div>
                  <div className="text-lg font-mono font-bold text-emerald-300">{reportData.unique_entities_observed}</div>
                </div>
                <div className="rounded-xl border border-slate-800 bg-slate-950/70 p-3">
                  <div className="text-[11px] text-slate-400">Longest Stay</div>
                  <div className="text-lg font-mono font-bold text-amber-300">{reportData.suspicious_indicators.max_dwell_seconds}s</div>
                </div>
                <div className="rounded-xl border border-slate-800 bg-slate-950/70 p-3">
                  <div className="text-[11px] text-slate-400">Phone Detected</div>
                  <div className="text-lg font-mono font-bold text-cyan-300">
                    {reportData.suspicious_indicators.phone_sightings > 0 ? 'YES' : 'NO'}
                  </div>
                </div>
                <div className="rounded-xl border border-slate-800 bg-slate-950/70 p-3">
                  <div className="text-[11px] text-slate-400">Alerts Triggered</div>
                  <div className="text-lg font-mono font-bold text-red-300">{reportData.incident_summary.total}</div>
                </div>
              </div>
            )}
          </div>

          <div className="grid grid-cols-1 lg:grid-cols-12 gap-4">
            <div className="lg:col-span-5 tactical-panel rounded-2xl p-5 space-y-3">
              <h3 className="text-xs font-bold uppercase tracking-wider text-cyan-300 flex items-center gap-2">
                <Activity className="w-4 h-4" /> Behavior Breakdown
              </h3>
              {behEntries.length === 0 ? (
                <div className="py-6 text-center text-xs text-slate-500">
                  No behavior samples recorded yet.
                </div>
              ) : (
                <div className="space-y-2.5">
                  {behEntries.map(([label, count]) => {
                    const pct = Math.round((count / totalObs) * 100);
                    return (
                      <div key={label} className="space-y-1">
                        <div className="flex justify-between text-xs font-mono">
                          <span className="text-slate-200">{label}</span>
                          <span className="text-emerald-300">{pct}%</span>
                        </div>
                        <div className="h-2 rounded-full bg-slate-800 overflow-hidden">
                          <div
                            className="h-full bg-gradient-to-r from-emerald-500 to-cyan-400"
                            style={{ width: `${pct}%` }}
                          />
                        </div>
                      </div>
                    );
                  })}
                </div>
              )}
            </div>

            <div className="lg:col-span-7 tactical-panel rounded-2xl p-5 space-y-3">
              <h3 className="text-xs font-bold uppercase tracking-wider text-slate-200 flex items-center gap-2">
                <Clock className="w-4 h-4 text-emerald-400" />
                Recent Movement &amp; Action Timeline
              </h3>
              {!reportData?.timeline?.length ? (
                <div className="py-6 text-center text-xs text-slate-500">
                  Step in front of {activeCam} — actions will appear here in plain English.
                </div>
              ) : (
                <ul className="space-y-2 max-h-[340px] overflow-y-auto">
                  {reportData.timeline.map((item, idx) => (
                    <li
                      key={idx}
                      className="flex items-start gap-3 rounded-xl border border-slate-800/80 bg-slate-950/60 px-3.5 py-2.5 text-xs"
                    >
                      <span className="font-mono text-slate-400 shrink-0">
                        {new Date(item.time).toLocaleTimeString()}
                      </span>
                      <span className="text-slate-100">{item.sentence}</span>
                    </li>
                  ))}
                </ul>
              )}
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
