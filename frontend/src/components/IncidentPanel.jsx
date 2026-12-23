import React, { useState } from 'react';
import {
  BrainCircuit,
  FileWarning,
  Filter,
  RefreshCw,
  Search,
  ShieldCheck,
  Video,
  X,
} from 'lucide-react';
import { apiPatch, apiPost } from '../api';
import { ACTIVITY_INFO, formatLocalDateTime, humanizeZone } from '../humanize';
import IntelligenceDossierCard, { VERDICT_META } from './IntelligenceDossierCard';

const RISK_BADGE = {
  HIGH: 'bg-red-500/20 text-red-300 border-red-500/40',
  MEDIUM: 'bg-amber-500/20 text-amber-300 border-amber-500/40',
  LOW: 'bg-sky-500/20 text-sky-300 border-sky-500/40',
};

const RISK_BAR = {
  HIGH: 'bg-gradient-to-r from-amber-500 to-red-500',
  MEDIUM: 'bg-gradient-to-r from-yellow-400 to-amber-500',
  LOW: 'bg-sky-400',
};

const ROW_ACCENT = {
  HIGH: 'border-l-4 border-l-red-500/80',
  MEDIUM: 'border-l-4 border-l-amber-400/70',
  LOW: 'border-l-4 border-l-sky-400/50',
};

export default function IncidentPanel({ incidents, onRefresh, onSelectEvidence, onToast }) {
  const [riskFilter, setRiskFilter] = useState('ALL');
  const [verdictFilter, setVerdictFilter] = useState('ALL');
  const [searchQuery, setSearchQuery] = useState('');
  const [selected, setSelected] = useState(null);
  const [reanalyzing, setReanalyzing] = useState(false);

  const q = searchQuery.trim().toLowerCase();
  const filtered = incidents.filter((inc) => {
    if (riskFilter !== 'ALL' && inc.risk_level !== riskFilter) return false;
    if (verdictFilter !== 'ALL' && (inc.ai_verdict || 'NEEDS_VERIFICATION') !== verdictFilter) return false;
    if (q) {
      const hay = `${inc.incident_code} ${inc.camera_code} ${inc.zone_name} ${inc.global_track_id} ${inc.activity_type} ${inc.object_class}`.toLowerCase();
      if (!hay.includes(q)) return false;
    }
    return true;
  });

  const handleStatusChange = async (id, status) => {
    try {
      await apiPatch(`/api/incidents/${id}/status`, {
        status,
        acknowledged_by: 'MAJ. V. RATHORE (DUTY OFFICER)',
      });
      onRefresh();
      if (selected && selected.id === id) {
        setSelected({ ...selected, status });
      }
      onToast(`Incident status updated to ${status}`);
    } catch (err) {
      onToast(`Status update failed: ${err.message}`, true);
    }
  };

  const handleReanalyze = async (id, mode = 'fast') => {
    setReanalyzing(true);
    try {
      const res = await apiPost(`/api/incidents/${id}/reanalyze?mode=${mode}`, {});
      onRefresh();
      setSelected((prev) =>
        prev && prev.id === id
          ? {
              ...prev,
              ai_vision_analysis: res.ai_vision_analysis,
              ai_tactical_brief: res.ai_tactical_brief,
              ai_model_used: res.ai_model_used,
              ai_verdict: res.ai_verdict,
              ai_real_risk_score: res.ai_real_risk_score,
              ai_false_alarm_pct: res.ai_false_alarm_pct,
              ai_distraction_pct: res.ai_distraction_pct,
              ai_intelligence: res.ai_intelligence,
            }
          : prev
      );
      onToast(`Ollama AI analysis updated (${res.ai_model_used})`);
    } catch (err) {
      onToast(`Ollama analysis failed: ${err.message}`, true);
    } finally {
      setReanalyzing(false);
    }
  };

  return (
    <div className="space-y-4">
      <div className="tactical-panel rounded-2xl p-4 space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <h2 className="text-sm font-bold uppercase tracking-wider text-emerald-300 flex items-center gap-2">
              <FileWarning className="w-4 h-4 text-amber-400" />
              Incident History &amp; AI Threat Intelligence
            </h2>
            <p className="text-xs text-slate-400 mt-0.5">
              Click any row to inspect the YOLO11m + Pose keyframe, video clip, AI dossier, and operator SOP.
            </p>
          </div>
          <span className="rounded-full bg-slate-900 border border-slate-800 px-3 py-1 font-mono text-[11px] text-slate-300 tabular-nums">
            Showing <strong className="text-white">{filtered.length}</strong> of {incidents.length}
          </span>
        </div>

        {/* Search + Risk + AI Verdict Filters */}
        <div className="flex flex-wrap items-center gap-3 pt-1">
          <div className="relative flex-1 min-w-[200px] max-w-sm">
            <Search className="w-3.5 h-3.5 text-slate-500 absolute left-3 top-1/2 -translate-y-1/2" />
            <input
              value={searchQuery}
              onChange={(e) => setSearchQuery(e.target.value)}
              placeholder="Search camera, activity, track, code…"
              className="w-full rounded-xl border border-slate-800 bg-slate-950/75 pl-8 pr-3 py-1.5 text-xs text-slate-100 placeholder:text-slate-500 focus:outline-none focus:border-emerald-500/50"
            />
          </div>

          <div className="flex flex-wrap items-center gap-1 rounded-xl bg-slate-950/70 border border-slate-800 p-0.5">
            <Filter className="w-3 h-3 text-slate-500 ml-2 mr-0.5" />
            {['ALL', 'HIGH', 'MEDIUM', 'LOW'].map((lvl) => (
              <button
                key={lvl}
                onClick={() => setRiskFilter(lvl)}
                className={`rounded-lg px-2.5 py-1 text-[11px] font-mono font-semibold transition ${
                  riskFilter === lvl
                    ? 'bg-emerald-500/20 text-emerald-200 border border-emerald-500/40'
                    : 'text-slate-400 hover:text-white border border-transparent'
                }`}
              >
                {lvl}
              </button>
            ))}
          </div>

          <div className="flex flex-wrap items-center gap-1 rounded-xl bg-slate-950/70 border border-slate-800 p-0.5">
            {[
              { id: 'ALL', label: 'Any Verdict' },
              { id: 'REAL_RISK', label: 'Real Risk' },
              { id: 'DISTRACTION_SUSPECTED', label: 'Distraction' },
              { id: 'FAKE_OR_BENIGN', label: 'Benign' },
              { id: 'NEEDS_VERIFICATION', label: 'Verify' },
            ].map((vf) => (
              <button
                key={vf.id}
                onClick={() => setVerdictFilter(vf.id)}
                className={`rounded-lg px-2.5 py-1 text-[11px] font-semibold transition ${
                  verdictFilter === vf.id
                    ? 'bg-cyan-500/20 text-cyan-200 border border-cyan-500/40'
                    : 'text-slate-400 hover:text-white border border-transparent'
                }`}
              >
                {vf.label}
              </button>
            ))}
          </div>
        </div>
      </div>

      <div className="tactical-panel rounded-2xl overflow-x-auto">
        <table className="w-full text-left text-xs">
          <thead className="border-b border-slate-800 bg-slate-950/70 text-[10px] font-mono uppercase tracking-wider text-slate-400">
            <tr>
              <th className="px-4 py-3">Incident</th>
              <th className="px-4 py-3">Camera / Zone</th>
              <th className="px-4 py-3">Track / Class</th>
              <th className="px-4 py-3">Activity</th>
              <th className="px-4 py-3">Risk Score</th>
              <th className="px-4 py-3">AI Verdict</th>
              <th className="px-4 py-3">Status</th>
              <th className="px-4 py-3">Evidence</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-slate-800/70">
            {filtered.length === 0 ? (
              <tr>
                <td colSpan={8} className="px-4 py-12 text-center text-slate-500">
                  No incidents matching the active filters.
                </td>
              </tr>
            ) : (
              filtered.map((inc) => (
                <tr
                  key={inc.id}
                  onClick={() => setSelected(inc)}
                  className={`hover:bg-slate-800/45 cursor-pointer transition ${ROW_ACCENT[inc.risk_level] || ''}`}
                >
                  <td className="px-4 py-3 font-mono font-semibold text-slate-200">
                    <div>{inc.incident_code}</div>
                    <div className="text-[10px] text-slate-500 font-normal">
                      {formatLocalDateTime(inc.created_at)}
                    </div>
                  </td>
                  <td className="px-4 py-3">
                    <div className="font-mono font-semibold text-emerald-300">{inc.camera_code}</div>
                    <div className="text-[11px] text-slate-400">{humanizeZone(inc.zone_name)}</div>
                  </td>
                  <td className="px-4 py-3 font-mono">
                    <div className="text-slate-200">{inc.global_track_id}</div>
                    <div className="text-[10px] text-slate-400 tabular-nums">
                      {inc.object_class} • {Math.round(inc.confidence * 100)}%
                    </div>
                  </td>
                  <td className="px-4 py-3">
                    <div className="font-semibold text-slate-100">
                      {ACTIVITY_INFO[inc.activity_type]?.title || inc.activity_type.replace(/_/g, ' ')}
                    </div>
                    {ACTIVITY_INFO[inc.activity_type]?.summary && (
                      <div className="text-[11px] text-slate-400 max-w-[260px] truncate">
                        {ACTIVITY_INFO[inc.activity_type].summary}
                      </div>
                    )}
                  </td>
                  <td className="px-4 py-3 min-w-[130px]">
                    <div className="space-y-1">
                      <div className="flex items-center justify-between gap-2">
                        <span
                          className={`inline-flex items-center rounded border px-1.5 py-0.2 text-[10px] font-mono font-bold ${
                            RISK_BADGE[inc.risk_level] || RISK_BADGE.MEDIUM
                          }`}
                        >
                          {inc.risk_level}
                        </span>
                        <span className="font-mono text-[11px] font-bold text-white tabular-nums">
                          {inc.risk_score}
                        </span>
                      </div>
                      <div className="h-1.5 rounded-full bg-slate-800 overflow-hidden">
                        <div
                          className={`h-full rounded-full ${RISK_BAR[inc.risk_level] || RISK_BAR.MEDIUM}`}
                          style={{ width: `${Math.min(100, Math.max(4, inc.risk_score || 0))}%` }}
                        />
                      </div>
                    </div>
                  </td>
                  <td className="px-4 py-3">
                    {(() => {
                      const vm = VERDICT_META[inc.ai_verdict] || VERDICT_META.NEEDS_VERIFICATION;
                      return (
                        <span className={`inline-flex items-center gap-1 rounded border px-2 py-0.5 text-[10px] font-mono font-bold ${vm.badge}`}>
                          {vm.label}
                        </span>
                      );
                    })()}
                  </td>
                  <td className="px-4 py-3 font-mono text-[11px] text-slate-300">{inc.status}</td>
                  <td className="px-4 py-3">
                    {inc.evidence_id && (
                      <button
                        onClick={(e) => {
                          e.stopPropagation();
                          onSelectEvidence(inc.evidence_id);
                        }}
                        className="inline-flex items-center gap-1 rounded bg-emerald-500/15 border border-emerald-500/35 px-2 py-0.5 text-[11px] font-mono text-emerald-300 hover:bg-emerald-500/25"
                      >
                        <ShieldCheck className="w-3 h-3" /> {inc.evidence_id}
                      </button>
                    )}
                  </td>
                </tr>
              ))
            )}
          </tbody>
        </table>
      </div>

      {selected && (
        <div className="fixed inset-0 z-50 bg-black/80 backdrop-blur-sm flex items-center justify-center p-4">
          <div className="w-full max-w-4xl max-h-[90vh] overflow-y-auto rounded-2xl border border-slate-700 bg-slate-900 shadow-2xl">
            <div className="flex items-center justify-between px-5 py-3.5 border-b border-slate-800 sticky top-0 bg-slate-900/95">
              <div className="flex items-center gap-3">
                <span className="font-mono text-sm font-bold text-white">{selected.incident_code}</span>
                <span
                  className={`rounded border px-2 py-0.5 text-xs font-mono font-semibold ${
                    RISK_BADGE[selected.risk_level] || RISK_BADGE.MEDIUM
                  }`}
                >
                  {selected.risk_level} RISK • {selected.risk_score}/100
                </span>
              </div>
              <button onClick={() => setSelected(null)} className="text-slate-400 hover:text-white">
                <X className="w-5 h-5" />
              </button>
            </div>

            <div className="p-5 grid grid-cols-1 lg:grid-cols-2 gap-5">
              <div className="space-y-3">
                {selected.keyframe_url && (
                  <div className="rounded-xl overflow-hidden border border-slate-800 bg-black">
                    <div className="px-3 py-1.5 text-[11px] font-mono text-slate-400 border-b border-slate-800">
                      KEYFRAME EVIDENCE CAPTURE
                    </div>
                    <img src={selected.keyframe_url} alt={selected.incident_code} className="w-full" />
                  </div>
                )}
                {selected.clip_url && (
                  <div className="rounded-xl overflow-hidden border border-slate-800 bg-black">
                    <div className="px-3 py-1.5 text-[11px] font-mono text-slate-400 border-b border-slate-800 flex items-center justify-between">
                      <span className="flex items-center gap-1.5">
                        <Video className="w-3.5 h-3.5 text-emerald-400" /> RECORDED EVIDENCE REPLAY
                      </span>
                      <a
                        href={selected.clip_url}
                        download={`${selected.incident_code}_clip.mp4`}
                        className="text-emerald-300 hover:underline"
                      >
                        Download .MP4
                      </a>
                    </div>
                    <img
                      src={`/api/incidents/${selected.id}/replay`}
                      alt="Evidence Replay"
                      className="w-full"
                    />
                  </div>
                )}
              </div>

              <div className="space-y-4">
                <div className="rounded-xl border border-slate-800 bg-slate-950/60 p-4 space-y-2 text-xs">
                  <div className="text-[11px] uppercase tracking-wider text-slate-400 font-semibold">
                    Telemetry Summary
                  </div>
                  <p className="text-slate-200">{selected.description}</p>
                  <div className="grid grid-cols-2 gap-2 pt-2 font-mono text-[11px] text-slate-300">
                    <div>Camera: {selected.camera_code}</div>
                    <div>Zone: {selected.zone_name}</div>
                    <div>Global ID: {selected.global_track_id}</div>
                    <div>Fabric ID: {selected.evidence_id}</div>
                  </div>
                </div>

                <div className="space-y-3">
                  <div className="flex items-center justify-between">
                    <div className="flex items-center gap-1.5 font-semibold text-cyan-300 uppercase tracking-wider text-[11px]">
                      <BrainCircuit className="w-4 h-4" /> Deep AI Intelligence ({selected.ai_model_used})
                    </div>
                    <div className="flex items-center gap-1.5">
                      <button
                        disabled={reanalyzing}
                        onClick={() => handleReanalyze(selected.id, 'fast')}
                        className="inline-flex items-center gap-1 rounded border border-cyan-500/40 bg-cyan-500/15 px-2.5 py-1 text-[11px] text-cyan-200 hover:bg-cyan-500/25 disabled:opacity-50"
                      >
                        <RefreshCw className={`w-3 h-3 ${reanalyzing ? 'animate-spin' : ''}`} />
                        Fast AI
                      </button>
                      <button
                        disabled={reanalyzing}
                        onClick={() => handleReanalyze(selected.id, 'vision')}
                        title="Inspect raw keyframe pixels with qwen2.5vl:3b (~95s on CPU)"
                        className="inline-flex items-center gap-1 rounded border border-emerald-500/40 bg-emerald-500/15 px-2.5 py-1 text-[11px] text-emerald-200 hover:bg-emerald-500/25 disabled:opacity-50"
                      >
                        Vision Scan
                      </button>
                    </div>
                  </div>
                  {selected.ai_intelligence ? (
                    <IntelligenceDossierCard
                      dossier={selected.ai_intelligence}
                      modelUsed={selected.ai_model_used}
                      compact
                    />
                  ) : (
                    <div className="rounded-xl border border-cyan-500/30 bg-cyan-950/20 p-4 space-y-2.5 text-xs">
                      <div>
                        <div className="text-[11px] font-semibold text-slate-300 mb-1">Vision Inspection:</div>
                        <p className="text-slate-200 leading-relaxed whitespace-pre-line">{selected.ai_vision_analysis}</p>
                      </div>
                      <div>
                        <div className="text-[11px] font-semibold text-slate-300 mb-1">Duty Officer SOP Brief:</div>
                        <p className="text-slate-200 leading-relaxed whitespace-pre-line">{selected.ai_tactical_brief}</p>
                      </div>
                    </div>
                  )}
                </div>

                <div className="flex flex-wrap gap-2">
                  {['ACKNOWLEDGED', 'RESOLVED', 'FALSE_POSITIVE'].map((st) => (
                    <button
                      key={st}
                      onClick={() => handleStatusChange(selected.id, st)}
                      className="rounded-lg border border-slate-700 bg-slate-800 px-3 py-1.5 text-xs font-semibold text-slate-200 hover:bg-emerald-600/30 hover:border-emerald-400 transition"
                    >
                      Mark {st.replace('_', ' ')}
                    </button>
                  ))}
                </div>
              </div>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
