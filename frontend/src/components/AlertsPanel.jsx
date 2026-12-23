import React from 'react';
import { BellRing, CheckCircle2, Gauge, ShieldAlert, ShieldCheck } from 'lucide-react';
import { apiPost } from '../api';

const SEV_STYLES = {
  HIGH: 'border-red-500/55 bg-red-950/35 text-red-100',
  MEDIUM: 'border-amber-500/45 bg-amber-950/25 text-amber-100',
  LOW: 'border-sky-500/40 bg-sky-950/25 text-sky-100',
};

function ThreatGauge({ activeAlerts }) {
  const highCount = activeAlerts.filter((a) => a.severity === 'HIGH').length;
  const medCount = activeAlerts.filter((a) => a.severity === 'MEDIUM').length;
  const score = Math.min(100, highCount * 38 + medCount * 18 + activeAlerts.length * 6);
  const condition = score >= 60 ? 'ALERT RED' : score >= 25 ? 'GUARDED AMBER' : 'CLEAR GREEN';
  const stroke = score >= 60 ? '#ef4444' : score >= 25 ? '#f59e0b' : '#10b981';

  return (
    <div className="tactical-panel rounded-2xl p-4 flex items-center justify-between gap-4">
      <div className="space-y-1">
        <div className="text-[10px] font-mono uppercase tracking-widest text-slate-400 flex items-center gap-1.5">
          <Gauge className="w-3.5 h-3.5 text-cyan-400" /> Base Threat Condition
        </div>
        <div
          className={`text-sm font-mono font-bold ${
            score >= 60 ? 'text-red-400' : score >= 25 ? 'text-amber-300' : 'text-emerald-400'
          }`}
        >
          {condition}
        </div>
        <div className="text-[11px] text-slate-400">
          {activeAlerts.length === 0
            ? 'No unacknowledged threats across perimeter.'
            : `${activeAlerts.length} active alert(s) awaiting Duty Officer review.`}
        </div>
      </div>

      <div className="relative w-16 h-16 shrink-0 flex items-center justify-center">
        <svg className="w-16 h-16 -rotate-90" viewBox="0 0 36 36">
          <circle cx="18" cy="18" r="15" fill="none" stroke="#1e293b" strokeWidth="3.2" />
          <circle
            cx="18"
            cy="18"
            r="15"
            fill="none"
            stroke={stroke}
            strokeWidth="3.2"
            strokeDasharray={`${(score / 100) * 94.2} 94.2`}
            strokeLinecap="round"
          />
        </svg>
        <span className="absolute font-mono text-xs font-bold text-white">{score}</span>
      </div>
    </div>
  );
}

export default function AlertsPanel({ alerts, onAcknowledge, onToast }) {
  const activeAlerts = alerts.filter((a) => !a.acknowledged);

  const handleAck = async (alertId) => {
    try {
      await apiPost(`/api/alerts/${alertId}/acknowledge`, {
        acknowledged_by: 'MAJ. V. RATHORE (DUTY OFFICER)',
      });
      onAcknowledge();
      onToast('Alert acknowledged by Duty Officer.');
    } catch (err) {
      onToast(`Acknowledge error: ${err.message}`, true);
    }
  };

  return (
    <div className="space-y-4">
      <ThreatGauge activeAlerts={activeAlerts} />

      <div className="tactical-panel rounded-2xl flex flex-col">
        <div className="px-4 py-3 border-b border-slate-800/80 flex items-center justify-between">
          <h3 className="text-xs font-bold uppercase tracking-wider text-slate-200 flex items-center gap-2">
            <BellRing className="w-4 h-4 text-red-400" />
            Real-Time Command Alerts
          </h3>
          <span
            className={`rounded-full border px-2.5 py-0.5 text-[11px] font-mono font-semibold ${
              activeAlerts.length > 0
                ? 'bg-red-500/20 border-red-500/40 text-red-300'
                : 'bg-emerald-500/15 border-emerald-500/35 text-emerald-300'
            }`}
          >
            {activeAlerts.length} ACTIVE
          </span>
        </div>

        <div className="p-3.5 space-y-2.5 overflow-y-auto max-h-[540px]">
          {alerts.length === 0 ? (
            <div className="text-center py-10 space-y-2">
              <ShieldCheck className="w-8 h-8 text-emerald-400/70 mx-auto" />
              <div className="text-xs font-semibold text-slate-300">Perimeter Secure</div>
              <p className="text-[11px] text-slate-500 max-w-xs mx-auto">
                Real-time YOLO11 + Pose security alerts will appear here automatically upon suspicious behavior or zone breach.
              </p>
            </div>
          ) : (
            alerts.map((al) => (
              <div
                key={al.id}
                className={`rounded-xl border p-3 transition ${
                  al.acknowledged
                    ? 'border-slate-800 bg-slate-950/40 opacity-60'
                    : SEV_STYLES[al.severity] || SEV_STYLES.MEDIUM
                }`}
              >
                <div className="flex items-start justify-between gap-2">
                  <div className="flex items-center gap-1.5 text-xs font-semibold">
                    <ShieldAlert className="w-3.5 h-3.5 shrink-0" />
                    <span>{al.title}</span>
                  </div>
                  <span className="text-[10px] font-mono text-slate-400 shrink-0">
                    {new Date(al.created_at).toLocaleTimeString()}
                  </span>
                </div>
                <p className="mt-1.5 text-xs text-slate-300 leading-relaxed">{al.message}</p>
                <div className="mt-2.5 flex items-center justify-between gap-2">
                  <span className="text-[10px] font-mono uppercase tracking-wide text-slate-400">
                    Unit: {al.recipient_unit}
                  </span>
                  {al.acknowledged ? (
                    <span className="inline-flex items-center gap-1 text-[11px] text-emerald-400 font-medium">
                      <CheckCircle2 className="w-3.5 h-3.5" /> Ack by {al.acknowledged_by}
                    </span>
                  ) : (
                    <button
                      onClick={() => handleAck(al.id)}
                      className="rounded-lg bg-slate-100/10 hover:bg-emerald-500/30 border border-slate-600 hover:border-emerald-400 px-2.5 py-1 text-[11px] font-semibold text-white transition"
                    >
                      Acknowledge
                    </button>
                  )}
                </div>
              </div>
            ))
          )}
        </div>
      </div>
    </div>
  );
}
