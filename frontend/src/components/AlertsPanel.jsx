import React, { useState } from 'react';
import { BellRing, CheckCircle2, Clock, Gauge, ShieldAlert, ShieldCheck, UserCheck } from 'lucide-react';
import { apiPost } from '../api';
import { humanizeAlert } from '../humanize';

const SEV_STYLES = {
  HIGH: 'border-red-500/45 border-l-4 border-l-red-500 bg-red-950/25',
  MEDIUM: 'border-amber-500/40 border-l-4 border-l-amber-400 bg-amber-950/20',
  LOW: 'border-sky-500/35 border-l-4 border-l-sky-400 bg-sky-950/20',
};

const SEV_BADGE = {
  HIGH: 'bg-red-500/20 text-red-300 border-red-500/40',
  MEDIUM: 'bg-amber-500/20 text-amber-300 border-amber-500/40',
  LOW: 'bg-sky-500/20 text-sky-300 border-sky-500/40',
};

const SEV_LABEL = {
  HIGH: 'Urgent',
  MEDIUM: 'Watch',
  LOW: 'Info',
};

function ThreatGauge({ activeAlerts }) {
  const highCount = activeAlerts.filter((a) => a.severity === 'HIGH').length;
  const medCount = activeAlerts.filter((a) => a.severity === 'MEDIUM').length;
  const lowCount = activeAlerts.filter((a) => a.severity === 'LOW').length;
  const score = Math.min(100, highCount * 38 + medCount * 18 + activeAlerts.length * 6);
  const condition = score >= 60 ? 'High Alert' : score >= 25 ? 'Caution' : 'All Clear';
  const stroke = score >= 60 ? '#ef4444' : score >= 25 ? '#f59e0b' : '#10b981';
  const condText = score >= 60 ? 'text-red-400' : score >= 25 ? 'text-amber-300' : 'text-emerald-400';

  const r = 24;
  const circ = 2 * Math.PI * r;
  const dash = (score / 100) * circ;

  return (
    <div className="tactical-panel rounded-2xl p-4 space-y-3.5">
      <div className="flex items-center justify-between gap-4">
        <div className="space-y-1 min-w-0">
          <div className="text-[11px] font-medium text-slate-400 flex items-center gap-1.5">
            <Gauge className="w-3.5 h-3.5 text-cyan-400" /> Overall Safety Status
          </div>
          <div className={`text-xl font-bold tracking-tight leading-tight ${condText}`}>
            {condition}
          </div>
          <div className="text-xs text-slate-400 leading-snug">
            {activeAlerts.length === 0
              ? 'Everything looks calm across your cameras.'
              : `${activeAlerts.length} alert(s) need a quick review.`}
          </div>
        </div>

        <div className="relative w-20 h-20 shrink-0 flex items-center justify-center">
          <svg className="w-20 h-20 -rotate-90" viewBox="0 0 60 60">
            <circle cx="30" cy="30" r={r} fill="none" stroke="rgba(30,41,59,0.9)" strokeWidth="5.5" />
            <circle
              cx="30"
              cy="30"
              r={r}
              fill="none"
              stroke={stroke}
              strokeWidth="5.5"
              strokeDasharray={`${dash} ${circ}`}
              strokeLinecap="round"
              style={{ transition: 'stroke-dasharray 350ms ease' }}
            />
          </svg>
          <div className="absolute flex flex-col items-center leading-none">
            <span className="font-mono text-base font-extrabold text-white tabular-nums">{score}</span>
            <span className="text-[9px] text-slate-500 mt-0.5">risk</span>
          </div>
        </div>
      </div>

      <div className="grid grid-cols-3 gap-2 pt-0.5">
        <div className="rounded-xl bg-red-950/25 border border-red-500/20 px-2.5 py-1.5 text-center">
          <div className="font-mono text-sm font-bold text-red-300 tabular-nums">{highCount}</div>
          <div className="text-[10px] text-red-300/80">Urgent</div>
        </div>
        <div className="rounded-xl bg-amber-950/25 border border-amber-500/20 px-2.5 py-1.5 text-center">
          <div className="font-mono text-sm font-bold text-amber-300 tabular-nums">{medCount}</div>
          <div className="text-[10px] text-amber-300/80">Watch</div>
        </div>
        <div className="rounded-xl bg-sky-950/25 border border-sky-500/20 px-2.5 py-1.5 text-center">
          <div className="font-mono text-sm font-bold text-sky-300 tabular-nums">{lowCount}</div>
          <div className="text-[10px] text-sky-300/80">Info</div>
        </div>
      </div>
    </div>
  );
}

export default function AlertsPanel({ alerts, onAcknowledge, onToast }) {
  const [filter, setFilter] = useState('ACTIVE');
  const activeAlerts = alerts.filter((a) => !a.acknowledged);

  const visibleAlerts = alerts.filter((al) => {
    if (filter === 'ACTIVE') return !al.acknowledged;
    if (filter === 'HIGH') return al.severity === 'HIGH';
    return true;
  });

  const handleAck = async (alertId) => {
    try {
      await apiPost(`/api/alerts/${alertId}/acknowledge`, {
        acknowledged_by: 'MAJ. V. RATHORE (DUTY OFFICER)',
      });
      onAcknowledge();
      onToast('Alert marked as reviewed.');
    } catch (err) {
      onToast(`Could not acknowledge alert: ${err.message}`, true);
    }
  };

  const handleAckAll = async () => {
    try {
      const res = await apiPost('/api/alerts/acknowledge-all', {
        acknowledged_by: 'MAJ. V. RATHORE (DUTY OFFICER)',
      });
      onAcknowledge();
      onToast(`Marked ${res.acknowledged_count} alert(s) as reviewed.`);
    } catch (err) {
      onToast(`Could not mark all alerts: ${err.message}`, true);
    }
  };

  return (
    <div className="space-y-4">
      <ThreatGauge activeAlerts={activeAlerts} />

      <div className="tactical-panel rounded-2xl flex flex-col overflow-hidden">
        <div className="px-4 py-3 border-b border-slate-800/80 flex flex-wrap items-center justify-between gap-2">
          <h3 className="text-xs font-bold text-slate-100 flex items-center gap-2">
            <BellRing className="w-4 h-4 text-red-400" />
            Recent Alerts
          </h3>

          <div className="flex items-center gap-1.5">
            {activeAlerts.length > 0 && (
              <button
                onClick={handleAckAll}
                className="rounded-lg border border-slate-700 bg-slate-900/90 hover:border-emerald-500/50 hover:text-emerald-200 px-2 py-1 text-[10px] font-semibold text-slate-300 transition"
              >
                Mark All Seen
              </button>
            )}
            <div className="flex items-center gap-1 rounded-lg bg-slate-950/70 border border-slate-800/90 p-0.5 text-[10px] font-medium">
            {[
              { id: 'ACTIVE', label: `Active (${activeAlerts.length})` },
              { id: 'HIGH', label: 'Urgent' },
              { id: 'ALL', label: `All (${alerts.length})` },
            ].map((tab) => (
              <button
                key={tab.id}
                onClick={() => setFilter(tab.id)}
                className={`rounded-md px-2 py-1 font-semibold transition ${
                  filter === tab.id
                    ? 'bg-emerald-500/20 text-emerald-200 border border-emerald-500/35'
                    : 'text-slate-400 hover:text-white border border-transparent'
                }`}
              >
                {tab.label}
              </button>
            ))}
            </div>
          </div>
        </div>

        <div className="p-3 space-y-2.5 overflow-y-auto max-h-[560px]">
          {visibleAlerts.length === 0 ? (
            <div className="text-center py-12 px-4 space-y-2">
              <ShieldCheck className="w-9 h-9 text-emerald-400/75 mx-auto" />
              <div className="text-sm font-semibold text-slate-200">
                {filter === 'ACTIVE' ? 'No Active Alerts' : 'No matching alerts'}
              </div>
              <p className="text-xs text-slate-500 max-w-xs mx-auto leading-relaxed">
                {filter === 'ACTIVE'
                  ? 'All cameras are calm. New alerts will show up here in plain English.'
                  : 'Try another filter tab to see other alerts.'}
              </p>
            </div>
          ) : (
            visibleAlerts.map((al) => {
              const h = humanizeAlert(al);
              return (
                <div
                  key={al.id}
                  className={`rounded-xl border p-3.5 transition space-y-2 ${
                    al.acknowledged
                      ? 'border-slate-800/80 border-l-4 border-l-slate-700 bg-slate-950/35 opacity-60'
                      : SEV_STYLES[al.severity] || SEV_STYLES.MEDIUM
                  }`}
                >
                  {/* Row 1: Priority + Camera + Time */}
                  <div className="flex items-center justify-between gap-2">
                    <div className="flex items-center gap-2 min-w-0">
                      <span
                        className={`rounded-md border px-2 py-0.5 text-[10px] font-bold shrink-0 ${
                          SEV_BADGE[al.severity] || SEV_BADGE.MEDIUM
                        }`}
                      >
                        {SEV_LABEL[al.severity] || al.severity}
                      </span>
                      <span className="text-[11px] font-medium text-slate-300 truncate">
                        {al.camera_code} • {h.zone}
                      </span>
                    </div>
                    <span
                      className="inline-flex items-center gap-1 text-[11px] text-slate-400 shrink-0 tabular-nums"
                      title={h.exactTime}
                    >
                      <Clock className="w-3 h-3" />
                      {h.timeAgo}
                    </span>
                  </div>

                  {/* Row 2: Clear Human Headline & 1-Sentence Explanation */}
                  <div className="space-y-0.5">
                    <div className="text-sm font-bold text-white flex items-center gap-1.5 leading-snug">
                      <ShieldAlert className="w-4 h-4 shrink-0 text-red-300/90" />
                      <span>{h.title}</span>
                    </div>
                    <p className="text-xs text-slate-200/90 leading-relaxed pl-[22px]">
                      {h.summary}
                    </p>
                  </div>

                  {/* Row 3: Plain Action + One-Click Acknowledge */}
                  <div className="pt-2 border-t border-slate-800/55 flex items-center justify-between gap-2">
                    <span className="inline-flex items-center gap-1.5 text-[11px] text-slate-300 truncate">
                      <UserCheck className="w-3.5 h-3.5 text-cyan-400 shrink-0" />
                      <span>
                        <span className="text-slate-400">Send: </span>
                        <strong className="font-semibold text-slate-100">{h.unitLabel}</strong>
                      </span>
                    </span>
                    {al.acknowledged ? (
                      <span className="inline-flex items-center gap-1 text-[11px] text-emerald-400 font-medium shrink-0">
                        <CheckCircle2 className="w-3.5 h-3.5" /> Reviewed
                      </span>
                    ) : (
                      <button
                        onClick={() => handleAck(al.id)}
                        className="shrink-0 rounded-lg bg-emerald-500/15 hover:bg-emerald-500/30 border border-emerald-500/45 px-3 py-1 text-xs font-semibold text-emerald-200 transition"
                      >
                        Mark Seen
                      </button>
                    )}
                  </div>
                </div>
              );
            })
          )}
        </div>
      </div>
    </div>
  );
}
