import React, { useCallback, useEffect, useState } from 'react';
import {
  ArrowRight,
  Bot,
  Clock,
  Cpu,
  Lock,
  Moon,
  RefreshCw,
  RotateCcw,
  Search,
  Sparkles,
  Sun,
} from 'lucide-react';
import { apiGet, apiPost } from '../api';
import { ACTIVITY_INFO, BEHAVIOR_LABELS, formatLocalDateTime, humanizeZone } from '../humanize';

const QUICK_QUERIES = ['CAM-01', 'CAM-02', 'person', 'pickpocket', 'fleeing', 'crouch', 'phone', 'weapon'];

export default function SearchAndTracePanel({ cameras, onSelectEvidence, onToast }) {
  const [query, setQuery] = useState('');
  const [cameraFilter, setCameraFilter] = useState('');
  const [results, setResults] = useState(null);
  const [searching, setSearching] = useState(false);

  const [agentInfo, setAgentInfo] = useState(null);

  const loadAgents = useCallback(async () => {
    try {
      const data = await apiGet('/api/ai/agents-status');
      setAgentInfo(data);
    } catch {
      // ignore transient error
    }
  }, []);

  const runSearch = useCallback(
    async (qOverride = query, camOverride = cameraFilter) => {
      setSearching(true);
      try {
        const params = new URLSearchParams();
        if (qOverride.trim()) params.set('q', qOverride.trim());
        if (camOverride) params.set('camera_code', camOverride);
        const data = await apiGet(`/api/search/trace?${params.toString()}`);
        setResults(data);
      } catch (err) {
        onToast(`Search error: ${err.message}`, true);
      } finally {
        setSearching(false);
      }
    },
    [query, cameraFilter, onToast]
  );

  useEffect(() => {
    loadAgents();
    runSearch('', '');
  }, [loadAgents]); // eslint-disable-line react-hooks/exhaustive-deps

  const handleResetFeedback = async () => {
    try {
      await apiPost('/api/ai/feedback-profile/reset', {});
      await loadAgents();
      onToast('Learned feedback rules reset.');
    } catch (err) {
      onToast(`Reset failed: ${err.message}`, true);
    }
  };

  const shiftCtx = agentInfo?.shift_context;
  const fb = agentInfo?.feedback;

  return (
    <div className="space-y-5 max-w-[1440px] mx-auto">
      {/* Row 1: 5-Agent Live Architecture Pipeline + Context Agent */}
      <div className="tactical-panel rounded-2xl p-5 space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <h2 className="text-sm font-bold text-emerald-300 flex items-center gap-2">
              <Bot className="w-4 h-4 text-cyan-400" />
              Live 5-Agent AI Pipeline &amp; Learning Status
            </h2>
            <p className="text-xs text-slate-400 mt-0.5">
              Real-time status of every specialized agent working together inside AEGIS.
            </p>
          </div>
          <div className="flex items-center gap-2">
            {shiftCtx && (
              <span
                title={shiftCtx.note}
                className={`inline-flex items-center gap-1.5 rounded-full border px-3 py-1 text-[11px] font-semibold ${
                  shiftCtx.is_high_alert_hours
                    ? 'bg-indigo-500/20 border-indigo-400/45 text-indigo-200'
                    : 'bg-emerald-500/15 border-emerald-500/35 text-emerald-200'
                }`}
              >
                {shiftCtx.is_high_alert_hours ? <Moon className="w-3.5 h-3.5" /> : <Sun className="w-3.5 h-3.5" />}
                {shiftCtx.label} ({shiftCtx.time_str})
              </span>
            )}
            <button
              onClick={loadAgents}
              className="p-2 rounded-lg border border-slate-700 bg-slate-900 hover:bg-slate-800 text-slate-300"
              title="Refresh agent status"
            >
              <RefreshCw className="w-3.5 h-3.5" />
            </button>
          </div>
        </div>

        <div className="grid grid-cols-1 md:grid-cols-2 xl:grid-cols-5 gap-3">
          {(agentInfo?.agents || []).map((ag, idx) => (
            <div key={ag.id} className="surface-card rounded-xl p-3.5 space-y-2 relative">
              <div className="flex items-center justify-between gap-2">
                <span className="font-mono text-[10px] text-slate-500 font-bold">AGENT 0{idx + 1}</span>
                <span
                  className={`rounded-full px-2 py-0.5 text-[9px] font-bold uppercase ${
                    ag.status === 'ACTIVE'
                      ? 'bg-emerald-500/20 text-emerald-300 border border-emerald-500/40'
                      : 'bg-amber-500/20 text-amber-200 border border-amber-500/40'
                  }`}
                >
                  {ag.status}
                </span>
              </div>
              <div className="text-xs font-bold text-white leading-snug">{ag.name}</div>
              <p className="text-[11px] text-slate-400 leading-snug">{ag.detail}</p>
            </div>
          ))}
        </div>

        {/* Feedback / Learn Summary */}
        <div className="rounded-xl border border-slate-800 bg-slate-950/60 p-3.5 flex flex-wrap items-center justify-between gap-3">
          <div className="space-y-0.5">
            <div className="text-xs font-semibold text-cyan-300 flex items-center gap-1.5">
              <Sparkles className="w-3.5 h-3.5" /> Human Feedback &amp; Auto-Tuning Loop
            </div>
            <p className="text-[11px] text-slate-400">
              {fb && fb.total_feedback > 0
                ? `Learned from ${fb.total_feedback} officer review(s) across ${fb.learned_rules_count} camera/activity rule(s). Repeated "False Positive" marks automatically raise confidence thresholds to cut noise.`
                : 'When you mark incidents as FALSE POSITIVE or CONFIRMED/RESOLVED, AEGIS automatically learns per camera to reduce false alarms over time.'}
            </p>
          </div>
          {fb && fb.learned_rules_count > 0 && (
            <button
              onClick={handleResetFeedback}
              className="inline-flex items-center gap-1.5 rounded-lg border border-slate-700 bg-slate-900 hover:border-amber-500/45 hover:text-amber-200 px-3 py-1.5 text-[11px] font-semibold text-slate-300 transition"
            >
              <RotateCcw className="w-3.5 h-3.5" /> Reset Learned Rules
            </button>
          )}
        </div>
      </div>

      {/* Row 2: Global Search & Trace */}
      <div className="tactical-panel rounded-2xl p-5 space-y-4">
        <div>
          <h2 className="text-sm font-bold text-cyan-300 flex items-center gap-2">
            <Search className="w-4 h-4" /> Search &amp; Trace Across All Cameras
          </h2>
          <p className="text-xs text-slate-400 mt-0.5">
            Type a person ID, camera name, or event type to trace their full movement path, incidents, and sealed evidence.
          </p>
        </div>

        <form
          onSubmit={(e) => {
            e.preventDefault();
            runSearch(query, cameraFilter);
          }}
          className="flex flex-wrap gap-2"
        >
          <div className="relative flex-1 min-w-[220px]">
            <Search className="w-4 h-4 text-slate-500 absolute left-3 top-1/2 -translate-y-1/2" />
            <input
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              placeholder="Search person ID (GLB-P-001), camera (CAM-02), activity (theft, weapon, crouch)…"
              className="w-full rounded-xl border border-slate-700 bg-slate-950 pl-9 pr-3 py-2.5 text-xs text-white placeholder:text-slate-500 focus:outline-none focus:border-cyan-500/60"
            />
          </div>
          <select
            value={cameraFilter}
            onChange={(e) => {
              setCameraFilter(e.target.value);
              runSearch(query, e.target.value);
            }}
            className="rounded-xl border border-slate-700 bg-slate-950 px-3 py-2.5 text-xs font-mono text-white"
          >
            <option value="">All Cameras</option>
            {cameras.map((c) => (
              <option key={c.camera_code} value={c.camera_code}>
                {c.camera_code} — {c.name}
              </option>
            ))}
          </select>
          <button
            type="submit"
            disabled={searching}
            className="inline-flex items-center gap-1.5 rounded-xl bg-cyan-600 hover:bg-cyan-500 px-5 py-2.5 text-xs font-semibold text-white disabled:opacity-50 transition"
          >
            <Cpu className={`w-3.5 h-3.5 ${searching ? 'animate-spin' : ''}`} />
            {searching ? 'Searching…' : 'Trace'}
          </button>
        </form>

        <div className="flex flex-wrap items-center gap-1.5">
          <span className="text-[10px] font-mono uppercase text-slate-500 mr-1">Quick:</span>
          {QUICK_QUERIES.map((qChip) => (
            <button
              key={qChip}
              type="button"
              onClick={() => {
                setQuery(qChip);
                runSearch(qChip, cameraFilter);
              }}
              className="rounded-lg border border-slate-800 bg-slate-900 hover:border-cyan-500/45 hover:text-cyan-200 px-2.5 py-1 text-[11px] text-slate-300 transition"
            >
              {qChip}
            </button>
          ))}
        </div>

        {results && (
          <div className="space-y-4 pt-2">
            {/* Cross-camera trail summary */}
            {results.cameras_touched?.length > 0 && (
              <div className="flex flex-wrap items-center gap-2 rounded-xl border border-slate-800 bg-slate-950/60 px-4 py-2.5 text-xs">
                <span className="text-slate-400">Cameras matched:</span>
                {results.cameras_touched.map((camId, i) => (
                  <React.Fragment key={camId}>
                    {i > 0 && <ArrowRight className="w-3.5 h-3.5 text-emerald-400" />}
                    <span className="rounded-md bg-emerald-500/15 border border-emerald-500/35 px-2 py-0.5 font-mono text-emerald-300 font-semibold">
                      {camId}
                    </span>
                  </React.Fragment>
                ))}
              </div>
            )}

            <div className="grid grid-cols-1 lg:grid-cols-12 gap-4">
              {/* Timeline / Journey */}
              <div className="lg:col-span-6 space-y-2.5">
                <h3 className="text-xs font-bold uppercase tracking-wider text-slate-200 flex items-center gap-2">
                  <Clock className="w-4 h-4 text-emerald-400" />
                  Movement &amp; Event Timeline ({results.journey?.length || 0})
                </h3>
                {!results.journey?.length ? (
                  <div className="rounded-xl border border-dashed border-slate-800 py-8 text-center text-xs text-slate-500">
                    No matching events found. Try another search word.
                  </div>
                ) : (
                  <ul className="space-y-2 max-h-[380px] overflow-y-auto pr-1">
                    {results.journey.slice().reverse().map((step, i) => {
                      const isInc = step.type === 'incident';
                      const label = isInc
                        ? ACTIVITY_INFO[step.label]?.title || step.label.replace(/_/g, ' ')
                        : BEHAVIOR_LABELS[step.label] || step.label.replace(/_/g, ' ');
                      return (
                        <li
                          key={i}
                          className={`rounded-xl border px-3.5 py-2.5 text-xs flex items-center justify-between gap-3 ${
                            isInc
                              ? 'border-amber-500/35 bg-amber-950/20'
                              : 'border-slate-800 bg-slate-950/55'
                          }`}
                        >
                          <div className="min-w-0">
                            <div className="flex items-center gap-2">
                              <span className="font-mono text-[10px] font-bold text-cyan-300">
                                {step.camera_code}
                              </span>
                              <span className="font-semibold text-white truncate">{label}</span>
                            </div>
                            <div className="text-[11px] text-slate-400">
                              {humanizeZone(step.zone)} • <span className="font-mono">{step.track_id}</span>
                            </div>
                          </div>
                          <span className="text-[10px] font-mono text-slate-400 shrink-0 tabular-nums">
                            {formatLocalDateTime(step.time)}
                          </span>
                        </li>
                      );
                    })}
                  </ul>
                )}
              </div>

              {/* Matching Incidents & Sealed Evidence */}
              <div className="lg:col-span-6 space-y-3">
                <h3 className="text-xs font-bold uppercase tracking-wider text-slate-200">
                  Matching Incidents ({results.incidents?.length || 0})
                </h3>
                {!results.incidents?.length ? (
                  <div className="rounded-xl border border-dashed border-slate-800 py-8 text-center text-xs text-slate-500">
                    No matching incidents for this query.
                  </div>
                ) : (
                  <div className="space-y-2 max-h-[380px] overflow-y-auto pr-1">
                    {results.incidents.slice(0, 20).map((inc) => (
                      <div
                        key={inc.id}
                        className="surface-card rounded-xl px-3.5 py-2.5 text-xs flex items-center justify-between gap-3"
                      >
                        <div className="min-w-0 space-y-0.5">
                          <div className="font-semibold text-white truncate">
                            {ACTIVITY_INFO[inc.activity_type]?.title || inc.activity_type.replace(/_/g, ' ')}
                          </div>
                          <div className="text-[11px] text-slate-400 font-mono">
                            {inc.camera_code} • {inc.incident_code} • {formatLocalDateTime(inc.created_at)}
                          </div>
                        </div>
                        <div className="flex items-center gap-2 shrink-0">
                          <span
                            className={`rounded-md border px-2 py-0.5 font-mono text-[10px] font-bold ${
                              inc.risk_level === 'HIGH'
                                ? 'bg-red-500/20 border-red-500/45 text-red-200'
                                : inc.risk_level === 'MEDIUM'
                                  ? 'bg-amber-500/20 border-amber-500/40 text-amber-200'
                                  : 'bg-sky-500/20 border-sky-500/40 text-sky-200'
                            }`}
                          >
                            {inc.risk_score}
                          </span>
                          {inc.evidence_id && onSelectEvidence && (
                            <button
                              onClick={() => onSelectEvidence(inc.evidence_id)}
                              className="p-1.5 rounded-lg border border-emerald-500/35 bg-emerald-500/15 text-emerald-300 hover:bg-emerald-500/25"
                              title={`Open sealed evidence ${inc.evidence_id}`}
                            >
                              <Lock className="w-3 h-3" />
                            </button>
                          )}
                        </div>
                      </div>
                    ))}
                  </div>
                )}
              </div>
            </div>
          </div>
        )}
      </div>
    </div>
  );
}
