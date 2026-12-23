import React from 'react';
import { ArrowRight, GitMerge, Radar } from 'lucide-react';

export default function CrossCameraTracker({ telemetry }) {
  const cameras = telemetry?.cameras || {};
  const transits = telemetry?.recent_transits || [];

  return (
    <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
      <div className="rounded-xl border border-slate-800 bg-slate-900/75 p-4 space-y-3">
        <div className="flex items-center justify-between">
          <h3 className="text-xs font-semibold uppercase tracking-wider text-cyan-300 flex items-center gap-2">
            <Radar className="w-4 h-4" />
            Active DeepSORT Global Identities
          </h3>
          <span className="font-mono text-xs text-slate-400">
            {telemetry?.total_active_tracks || 0} Active Targets
          </span>
        </div>

        <div className="space-y-2.5">
          {Object.entries(cameras).map(([code, data]) => (
            <div key={code} className="rounded-lg border border-slate-800 bg-slate-950/60 p-3">
              <div className="flex items-center justify-between text-xs mb-2">
                <span className="font-mono font-semibold text-emerald-300">{code}</span>
                <span className="font-mono text-[11px] text-slate-400">
                  {data.active_track_count} tracks • {data.current_fps} FPS
                </span>
              </div>
              {data.active_tracks?.length > 0 ? (
                <div className="flex flex-wrap gap-1.5">
                  {data.active_tracks.map((t) => (
                    <span
                      key={`${code}-${t.local_track_id}`}
                      className="rounded border border-slate-700 bg-slate-900 px-2 py-1 text-[11px] font-mono text-slate-200"
                    >
                      {t.global_track_id} • {t.object_class} • {t.dwell_seconds}s
                      {t.cameras_visited?.length > 1 && (
                        <span className="ml-1 text-cyan-300">[{t.cameras_visited.join('→')}]</span>
                      )}
                    </span>
                  ))}
                </div>
              ) : (
                <div className="text-[11px] text-slate-500">No active targets in view.</div>
              )}
            </div>
          ))}
        </div>
      </div>

      <div className="rounded-xl border border-slate-800 bg-slate-900/75 p-4 space-y-3">
        <h3 className="text-xs font-semibold uppercase tracking-wider text-emerald-300 flex items-center gap-2">
          <GitMerge className="w-4 h-4" />
          Cross-Camera Re-Identification Handoffs
        </h3>
        {transits.length === 0 ? (
          <div className="py-10 text-center text-xs text-slate-500">
            No cross-camera handoffs recorded yet. Trigger "Cross-Cam Transit" on any camera to observe Re-ID tracking across CAM-01 → CAM-02 → CAM-03.
          </div>
        ) : (
          <div className="space-y-2 max-h-[420px] overflow-y-auto">
            {transits.map((tr, idx) => (
              <div
                key={`${tr.global_track_id}-${idx}`}
                className="flex items-center justify-between rounded-lg border border-slate-800 bg-slate-950/60 px-3 py-2.5 text-xs"
              >
                <div className="flex items-center gap-2 font-mono">
                  <span className="rounded bg-cyan-500/20 border border-cyan-500/40 px-2 py-0.5 text-cyan-200 font-semibold">
                    {tr.global_track_id}
                  </span>
                  <span className="text-slate-300">{tr.from_camera}</span>
                  <ArrowRight className="w-3.5 h-3.5 text-emerald-400" />
                  <span className="text-emerald-300 font-semibold">{tr.to_camera}</span>
                </div>
                <div className="font-mono text-[11px] text-slate-400">
                  {tr.similarity ? `sim ${(tr.similarity * 100).toFixed(1)}%` : tr.object_class}
                </div>
              </div>
            ))}
          </div>
        )}
      </div>
    </div>
  );
}
