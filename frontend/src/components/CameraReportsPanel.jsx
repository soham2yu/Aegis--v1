import React, { useCallback, useEffect, useState } from 'react';
import {
  Activity,
  BrainCircuit,
  Clock,
  Download,
  FileText,
  MessageSquare,
  Printer,
  RefreshCw,
  Send,
} from 'lucide-react';
import { apiGet, apiPost } from '../api';
import { BEHAVIOR_LABELS, formatLocalTime } from '../humanize';
import IntelligenceDossierCard from './IntelligenceDossierCard';

export default function CameraReportsPanel({ cameras, telemetry, selectedCamera, onSelectCamera, onToast }) {
  const [minutes, setMinutes] = useState(30);
  const [reportData, setReportData] = useState(null);
  const [aiDossier, setAiDossier] = useState(null);
  const [aiModel, setAiModel] = useState(null);
  const [loading, setLoading] = useState(false);
  const [generating, setGenerating] = useState(false);

  const [question, setQuestion] = useState('');
  const [asking, setAsking] = useState(false);
  const [aiMode, setAiMode] = useState('fast');
  const [qaHistory, setQaHistory] = useState([]);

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
    setAiDossier(null);
    setAiModel(null);
    setQaHistory([]);
  }, [loadReport]);

  const handleExplainNow = async (modeOverride = aiMode) => {
    if (!activeCam) return;
    setGenerating(true);
    try {
      const res = await apiPost(`/api/reports/camera/${activeCam}/generate?minutes=${minutes}&mode=${modeOverride}`, {});
      setAiDossier(res.intelligence);
      setAiModel(res.ai_model_used);
      setReportData(res);
      onToast(`Deep Intelligence Dossier ready (${res.ai_model_used})`);
    } catch (err) {
      onToast(`AI analysis error: ${err.message}`, true);
    } finally {
      setGenerating(false);
    }
  };

  const handleAskQuestion = async (e) => {
    e.preventDefault();
    if (!activeCam || !question.trim()) return;
    setAsking(true);
    const qText = question.trim();
    try {
      const res = await apiPost(`/api/reports/camera/${activeCam}/ask`, { question: qText, mode: aiMode });
      setQaHistory((prev) => [res, ...prev]);
      setQuestion('');
    } catch (err) {
      onToast(`AI Q&A error: ${err.message}`, true);
    } finally {
      setAsking(false);
    }
  };

  const handleDownload = () => {
    if (!reportData) return;
    const timelineLines = (reportData.timeline || [])
      .map((t) => `- ${new Date(t.time).toLocaleTimeString()} — ${t.sentence}`)
      .join('\n');
    const intelBlock = aiDossier
      ? `## Deep AI Intelligence Assessment (${aiModel})\n` +
        `- **Verdict:** ${aiDossier.verdict} (Real Risk: ${aiDossier.real_risk_score}/100 | False Alarm: ${aiDossier.false_alarm_pct}% | Distraction: ${aiDossier.distraction_pct}%)\n` +
        `- **Headline:** ${aiDossier.headline}\n` +
        `- **Scene & Environment:** ${aiDossier.scene_environment}\n` +
        `- **Person Details:** ${aiDossier.person_details}\n` +
        `- **Objects Seen:** ${aiDossier.objects_inventory}\n` +
        `- **Behavior & Intent:** ${aiDossier.behavior_and_intent}\n` +
        `- **Real vs Fake Reasoning:** ${aiDossier.real_vs_fake_reasoning}\n` +
        `- **Distraction Assessment:** ${aiDossier.distraction_assessment}\n` +
        `- **Recommended Actions:**\n${(aiDossier.recommended_actions || []).map((a, i) => `  ${i + 1}. ${a}`).join('\n')}\n\n`
      : '';
    const md =
      `# AEGIS Deep Camera Intelligence Report\n` +
      `- **Camera:** ${reportData.camera_code} (${reportData.camera_name})\n` +
      `- **Window:** Last ${reportData.window_minutes} minutes\n\n` +
      `## Live Summary\n${liveSummaryNow || reportData.plain_summary}\n\n` +
      intelBlock +
      `## Activity Timeline\n${timelineLines || '- No activity recorded'}\n`;
    const blob = new Blob([md], { type: 'text/markdown;charset=utf-8' });
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = `AEGIS_${reportData.camera_code}_Intelligence_Report.md`;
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
            Deep Camera Intelligence &amp; Real vs Fake Risk Analysis
          </h2>
          <p className="text-xs text-slate-400">
            Detailed scene analysis, clothing &amp; object inventory, distraction detection, and interactive AI questioning.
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
          Connect a camera first to run deep AI scene and risk analysis.
        </div>
      ) : (
        <div className="space-y-4">
          <div className="tactical-panel rounded-2xl p-5 space-y-4">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="text-xs font-bold uppercase tracking-wider text-emerald-300">
                What Is Happening Right Now ({activeCam})
              </div>
              <div className="flex flex-wrap items-center gap-2">
                <select
                  value={aiMode}
                  onChange={(e) => setAiMode(e.target.value)}
                  className="rounded-xl border border-slate-700 bg-slate-900 px-2.5 py-2 text-[11px] font-mono text-slate-200"
                  title="Choose Fast GPU Telemetry AI or Deep Vision Pixel Scan"
                >
                  <option value="fast">Fast Intel (qwen2.5:1.5b • GPU)</option>
                  <option value="vision">Vision Pixel Scan (qwen2.5vl:3b • Deep)</option>
                </select>
                <button
                  disabled={generating}
                  onClick={() => handleExplainNow(aiMode)}
                  className="inline-flex items-center gap-1.5 rounded-xl bg-gradient-to-r from-cyan-600 to-emerald-600 px-4 py-2 text-xs font-semibold text-white hover:brightness-110 disabled:opacity-50"
                >
                  <BrainCircuit className={`w-4 h-4 ${generating ? 'animate-pulse' : ''}`} />
                  {generating
                    ? aiMode === 'vision'
                      ? 'Scanning Pixels…'
                      : 'Analyzing Feed…'
                    : 'Run Deep Intelligence Analysis'}
                </button>
              </div>
            </div>

            <p className="text-sm text-white leading-relaxed">
              {liveSummaryNow || reportData?.plain_summary || 'Monitoring camera...'}
            </p>

            {aiDossier && <IntelligenceDossierCard dossier={aiDossier} modelUsed={aiModel} />}

            {reportData && (
              <div className="grid grid-cols-2 sm:grid-cols-4 gap-3 pt-1">
                <div className="rounded-xl border border-slate-800 bg-slate-950/70 p-3">
                  <div className="text-[11px] text-slate-400">Persons Observed</div>
                  <div className="text-lg font-mono font-bold text-emerald-300">{reportData.unique_entities_observed}</div>
                </div>
                <div className="rounded-xl border border-slate-800 bg-slate-950/70 p-3">
                  <div className="text-[11px] text-slate-400">Pre-Screen Verdict</div>
                  <div className="text-xs font-mono font-bold text-cyan-300 mt-1">
                    {(reportData.pre_assessment?.verdict || 'CLEAR').replace(/_/g, ' ')}
                  </div>
                </div>
                <div className="rounded-xl border border-slate-800 bg-slate-950/70 p-3">
                  <div className="text-[11px] text-slate-400">Camera Integrity</div>
                  <div className="text-xs font-mono font-bold text-emerald-300 mt-1">
                    {reportData.pre_assessment?.camera_integrity?.status || 'UNKNOWN'}
                  </div>
                </div>
                <div className="rounded-xl border border-slate-800 bg-slate-950/70 p-3">
                  <div className="text-[11px] text-slate-400">Alerts Triggered</div>
                  <div className="text-lg font-mono font-bold text-red-300">{reportData.incident_summary.total}</div>
                </div>
              </div>
            )}
          </div>

          {/* Interactive Live AI Question Box */}
          <div className="tactical-panel rounded-2xl p-5 space-y-3">
            <div className="text-xs font-bold uppercase tracking-wider text-cyan-300 flex items-center gap-2">
              <MessageSquare className="w-4 h-4" /> Ask AEGIS Intelligence AI About Live Feed ({activeCam})
              <span className="ml-auto font-mono text-[10px] text-slate-400 font-normal normal-case">
                Mode: {aiMode === 'vision' ? 'Vision Pixel Scan (~95s)' : 'Fast Telemetry AI (~20s)'}
              </span>
            </div>
            <form onSubmit={handleAskQuestion} className="flex flex-wrap gap-2">
              <input
                value={question}
                onChange={(e) => setQuestion(e.target.value)}
                placeholder='e.g. "Is this a real risk or harmless? Describe what the person is holding and wearing."'
                className="flex-1 min-w-[240px] rounded-xl border border-slate-700 bg-slate-950 px-3.5 py-2 text-xs text-white"
              />
              <button
                disabled={asking || !question.trim()}
                type="submit"
                className="inline-flex items-center gap-1.5 rounded-xl bg-cyan-600 px-4 py-2 text-xs font-semibold text-white hover:bg-cyan-500 disabled:opacity-50"
              >
                <Send className="w-3.5 h-3.5" /> {asking ? 'Analyzing...' : 'Ask AI'}
              </button>
            </form>
            <div className="flex flex-wrap gap-1.5">
              {[
                'Is this a real risk, a fake alarm, or a distraction?',
                'Describe the person, clothing, hands, and all visible objects in detail.',
                'Could anything in this room be hidden or suspicious?',
              ].map((q) => (
                <button
                  key={q}
                  type="button"
                  onClick={() => setQuestion(q)}
                  className="rounded-lg border border-slate-700/80 bg-slate-900 px-2.5 py-1 text-[11px] text-slate-300 hover:border-cyan-500/50 hover:text-cyan-200"
                >
                  {q}
                </button>
              ))}
            </div>
            {qaHistory.length > 0 && (
              <div className="space-y-2.5 pt-2">
                {qaHistory.map((item, idx) => (
                  <div key={idx} className="rounded-xl border border-cyan-500/25 bg-cyan-950/20 p-3.5 space-y-1.5 text-xs">
                    <div className="font-semibold text-cyan-200 flex items-center justify-between gap-2">
                      <span>Q: {item.question}</span>
                      <span className="font-mono text-[10px] text-slate-400">{item.model_used}</span>
                    </div>
                    <p className="text-slate-100 whitespace-pre-line leading-relaxed">{item.answer}</p>
                  </div>
                ))}
              </div>
            )}
          </div>

          <div className="grid grid-cols-1 lg:grid-cols-12 gap-4">
            <div className="lg:col-span-5 tactical-panel rounded-2xl p-5 space-y-3">
              <h3 className="text-xs font-bold uppercase tracking-wider text-cyan-300 flex items-center gap-2">
                <Activity className="w-4 h-4" /> Behavior Breakdown
              </h3>
              {behEntries.length === 0 ? (
                <div className="py-6 text-center text-xs text-slate-500">No behavior samples recorded yet.</div>
              ) : (
                <div className="space-y-2.5">
                  {behEntries.map(([label, count]) => {
                    const pct = Math.round((count / totalObs) * 100);
                    return (
                      <div key={label} className="space-y-1">
                        <div className="flex justify-between text-xs">
                          <span className="text-slate-200 font-medium">{BEHAVIOR_LABELS[label] || label}</span>
                          <span className="font-mono text-emerald-300 tabular-nums">{pct}%</span>
                        </div>
                        <div className="h-2 rounded-full bg-slate-800 overflow-hidden">
                          <div className="h-full bg-gradient-to-r from-emerald-500 to-cyan-400" style={{ width: `${pct}%` }} />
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
                      <span className="font-mono text-slate-400 shrink-0 tabular-nums">
                        {formatLocalTime(item.time)}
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
