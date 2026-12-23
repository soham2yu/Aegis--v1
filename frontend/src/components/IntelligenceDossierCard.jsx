import React from 'react';
import {
  AlertTriangle,
  Camera,
  CheckCircle2,
  Eye,
  HelpCircle,
  Package,
  ShieldAlert,
  ShieldCheck,
  Sparkles,
  UserCheck,
} from 'lucide-react';

export const VERDICT_META = {
  REAL_RISK: {
    label: 'REAL RISK',
    cls: 'border-red-500/60 bg-red-950/40 text-red-200',
    badge: 'bg-red-500/25 border-red-500/60 text-red-200',
    Icon: ShieldAlert,
  },
  DISTRACTION_SUSPECTED: {
    label: 'POSSIBLE DISTRACTION',
    cls: 'border-amber-500/60 bg-amber-950/35 text-amber-100',
    badge: 'bg-amber-500/25 border-amber-500/60 text-amber-200',
    Icon: AlertTriangle,
  },
  FAKE_OR_BENIGN: {
    label: 'FAKE / BENIGN',
    cls: 'border-emerald-500/50 bg-emerald-950/30 text-emerald-100',
    badge: 'bg-emerald-500/20 border-emerald-500/50 text-emerald-200',
    Icon: ShieldCheck,
  },
  NEEDS_VERIFICATION: {
    label: 'NEEDS VERIFICATION',
    cls: 'border-cyan-500/50 bg-cyan-950/30 text-cyan-100',
    badge: 'bg-cyan-500/20 border-cyan-500/50 text-cyan-200',
    Icon: HelpCircle,
  },
};

function ScoreBar({ label, value, colorClass }) {
  const pct = Math.max(0, Math.min(100, Number(value || 0)));
  return (
    <div className="space-y-1">
      <div className="flex justify-between text-[11px] font-mono">
        <span className="text-slate-300">{label}</span>
        <span className="font-bold text-white">{pct}%</span>
      </div>
      <div className="h-2 rounded-full bg-slate-800 overflow-hidden">
        <div className={`h-full transition-all ${colorClass}`} style={{ width: `${pct}%` }} />
      </div>
    </div>
  );
}

export default function IntelligenceDossierCard({ dossier, modelUsed, compact = false }) {
  if (!dossier) return null;
  const meta = VERDICT_META[dossier.verdict] || VERDICT_META.NEEDS_VERIFICATION;
  const Icon = meta.Icon;

  return (
    <div className={`rounded-2xl border p-4 space-y-3.5 text-xs ${meta.cls}`}>
      {/* Header Verdict Banner */}
      <div className="flex flex-wrap items-start justify-between gap-2">
        <div className="space-y-1">
          <div className="flex flex-wrap items-center gap-2">
            <span className={`inline-flex items-center gap-1.5 rounded-md border px-2.5 py-0.5 text-[11px] font-mono font-bold ${meta.badge}`}>
              <Icon className="w-3.5 h-3.5" />
              {meta.label}
            </span>
            {dossier.confidence_pct != null && (
              <span className="font-mono text-[10px] text-slate-300">
                AI Confidence: {dossier.confidence_pct}%
              </span>
            )}
          </div>
          <div className="text-sm font-semibold text-white leading-snug">{dossier.headline}</div>
        </div>
        {modelUsed && (
          <span className="rounded-md border border-slate-700/80 bg-slate-950/60 px-2 py-0.5 text-[10px] font-mono text-cyan-300">
            {modelUsed}
          </span>
        )}
      </div>

      {/* 3-Way Probability Gauges */}
      <div className="grid grid-cols-1 sm:grid-cols-3 gap-3 rounded-xl border border-slate-800/80 bg-slate-950/55 p-3">
        <ScoreBar label="Real Security Risk" value={dossier.real_risk_score} colorClass="bg-gradient-to-r from-amber-500 to-red-500" />
        <ScoreBar label="Fake / Benign Alarm" value={dossier.false_alarm_pct} colorClass="bg-gradient-to-r from-cyan-500 to-emerald-400" />
        <ScoreBar label="Distraction / Decoy" value={dossier.distraction_pct} colorClass="bg-gradient-to-r from-yellow-400 to-orange-500" />
      </div>

      {/* Detailed Breakdown Grid */}
      <div className={`grid gap-3 ${compact ? 'grid-cols-1' : 'grid-cols-1 md:grid-cols-2'}`}>
        <div className="rounded-xl border border-slate-800/80 bg-slate-950/55 p-3 space-y-1">
          <div className="text-[10px] font-mono uppercase tracking-wider text-cyan-300 font-bold flex items-center gap-1.5">
            <Eye className="w-3.5 h-3.5" /> Scene &amp; Environment
          </div>
          <p className="text-slate-200 leading-relaxed">{dossier.scene_environment}</p>
        </div>

        <div className="rounded-xl border border-slate-800/80 bg-slate-950/55 p-3 space-y-1">
          <div className="text-[10px] font-mono uppercase tracking-wider text-emerald-300 font-bold flex items-center gap-1.5">
            <UserCheck className="w-3.5 h-3.5" /> Person(s) &amp; Appearance
          </div>
          <p className="text-slate-200 leading-relaxed">{dossier.person_details}</p>
        </div>

        <div className="rounded-xl border border-slate-800/80 bg-slate-950/55 p-3 space-y-1">
          <div className="text-[10px] font-mono uppercase tracking-wider text-amber-300 font-bold flex items-center gap-1.5">
            <Package className="w-3.5 h-3.5" /> Objects Inventory
          </div>
          <p className="text-slate-200 leading-relaxed">{dossier.objects_inventory}</p>
        </div>

        <div className="rounded-xl border border-slate-800/80 bg-slate-950/55 p-3 space-y-1">
          <div className="text-[10px] font-mono uppercase tracking-wider text-purple-300 font-bold flex items-center gap-1.5">
            <Sparkles className="w-3.5 h-3.5" /> Behavior &amp; Likely Intent
          </div>
          <p className="text-slate-200 leading-relaxed">{dossier.behavior_and_intent}</p>
        </div>
      </div>

      {/* Real vs Fake & Distraction Reasoning */}
      <div className="rounded-xl border border-slate-800/80 bg-slate-950/60 p-3.5 space-y-2">
        <div>
          <span className="text-[10px] font-mono uppercase tracking-wider text-white font-bold">
            Real Risk vs Fake Alarm Reasoning:{' '}
          </span>
          <span className="text-slate-200 leading-relaxed">{dossier.real_vs_fake_reasoning}</span>
        </div>
        <div>
          <span className="text-[10px] font-mono uppercase tracking-wider text-amber-300 font-bold">
            Distraction / Decoy Assessment:{' '}
          </span>
          <span className="text-slate-200 leading-relaxed">{dossier.distraction_assessment}</span>
        </div>
      </div>

      {/* Evidence For vs Against */}
      <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
        <div className="rounded-xl border border-red-500/30 bg-red-950/20 p-3 space-y-1.5">
          <div className="text-[10px] font-mono uppercase tracking-wider text-red-300 font-bold">
            Evidence Supporting Threat
          </div>
          <ul className="space-y-1 text-slate-200 list-disc list-inside">
            {(dossier.evidence_for_threat || []).map((e, i) => (
              <li key={i}>{e}</li>
            ))}
          </ul>
        </div>
        <div className="rounded-xl border border-emerald-500/30 bg-emerald-950/20 p-3 space-y-1.5">
          <div className="text-[10px] font-mono uppercase tracking-wider text-emerald-300 font-bold">
            Evidence Suggesting Benign / False Alarm
          </div>
          <ul className="space-y-1 text-slate-200 list-disc list-inside">
            {(dossier.evidence_against_threat || []).map((e, i) => (
              <li key={i}>{e}</li>
            ))}
          </ul>
        </div>
      </div>

      {/* Camera Integrity & Actions */}
      <div className="grid grid-cols-1 md:grid-cols-12 gap-3">
        <div className="md:col-span-8 rounded-xl border border-slate-800/80 bg-slate-950/55 p-3 space-y-1.5">
          <div className="text-[10px] font-mono uppercase tracking-wider text-emerald-300 font-bold flex items-center gap-1.5">
            <CheckCircle2 className="w-3.5 h-3.5" /> Recommended Actions
          </div>
          <ol className="space-y-1 text-slate-100 list-decimal list-inside">
            {(dossier.recommended_actions || []).map((act, i) => (
              <li key={i}>{act}</li>
            ))}
          </ol>
          {dossier.watch_next && (
            <div className="pt-1 text-[11px] text-cyan-200">
              <strong>Watch Next:</strong> {dossier.watch_next}
            </div>
          )}
        </div>

        {dossier.camera_integrity && (
          <div className="md:col-span-4 rounded-xl border border-slate-800/80 bg-slate-950/55 p-3 space-y-1">
            <div className="text-[10px] font-mono uppercase tracking-wider text-slate-300 font-bold flex items-center gap-1.5">
              <Camera className="w-3.5 h-3.5 text-cyan-400" /> Optical Integrity
            </div>
            <div className="font-mono text-[11px] text-white font-semibold">
              {dossier.camera_integrity.status}
            </div>
            <div className="font-mono text-[10px] text-slate-400">
              Light: {dossier.camera_integrity.brightness} • Sharpness: {dossier.camera_integrity.blur_score} • Glare: {dossier.camera_integrity.glare_pct}%
            </div>
            <p className="text-[11px] text-slate-300 leading-snug">{dossier.camera_integrity.note}</p>
          </div>
        )}
      </div>
    </div>
  );
}
