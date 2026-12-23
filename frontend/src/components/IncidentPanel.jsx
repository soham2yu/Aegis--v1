import React, { useState } from 'react';
import {
  BrainCircuit,
  FileWarning,
  Filter,
  RefreshCw,
  ShieldCheck,
  Video,
  X,
} from 'lucide-react';
import { apiPatch, apiPost } from '../api';
import IntelligenceDossierCard, { VERDICT_META } from './IntelligenceDossierCard';

const RISK_BADGE = {
  HIGH: 'bg-red-500/20 text-red-300 border-red-500/40',
  MEDIUM: 'bg-amber-500/20 text-amber-300 border-amber-500/40',
  LOW: 'bg-sky-500/20 text-sky-300 border-sky-500/40',
};

export default function IncidentPanel({ incidents, onRefresh, onSelectEvidence, onToast }) {
  const [riskFilter, setRiskFilter] = useState('ALL');
  const [selected, setSelected] = useState(null);
  const [reanalyzing, setReanalyzing] = useState(false);

  const filtered =
    riskFilter === 'ALL'
      ? incidents
      : incidents.filter((inc) => inc.risk_level === riskFilter);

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
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h2 className="text-sm font-semibold uppercase tracking-wider text-emerald-300 flex items-center gap-2">
            <FileWarning className="w-4 h-4 text-amber-400" />
            Incident History & Ollama Multimodal Threat Intelligence
          </h2>
          <p className="text-xs text-slate-400">
            Click any incident to inspect YOLOv8 keyframe, video clip, Ollama Vision AI assessment, and Duty Officer SOP.
          </p>
        </div>

        <div className="flex items-center gap-1.5">
          <Filter className="w-3.5 h-3.5 text-slate-400 mr-1" />
          {['ALL', 'HIGH', 'MEDIUM', 'LOW'].map((lvl) => (
            <button
              key={lvl}
              onClick={() => setRiskFilter(lvl)}
              className={`rounded-lg px-2.5 py-1 text-xs font-semibold border transition ${
                riskFilter === lvl
                  ? 'border-emerald-400 bg-emerald-500/20 text-emerald-200'
                  : 'border-slate-800 bg-slate-900 text-slate-400 hover:text-white'
              }`}
            >
              {lvl}
            </button>
          ))}
        </div>
      </div>

      <div className="rounded-xl border border-slate-800 bg-slate-900/75 overflow-x-auto">
        <table className="w-full text-left text-xs">
          <thead className="border-b border-slate-800 bg-slate-950/70 text-[11px] uppercase tracking-wider text-slate-400">
            <tr>
              <th className="px-4 py-3">Incident</th>
              <th className="px-4 py-3">Camera / Zone</th>
              <th className="px-4 py-3">Track / Class</th>
              <th className="px-4 py-3">Activity</th>
              <th className="px-4 py-3">Risk</th>
              <th className="px-4 py-3">AI Verdict</th>
              <th className="px-4 py-3">Status</th>
              <th className="px-4 py-3">Evidence</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-slate-800/80">
            {filtered.length === 0 ? (
              <tr>
                <td colSpan={8} className="px-4 py-10 text-center text-slate-500">
                  No incidents matching current filter.
                </td>
              </tr>
            ) : (
              filtered.map((inc) => (
                <tr
                  key={inc.id}
                  onClick={() => setSelected(inc)}
                  className="hover:bg-slate-800/45 cursor-pointer transition"
                >
                  <td className="px-4 py-3 font-mono font-semibold text-slate-200">
                    <div>{inc.incident_code}</div>
                    <div className="text-[10px] text-slate-500">
                      {new Date(inc.created_at).toLocaleString()}
                    </div>
                  </td>
                  <td className="px-4 py-3">
                    <div className="font-mono text-emerald-300">{inc.camera_code}</div>
                    <div className="text-[11px] text-slate-400">{inc.zone_name}</div>
                  </td>
                  <td className="px-4 py-3 font-mono">
                    <div className="text-slate-200">{inc.global_track_id}</div>
                    <div className="text-[11px] text-slate-400">
                      {inc.object_class} ({Math.round(inc.confidence * 100)}%)
                    </div>
                  </td>
                  <td className="px-4 py-3 font-medium text-slate-200">
                    {inc.activity_type.replace(/_/g, ' ')}
                  </td>
                  <td className="px-4 py-3">
                    <span
                      className={`inline-flex items-center gap-1 rounded border px-2 py-0.5 text-[11px] font-mono font-semibold ${
                        RISK_BADGE[inc.risk_level] || RISK_BADGE.MEDIUM
                      }`}
                    >
                      {inc.risk_level} ({inc.risk_score})
                    </span>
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
