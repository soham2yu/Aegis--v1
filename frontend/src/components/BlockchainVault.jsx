import React, { useState } from 'react';
import { AlertTriangle, CheckCircle2, Lock, ShieldCheck, Upload, XCircle } from 'lucide-react';
import { apiPost, apiUploadForm } from '../api';
import { formatLocalDateTime } from '../humanize';

function CheckChip({ label, ok }) {
  return (
    <span
      className={`inline-flex items-center gap-1 rounded-md border px-2 py-0.5 text-[10px] font-semibold ${
        ok
          ? 'bg-emerald-500/15 border-emerald-500/35 text-emerald-200'
          : 'bg-red-500/20 border-red-500/45 text-red-200'
      }`}
    >
      {ok ? <CheckCircle2 className="w-3 h-3" /> : <XCircle className="w-3 h-3" />}
      {label}
    </span>
  );
}

export default function BlockchainVault({ evidenceList, highlightedId, onRefresh, onToast }) {
  const [verifyResult, setVerifyResult] = useState(null);
  const [verifyingId, setVerifyingId] = useState(null);

  const runVerify = async (evidenceId, simulateTamper = false) => {
    setVerifyingId(evidenceId);
    try {
      const res = await apiPost('/api/blockchain/verify', {
        evidence_id: evidenceId,
        simulate_tamper: simulateTamper,
      });
      setVerifyResult(res);
      onRefresh();
      onToast(
        res.simulated
          ? `Tamper drill complete for ${evidenceId} (original evidence unchanged).`
          : res.is_authentic
            ? `Verified ${evidenceId}: original and untouched.`
            : `Tamper warning on ${evidenceId}!`,
        !res.is_authentic && !res.simulated
      );
    } catch (err) {
      onToast(`Verification failed: ${err.message}`, true);
    } finally {
      setVerifyingId(null);
    }
  };

  return (
    <div className="space-y-4">
      <div className="tactical-panel rounded-2xl p-4 flex flex-wrap items-center justify-between gap-3">
        <div>
          <h2 className="text-sm font-bold text-emerald-300 flex items-center gap-2">
            <Lock className="w-4 h-4 text-emerald-400" />
            Tamper-Proof Evidence Vault
          </h2>
          <p className="text-xs text-slate-400 mt-0.5">
            Every incident photo and video clip is digitally sealed (SHA-256 + ECDSA signature + hash chain) so edits or deletions are caught immediately.
          </p>
        </div>
        <span className="rounded-full bg-emerald-500/15 border border-emerald-500/35 px-3 py-1 font-mono text-[11px] font-bold text-emerald-200 tabular-nums">
          {evidenceList.length} SEALED
        </span>
      </div>

      {verifyResult && (
        <div
          className={`tactical-panel rounded-2xl border p-4 text-xs space-y-3 ${
            verifyResult.is_authentic
              ? 'border-emerald-500/45 bg-emerald-950/20 text-emerald-100'
              : verifyResult.simulated
                ? 'border-amber-500/50 bg-amber-950/25 text-amber-100'
                : 'border-red-500/60 bg-red-950/35 text-red-100'
          }`}
        >
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex items-center gap-2 font-semibold text-sm">
              {verifyResult.is_authentic ? (
                <CheckCircle2 className="w-5 h-5 text-emerald-400 shrink-0" />
              ) : (
                <AlertTriangle
                  className={`w-5 h-5 shrink-0 ${verifyResult.simulated ? 'text-amber-400' : 'text-red-400'}`}
                />
              )}
              <span>{verifyResult.message}</span>
            </div>
            <span className="rounded-md bg-slate-950/70 border border-slate-800 px-2 py-0.5 font-mono text-[10px] text-slate-300">
              {verifyResult.evidence_id} • Block #{verifyResult.block_number}
            </span>
          </div>

          <div className="flex flex-wrap gap-1.5">
            <CheckChip label="Video File" ok={verifyResult.checks.video_sha256_match} />
            <CheckChip label="Snapshot Frame" ok={verifyResult.checks.frame_sha256_match} />
            <CheckChip label="Merkle Proof" ok={verifyResult.checks.merkle_root_match} />
            <CheckChip label="Digital Signature" ok={verifyResult.checks.ecdsa_signature_valid} />
            <CheckChip label="Block Chain" ok={verifyResult.checks.prev_block_chain_valid} />
          </div>

          <div className="grid grid-cols-1 md:grid-cols-2 gap-2 font-mono text-[10px] text-slate-400 pt-1 border-t border-slate-800/70 break-all">
            <div><span className="text-slate-500">Original Hash:</span> {verifyResult.stored_video_sha256}</div>
            <div><span className="text-slate-500">Checked Hash:</span> {verifyResult.computed_video_sha256}</div>
          </div>
        </div>
      )}

      <div className="tactical-panel rounded-2xl overflow-x-auto">
        <table className="w-full text-left text-xs">
          <thead className="border-b border-slate-800 bg-slate-950/70 text-[10px] font-mono uppercase tracking-wider text-slate-400">
            <tr>
              <th className="px-4 py-3">Block</th>
              <th className="px-4 py-3">Evidence / Camera</th>
              <th className="px-4 py-3">Sealed Time</th>
              <th className="px-4 py-3">Fingerprint (SHA-256)</th>
              <th className="px-4 py-3">Status</th>
              <th className="px-4 py-3">Actions</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-slate-800/70">
            {evidenceList.length === 0 ? (
              <tr>
                <td colSpan={6} className="px-4 py-12 text-center text-slate-500">
                  No sealed evidence yet. Whenever an incident occurs, its photo and video clip are automatically locked here.
                </td>
              </tr>
            ) : (
              evidenceList.map((ev) => (
                <tr
                  key={ev.evidence_id}
                  className={
                    highlightedId === ev.evidence_id ? 'bg-emerald-950/30' : 'hover:bg-slate-800/35 transition'
                  }
                >
                  <td className="px-4 py-3 font-mono">
                    <div className="text-emerald-300 font-semibold">#{ev.block_number}</div>
                    <div className="text-[10px] text-slate-500">{ev.tx_id.slice(0, 18)}…</div>
                  </td>
                  <td className="px-4 py-3">
                    <div className="font-mono text-slate-200 font-semibold">{ev.evidence_id}</div>
                    <div className="text-[11px] text-slate-400">
                      {ev.incident_code} • {ev.camera_code}
                    </div>
                  </td>
                  <td className="px-4 py-3 text-[11px] text-slate-300 tabular-nums">
                    {formatLocalDateTime(ev.anchored_at)}
                  </td>
                  <td className="px-4 py-3 font-mono text-[11px] text-cyan-300/90" title={ev.video_sha256}>
                    {ev.video_sha256.slice(0, 16)}…
                  </td>
                  <td className="px-4 py-3">
                    <span
                      className={`inline-flex items-center gap-1 rounded-md border px-2 py-0.5 text-[10px] font-semibold ${
                        ev.tamper_status === 'VERIFIED'
                          ? 'border-emerald-500/40 bg-emerald-500/15 text-emerald-300'
                          : 'border-red-500/50 bg-red-500/20 text-red-300'
                      }`}
                    >
                      <ShieldCheck className="w-3 h-3" />
                      {ev.tamper_status === 'VERIFIED' ? 'Authentic' : 'Tampered'}
                    </span>
                  </td>
                  <td className="px-4 py-3">
                    <div className="flex flex-wrap items-center gap-1.5">
                      <button
                        disabled={verifyingId === ev.evidence_id}
                        onClick={() => runVerify(ev.evidence_id, false)}
                        className="rounded-lg border border-emerald-500/40 bg-emerald-500/15 px-2.5 py-1 text-[11px] font-semibold text-emerald-200 hover:bg-emerald-500/25 disabled:opacity-50 transition"
                      >
                        Verify
                      </button>
                      <button
                        disabled={verifyingId === ev.evidence_id}
                        onClick={() => runVerify(ev.evidence_id, true)}
                        className="rounded-lg border border-amber-500/40 bg-amber-500/15 px-2.5 py-1 text-[11px] font-semibold text-amber-200 hover:bg-amber-500/25 disabled:opacity-50 transition"
                      >
                        Test Tamper
                      </button>
                      <label className="cursor-pointer inline-flex items-center gap-1 rounded-lg border border-cyan-500/40 bg-cyan-500/15 px-2.5 py-1 text-[11px] font-semibold text-cyan-200 hover:bg-cyan-500/25 transition">
                        <Upload className="w-3 h-3" /> Check File
                        <input
                          type="file"
                          className="hidden"
                          onChange={async (e) => {
                            const f = e.target.files?.[0];
                            if (!f) return;
                            setVerifyingId(ev.evidence_id);
                            try {
                              const fd = new FormData();
                              fd.append('evidence_id', ev.evidence_id);
                              fd.append('file', f);
                              const res = await apiUploadForm('/api/blockchain/verify-upload', fd);
                              setVerifyResult(res);
                              onRefresh();
                            } catch (err) {
                              onToast(`File check error: ${err.message}`, true);
                            } finally {
                              setVerifyingId(null);
                              e.target.value = '';
                            }
                          }}
                        />
                      </label>
                    </div>
                  </td>
                </tr>
              ))
            )}
          </tbody>
        </table>
      </div>
    </div>
  );
}
