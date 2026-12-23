import React from 'react';
import { ArrowRight, Compass, GitMerge, Radar, Timer, User } from 'lucide-react';

export default function CrossCameraTracker({ telemetry }) {
  const cameras = telemetry?.cameras || {};
  const transits = telemetry?.recent_transits || [];

  return (
    <div className="grid grid-cols-1 xl:grid-cols-12 gap-5">
      <div className="xl:col-span-7 tactical-panel rounded-2xl p-5 space-y-4">
        <div className="flex items-center justify-between gap-2">
          <div>
            <h3 className="text-xs font-bold uppercase tracking-wider text-cyan-300 flex items-center gap-2">
              <Radar className="w-4 h-4" />
              Active Global Identities (DeepSORT + Re-ID)
            </h3>
            <p className="text-[11px] text-slate-400 mt-0.5">
              Persistent tracking across cameras using 204-dim LAB + HSV + edge-orientation descriptors.
            </p>
          </div>
          <span className="rounded-full bg-cyan-500/15 border border-cyan-500/35 px-3 py-1 font-mono text-[11px] font-bold text-cyan-200 tabular-nums">
            {telemetry?.total_active_tracks || 0} ACTIVE
          </span>
        </div>

        <div className="space-y-3">
          {Object.keys(cameras).length === 0 ? (
            <div className="py-12 text-center text-xs text-slate-500">
              No cameras streaming telemetry yet.
            </div>
          ) : (
            Object.entries(cameras).map(([code, data]) => (
              <div key={code} className="surface-card rounded-xl p-4 space-y-3">
                <div className="flex items-center justify-between gap-2">
                  <div className="flex items-center gap-2">
                    <span
                      className={`w-2 h-2 rounded-full ${
                        data.status === 'ONLINE' ? 'bg-emerald-400 animate-pulse' : 'bg-amber-400'
                      }`}
                    />
                    <span className="font-mono text-xs font-bold text-white">{code}</span>
                    <span className="text-[10px] font-mono text-slate-400 uppercase">{data.status}</span>
                  </div>
                  <div className="font-mono text-[11px] text-slate-400 tabular-nums">
                    <strong className="text-emerald-300">{data.active_track_count}</strong> tracks •{' '}
                    {Number(data.current_fps || 0).toFixed(1)} FPS
                  </div>
                </div>

                {data.active_tracks?.length > 0 ? (
                  <div className="grid grid-cols-1 sm:grid-cols-2 gap-2.5">
                    {data.active_tracks.map((t) => (
                      <div
                        key={`${code}-${t.local_track_id}`}
                        className="rounded-xl border border-slate-800 bg-slate-950/70 p-3 space-y-2"
                      >
                        <div className="flex items-center justify-between gap-2">
                          <span className="inline-flex items-center gap-1.5 font-mono text-xs font-bold text-white">
                            <User className="w-3.5 h-3.5 text-cyan-400" />
                            {t.global_track_id}
                          </span>
                          <span className="rounded-md bg-slate-800 px-2 py-0.5 font-mono text-[10px] text-emerald-300 font-semibold">
                            {t.behavior_label || t.object_class.toUpperCase()}
                          </span>
                        </div>

                        <div className="h-1.5 rounded-full bg-slate-800 overflow-hidden">
                          <div
                            className="h-full bg-gradient-to-r from-cyan-500 to-emerald-400 rounded-full"
                            style={{ width: `${Math.min(100, Math.round((t.confidence || 0) * 100))}%` }}
                          />
                        </div>

                        <div className="flex items-center justify-between text-[10px] font-mono text-slate-400 tabular-nums">
                          <span className="inline-flex items-center gap-1">
                            <Compass className="w-3 h-3 text-cyan-400" />
                            {(t.movement_dir || 'STATIONARY').replace('MOVING_', '')}
                          </span>
                          <span className="inline-flex items-center gap-1">
                            <Timer className="w-3 h-3 text-emerald-400" />
                            {t.dwell_seconds}s
                          </span>
                          <span className="text-slate-300">{Math.round((t.confidence || 0) * 100)}%</span>
                        </div>

                        {t.cameras_visited?.length > 1 && (
                          <div className="flex flex-wrap items-center gap-1 pt-1 border-t border-slate-800/70 text-[10px] font-mono text-cyan-300">
                            {t.cameras_visited.map((camId, i) => (
                              <React.Fragment key={camId}>
                                {i > 0 && <ArrowRight className="w-2.5 h-2.5 text-emerald-400" />}
                                <span>{camId}</span>
                              </React.Fragment>
                            ))}
                          </div>
                        )}
                      </div>
                    ))}
                  </div>
                ) : (
                  <div className="text-[11px] text-slate-500 py-2">Area clear — no active targets in view.</div>
                )}
              </div>
            ))
          )}
        </div>
      </div>

      <div className="xl:col-span-5 tactical-panel rounded-2xl p-5 space-y-4">
        <div>
          <h3 className="text-xs font-bold uppercase tracking-wider text-emerald-300 flex items-center gap-2">
            <GitMerge className="w-4 h-4" />
            Cross-Camera Re-ID Handoffs
          </h3>
          <p className="text-[11px] text-slate-400 mt-0.5">
            Automatic identity matches when a person or vehicle transitions between cameras.
          </p>
        </div>

        {transits.length === 0 ? (
          <div className="py-12 px-4 text-center space-y-2 rounded-xl border border-dashed border-slate-800">
            <GitMerge className="w-8 h-8 text-slate-600 mx-auto" />
            <div className="text-xs font-semibold text-slate-300">No handoffs yet</div>
            <p className="text-[11px] text-slate-500 max-w-xs mx-auto leading-relaxed">
              Connect a second camera (DroidCam / RTSP CCTV / video) to watch identities track automatically across feeds.
            </p>
          </div>
        ) : (
          <div className="space-y-2.5 max-h-[520px] overflow-y-auto pr-1">
            {transits.map((tr, idx) => {
              const simPct = tr.similarity ? Math.round(tr.similarity * 100) : null;
              return (
                <div
                  key={`${tr.global_track_id}-${idx}`}
                  className="surface-card rounded-xl p-3.5 space-y-2"
                >
                  <div className="flex items-center justify-between gap-2">
                    <span className="rounded-md bg-cyan-500/15 border border-cyan-500/40 px-2 py-0.5 font-mono text-[11px] text-cyan-200 font-bold">
                      {tr.global_track_id}
                    </span>
                    <span className="text-[10px] font-mono text-slate-400">
                      {tr.timestamp ? new Date(tr.timestamp * 1000).toLocaleTimeString() : tr.object_class}
                    </span>
                  </div>

                  <div className="flex items-center gap-2 font-mono text-xs">
                    <span className="rounded-md bg-slate-900 border border-slate-800 px-2.5 py-1 text-slate-300">
                      {tr.from_camera}
                    </span>
                    <ArrowRight className="w-4 h-4 text-emerald-400 shrink-0" />
                    <span className="rounded-md bg-emerald-500/15 border border-emerald-500/40 px-2.5 py-1 text-emerald-300 font-bold">
                      {tr.to_camera}
                    </span>
                  </div>

                  {simPct != null && (
                    <div className="space-y-1">
                      <div className="flex justify-between text-[10px] font-mono">
                        <span className="text-slate-400">Visual Match Similarity</span>
                        <span className="text-emerald-300 font-bold tabular-nums">{simPct}%</span>
                      </div>
                      <div className="h-1.5 rounded-full bg-slate-800 overflow-hidden">
                        <div
                          className="h-full bg-gradient-to-r from-emerald-500 to-cyan-400 rounded-full"
                          style={{ width: `${Math.min(100, simPct)}%` }}
                        />
                      </div>
                    </div>
                  )}
                </div>
              );
            })}
          </div>
        )}
      </div>
    </div>
  );
}
