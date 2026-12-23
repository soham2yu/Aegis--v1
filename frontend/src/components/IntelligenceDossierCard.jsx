import React, { useState } from 'react';
import {
  Activity,
  AlertTriangle,
  Camera,
  CheckCircle2,
  Eye,
  HelpCircle,
  Link2,
  Package,
  Scale,
  ShieldAlert,
  ShieldCheck,
  Sparkles,
  UserCheck,
} from 'lucide-react';

export const VERDICT_META = {
  REAL_RISK: {
    label: 'REAL RISK',
    cls: 'border-red-500/55 bg-red-950/30 text-red-100',
    badge: 'bg-red-500/20 border-red-500/55 text-red-200',
    Icon: ShieldAlert,
  },
  DISTRACTION_SUSPECTED: {
    label: 'POSSIBLE DISTRACTION',
    cls: 'border-amber-500/55 bg-amber-950/25 text-amber-100',
    badge: 'bg-amber-500/20 border-amber-500/55 text-amber-200',
    Icon: AlertTriangle,
  },
  FAKE_OR_BENIGN: {
    label: 'LIKELY BENIGN',
    cls: 'border-emerald-500/45 bg-emerald-950/25 text-emerald-100',
    badge: 'bg-emerald-500/20 border-emerald-500/45 text-emerald-200',
    Icon: ShieldCheck,
  },
  NEEDS_VERIFICATION: {
    label: 'NEEDS VERIFICATION',
    cls: 'border-cyan-500/45 bg-cyan-950/25 text-cyan-100',
    badge: 'bg-cyan-500/20 border-cyan-500/45 text-cyan-200',
    Icon: HelpCircle,
  },
};

function ScoreBar({ label, value, colorClass }) {
  const pct = Math.max(0, Math.min(100, Number(value || 0)));
  return (
    <div className="space-y-1.5">
      <div className="flex justify-between text-[11px]">
        <span className="text-slate-300 font-medium">{label}</span>
        <span className="font-mono font-bold text-white tabular-nums">{pct}%</span>
      </div>
      <div className="h-2 rounded-full bg-slate-800/90 overflow-hidden">
        <div
          className={`h-full rounded-full transition-all duration-300 ${colorClass}`}
          style={{ width: `${pct}%` }}
        />
      </div>
    </div>
  );
}

function MiniMetric({ label, value, max = 100, unit = '' }) {
  const pct = Math.max(0, Math.min(100, (Number(value || 0) / max) * 100));
  return (
    <div className="space-y-0.5">
      <div className="flex justify-between text-[10px] font-mono">
        <span className="text-slate-400">{label}</span>
        <span className="text-slate-200 tabular-nums">{value}{unit}</span>
      </div>
      <div className="h-1 rounded-full bg-slate-800 overflow-hidden">
        <div className="h-full bg-cyan-400/80 rounded-full" style={{ width: `${pct}%` }} />
      </div>
    </div>
  );
}

export default function IntelligenceDossierCard({ dossier, modelUsed, compact = false }) {
  const [section, setSection] = useState('overview');
  if (!dossier) return null;

  const meta = VERDICT_META[dossier.verdict] || VERDICT_META.NEEDS_VERIFICATION;
  const Icon = meta.Icon;
  const threatChains = dossier.threat_chains || [];
  const anomalyScore = Number(dossier.scene_anomaly_score || 0);

  return (
    <div className={`rounded-2xl border p-4 space-y-4 text-xs ${meta.cls}`}>
      {/* Tier 1: Executive Verdict Header */}
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="space-y-1.5 min-w-0">
          <div className="flex flex-wrap items-center gap-2">
            <span className={`inline-flex items-center gap-1.5 rounded-lg border px-2.5 py-0.5 text-[11px] font-mono font-bold ${meta.badge}`}>
              <Icon className="w-3.5 h-3.5" />
              {meta.label}
            </span>
            {dossier.confidence_pct != null && (
              <span className="rounded-lg bg-slate-950/60 border border-slate-800 px-2 py-0.5 font-mono text-[10px] text-slate-300 tabular-nums">
                Confidence {dossier.confidence_pct}%
              </span>
            )}
            {anomalyScore > 0 && (
              <span
                className={`inline-flex items-center gap-1 rounded-lg border px-2 py-0.5 font-mono text-[10px] tabular-nums ${
                  anomalyScore >= 45
                    ? 'bg-red-500/20 border-red-500/45 text-red-200'
                    : 'bg-amber-500/15 border-amber-500/40 text-amber-200'
                }`}
              >
                <Activity className="w-3 h-3" />
                Baseline Anomaly {anomalyScore}/100
              </span>
            )}
          </div>
          <h4 className="text-sm font-bold text-white leading-snug">{dossier.headline}</h4>
        </div>

        {modelUsed && (
          <span className="rounded-lg border border-slate-700/80 bg-slate-950/70 px-2.5 py-1 text-[10px] font-mono text-cyan-300 shrink-0">
            {modelUsed}
          </span>
        )}
      </div>

      {/* Attack-Chain Correlation Banner (when multi-stage patterns fire) */}
      {threatChains.length > 0 && (
        <div className="rounded-xl border border-red-500/50 bg-red-950/45 p-3 space-y-1.5">
          <div className="text-[10px] font-mono uppercase tracking-wider text-red-300 font-bold flex items-center gap-1.5">
            <Link2 className="w-3.5 h-3.5" /> Multi-Stage Attack Chain Detected ({threatChains.length})
          </div>
          {threatChains.map((ch, idx) => (
            <div key={idx} className="text-[11px] text-red-100 leading-snug">
              <strong className="font-mono text-red-300">{ch.chain_type.replace(/_/g, ' ')}</strong>{' '}
              ({ch.confidence}%): {ch.summary}
            </div>
          ))}
        </div>
      )}

      {/* 3-Way Probability Strip */}
      <div className="grid grid-cols-1 sm:grid-cols-3 gap-4 rounded-xl border border-slate-800/80 bg-slate-950/60 p-3.5">
        <ScoreBar label="Real Security Risk" value={dossier.real_risk_score} colorClass="bg-gradient-to-r from-amber-500 to-red-500" />
        <ScoreBar label="Fake / Benign Alarm" value={dossier.false_alarm_pct} colorClass="bg-gradient-to-r from-cyan-500 to-emerald-400" />
        <ScoreBar label="Distraction / Decoy" value={dossier.distraction_pct} colorClass="bg-gradient-to-r from-yellow-400 to-orange-500" />
      </div>

      {/* Tier 2: Recommended Actions + Optical Health */}
      <div className="grid grid-cols-1 md:grid-cols-12 gap-3">
        <div className="md:col-span-8 rounded-xl border border-emerald-500/25 bg-slate-950/60 p-3.5 space-y-2">
          <div className="text-[10px] font-mono uppercase tracking-wider text-emerald-300 font-bold flex items-center gap-1.5">
            <CheckCircle2 className="w-3.5 h-3.5" /> Recommended Operator Actions
          </div>
          <ol className="space-y-1.5 text-slate-100">
            {(dossier.recommended_actions || []).map((act, i) => (
              <li key={i} className="flex items-start gap-2.5 leading-snug">
                <span className="w-5 h-5 rounded-md bg-emerald-500/15 border border-emerald-500/35 text-emerald-300 font-mono text-[10px] font-bold flex items-center justify-center shrink-0 mt-0.5">
                  {i + 1}
                </span>
                <span>{act}</span>
              </li>
            ))}
          </ol>
          {dossier.watch_next && (
            <div className="mt-2 pt-2 border-t border-slate-800/80 text-[11px] text-cyan-200 leading-snug">
              <strong className="uppercase font-mono text-[10px] tracking-wider text-cyan-400 mr-1.5">
                Watch Next:
              </strong>
              {dossier.watch_next}
            </div>
          )}
        </div>

        {dossier.camera_integrity && (
          <div className="md:col-span-4 rounded-xl border border-slate-800/80 bg-slate-950/60 p-3.5 space-y-2">
            <div className="flex items-center justify-between">
              <span className="text-[10px] font-mono uppercase tracking-wider text-slate-300 font-bold flex items-center gap-1.5">
                <Camera className="w-3.5 h-3.5 text-cyan-400" /> Optics
              </span>
              <span
                className={`rounded px-1.5 py-0.5 font-mono text-[10px] font-bold ${
                  dossier.camera_integrity.status === 'CLEAR'
                    ? 'bg-emerald-500/15 text-emerald-300'
                    : 'bg-amber-500/20 text-amber-200'
                }`}
              >
                {dossier.camera_integrity.status}
              </span>
            </div>
            <div className="space-y-1.5 pt-0.5">
              <MiniMetric label="Brightness" value={dossier.camera_integrity.brightness} max={255} />
              <MiniMetric label="Sharpness" value={dossier.camera_integrity.blur_score} max={300} />
              <MiniMetric label="Glare" value={dossier.camera_integrity.glare_pct} max={100} unit="%" />
            </div>
            <p className="text-[11px] text-slate-400 leading-snug pt-0.5">{dossier.camera_integrity.note}</p>
          </div>
        )}
      </div>

      {/* Tier 3: Tabbed Deep Evidence Drawer (eliminates wall-of-boxes scrolling) */}
      <div className="rounded-xl border border-slate-800/80 bg-slate-950/50 overflow-hidden">
        <div className="flex items-center gap-1 border-b border-slate-800/80 px-2.5 py-1.5 bg-slate-950/70 overflow-x-auto">
          {[
            { id: 'overview', label: 'Scene & Entities', Icon: Eye },
            { id: 'evidence', label: 'Evidence (For vs Against)', Icon: Scale },
            { id: 'reasoning', label: 'AI Reasoning', Icon: Sparkles },
          ].map((tab) => {
            const TabIcon = tab.Icon;
            const active = section === tab.id;
            return (
              <button
                key={tab.id}
                type="button"
                onClick={() => setSection(tab.id)}
                className={`inline-flex items-center gap-1.5 rounded-lg px-2.5 py-1 text-[11px] font-semibold whitespace-nowrap transition ${
                  active
                    ? 'bg-slate-800 text-white border border-slate-700'
                    : 'text-slate-400 hover:text-slate-200 border border-transparent'
                }`}
              >
                <TabIcon className="w-3 h-3" />
                {tab.label}
              </button>
            );
          })}
        </div>

        <div className="p-3.5">
          {section === 'overview' && (
            <div className={`grid gap-3 ${compact ? 'grid-cols-1' : 'grid-cols-1 md:grid-cols-2'}`}>
              <div className="space-y-1">
                <div className="text-[10px] font-mono uppercase tracking-wider text-cyan-300 font-bold flex items-center gap-1.5">
                  <Eye className="w-3.5 h-3.5" /> Scene &amp; Environment
                </div>
                <p className="text-slate-200 leading-relaxed">{dossier.scene_environment}</p>
              </div>

              <div className="space-y-1">
                <div className="text-[10px] font-mono uppercase tracking-wider text-emerald-300 font-bold flex items-center gap-1.5">
                  <UserCheck className="w-3.5 h-3.5" /> Person(s) &amp; Posture
                </div>
                <p className="text-slate-200 leading-relaxed">{dossier.person_details}</p>
              </div>

              <div className="space-y-1">
                <div className="text-[10px] font-mono uppercase tracking-wider text-amber-300 font-bold flex items-center gap-1.5">
                  <Package className="w-3.5 h-3.5" /> Objects Inventory
                </div>
                <p className="text-slate-200 leading-relaxed">{dossier.objects_inventory}</p>
              </div>

              <div className="space-y-1">
                <div className="text-[10px] font-mono uppercase tracking-wider text-purple-300 font-bold flex items-center gap-1.5">
                  <Sparkles className="w-3.5 h-3.5" /> Behavior &amp; Likely Intent
                </div>
                <p className="text-slate-200 leading-relaxed">{dossier.behavior_and_intent}</p>
              </div>
            </div>
          )}

          {section === 'evidence' && (
            <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
              <div className="rounded-xl border border-red-500/25 bg-red-950/20 p-3 space-y-1.5">
                <div className="text-[10px] font-mono uppercase tracking-wider text-red-300 font-bold">
                  Supporting Threat ({(dossier.evidence_for_threat || []).length})
                </div>
                <ul className="space-y-1 text-slate-200 list-disc list-inside leading-snug">
                  {(dossier.evidence_for_threat || []).map((e, i) => (
                    <li key={i}>{e}</li>
                  ))}
                </ul>
              </div>
              <div className="rounded-xl border border-emerald-500/25 bg-emerald-950/20 p-3 space-y-1.5">
                <div className="text-[10px] font-mono uppercase tracking-wider text-emerald-300 font-bold">
                  Suggesting Benign ({(dossier.evidence_against_threat || []).length})
                </div>
                <ul className="space-y-1 text-slate-200 list-disc list-inside leading-snug">
                  {(dossier.evidence_against_threat || []).map((e, i) => (
                    <li key={i}>{e}</li>
                  ))}
                </ul>
              </div>
            </div>
          )}

          {section === 'reasoning' && (
            <div className="space-y-2.5 text-slate-200 leading-relaxed">
              <div>
                <div className="text-[10px] font-mono uppercase tracking-wider text-white font-bold mb-0.5">
                  Real Risk vs Fake Alarm Analysis
                </div>
                <p>{dossier.real_vs_fake_reasoning}</p>
              </div>
              <div className="pt-2 border-t border-slate-800/80">
                <div className="text-[10px] font-mono uppercase tracking-wider text-amber-300 font-bold mb-0.5">
                  Distraction / Decoy Assessment
                </div>
                <p>{dossier.distraction_assessment}</p>
              </div>
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
