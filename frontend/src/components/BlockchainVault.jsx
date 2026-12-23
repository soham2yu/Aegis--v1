import React, { useState } from 'react';
import { AlertTriangle, CheckCircle2, Lock, ShieldCheck, Upload } from 'lucide-react';
import { apiPost, apiUploadForm } from '../api';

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
        res.is_authentic
          ? `Blockchain verified ${evidenceId}: AUTHENTIC`
          : `TAMPER ALERT on ${evidenceId}!`,
        !res.is_authentic
      );
    } catch (err) {
      onToast(`Verification failed: ${err.message}`, true);
    } finally {
      setVerifyingId(null);
    }
  };

  return (
    <div className="space-y-4">
      <div>
        <h2 className="text-sm font-semibold uppercase tracking-wider text-emerald-300 flex items-center gap-2">
          <Lock className="w-4 h-4 text-emerald-400" />
          Hyperledger Fabric Evidence Vault & Tamper Verification
        </h2>
        <p className="text-xs text-slate-400">
          Every incident's MP4 clip, keyframe, and metadata are SHA-256 hashed, Merkle-chained, ECDSA-signed, and anchored on channel{' '}
          <span className="font-mono text-emerald-300">aegis-surveillance-channel</span>.
        </p>
      </div>

      {verifyResult && (
        <div
          className={`rounded-xl border p-4 text-xs space-y-2 ${
            verifyResult.is_authentic
              ? 'border-emerald-500/45 bg-emerald-950/25 text-emerald-100'
              : 'border-red-500/60 bg-red-950/35 text-red-100'
          }`}
        >
          <div className="flex items-center justify-between">
            <div className="flex items-center gap-2 font-semibold text-sm">
              {verifyResult.is_authentic ? (
                <CheckCircle2 className="w-5 h-5 text-emerald-400" />
              ) : (
                <AlertTriangle className="w-5 h-5 text-red-400" />
              )}
              <span>
                {verifyResult.evidence_id} — {verifyResult.message}
              </span>
            </div>
            <span className="font-mono text-[11px]">Block #{verifyResult.block_number}</span>
          </div>
          <div className="grid grid-cols-1 md:grid-cols-2 gap-2 font-mono text-[11px] pt-1">
            <div>Stored Video SHA-256: {verifyResult.stored_video_sha256}</div>
            <div>Computed Video SHA-256: {verifyResult.computed_video_sha256}</div>
            <div>Merkle Root: {verifyResult.merkle_root}</div>
            <div>
              Checks: Video={String(verifyResult.checks.video_sha256_match)} | Frame=
              {String(verifyResult.checks.frame_sha256_match)} | ECDSA=
              {String(verifyResult.checks.ecdsa_signature_valid)} | Chain=
              {String(verifyResult.checks.prev_block_chain_valid)}
            </div>
          </div>
        </div>
      )}

      <div className="rounded-xl border border-slate-800 bg-slate-900/75 overflow-x-auto">
        <table className="w-full text-left text-xs">
          <thead className="border-b border-slate-800 bg-slate-950/70 text-[11px] uppercase tracking-wider text-slate-400">
            <tr>
              <th className="px-4 py-3">Block / Tx</th>
              <th className="px-4 py-3">Evidence / Incident</th>
              <th className="px-4 py-3">Video SHA-256</th>
              <th className="px-4 py-3">Merkle Root</th>
              <th className="px-4 py-3">Status</th>
              <th className="px-4 py-3">Actions</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-slate-800/80">
            {evidenceList.length === 0 ? (
              <tr>
                <td colSpan={6} className="px-4 py-10 text-center text-slate-500">
                  No blockchain evidence blocks anchored yet. Trigger a camera drill to record immutable evidence.
                </td>
              </tr>
            ) : (
              evidenceList.map((ev) => (
                <tr
                  key={ev.evidence_id}
                  className={
                    highlightedId === ev.evidence_id ? 'bg-emerald-950/30' : 'hover:bg-slate-800/35'
                  }
                >
                  <td className="px-4 py-3 font-mono">
                    <div className="text-emerald-300 font-semibold">Block #{ev.block_number}</div>
                    <div className="text-[10px] text-slate-400">{ev.tx_id}</div>
                  </td>
                  <td className="px-4 py-3 font-mono">
                    <div className="text-slate-200 font-semibold">{ev.evidence_id}</div>
                    <div className="text-[11px] text-slate-400">
                      {ev.incident_code} • {ev.camera_code}
                    </div>
                  </td>
                  <td className="px-4 py-3 font-mono text-[11px] text-slate-300">
                    {ev.video_sha256.slice(0, 22)}...
                  </td>
                  <td className="px-4 py-3 font-mono text-[11px] text-cyan-300">
                    {ev.merkle_root.slice(0, 22)}...
                  </td>
                  <td className="px-4 py-3">
                    <span
                      className={`inline-flex items-center gap-1 rounded border px-2 py-0.5 text-[11px] font-mono font-semibold ${
                        ev.tamper_status === 'VERIFIED'
                          ? 'border-emerald-500/40 bg-emerald-500/15 text-emerald-300'
                          : 'border-red-500/50 bg-red-500/20 text-red-300'
                      }`}
                    >
                      <ShieldCheck className="w-3 h-3" /> {ev.tamper_status}
                    </span>
                  </td>
                  <td className="px-4 py-3">
                    <div className="flex items-center gap-2">
                      <button
                        disabled={verifyingId === ev.evidence_id}
                        onClick={() => runVerify(ev.evidence_id, false)}
                        className="rounded border border-emerald-500/40 bg-emerald-500/15 px-2.5 py-1 text-[11px] font-semibold text-emerald-200 hover:bg-emerald-500/25"
                      >
                        Verify Integrity
                      </button>
                      <button
                        disabled={verifyingId === ev.evidence_id}
                        onClick={() => runVerify(ev.evidence_id, true)}
                        className="rounded border border-red-500/40 bg-red-500/15 px-2.5 py-1 text-[11px] font-semibold text-red-200 hover:bg-red-500/25"
                      >
                        Simulate Tamper
                      </button>
                      <label className="cursor-pointer inline-flex items-center gap-1 rounded border border-cyan-500/40 bg-cyan-500/15 px-2.5 py-1 text-[11px] font-semibold text-cyan-200 hover:bg-cyan-500/25">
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
                              onToast(`File verification error: ${err.message}`, true);
                            } finally {
                              setVerifyingId(null);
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
