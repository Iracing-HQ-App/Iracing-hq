import React, { useEffect } from 'react'
import DriverAvatar from './DriverAvatar.jsx'

const TIER_COLORS = {
  R: 'bg-slate-600 text-white',
  D: 'bg-amber-600 text-white',
  C: 'bg-emerald-600 text-white',
  B: 'bg-blue-600 text-white',
  A: 'bg-purple-600 text-white',
  S: 'bg-rose-600 text-white',
}

export default function DriverProfileModal({
  profile = null,
  fallbackDriver = null,
  loading = false,
  onClose,
}) {
  useEffect(() => {
    if (!profile && !fallbackDriver && !loading) return
    const onKey = (e) => {
      if (e.key === 'Escape') onClose?.()
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [profile, fallbackDriver, loading, onClose])

  if (!profile && !fallbackDriver && !loading) return null

  return (
    <div
      className="fixed inset-0 z-50 bg-black/60 flex items-center justify-center p-4"
      onClick={(e) => {
        if (e.target === e.currentTarget) onClose?.()
      }}
    >
      <div className="panel max-w-2xl w-full max-h-[85vh] overflow-y-auto space-y-4">
        {loading ? (
          <div className="flex items-center justify-between">
            <div className="text-sm text-[var(--muted)]">Loading driver profile...</div>
            <button type="button" className="btn ghost small" onClick={onClose}>
              Close
            </button>
          </div>
        ) : profile ? (
          <>
            <div className="flex items-start justify-between gap-3">
              <div className="flex items-center gap-4">
                <DriverAvatar name={profile.driver.full_name} size="lg" />
                <div>
                  <div className="flex items-center gap-2 mb-1 flex-wrap">
                    <span
                      className={`mono text-xs font-bold px-2 py-0.5 rounded ${
                        TIER_COLORS[profile.driver.current_tier] || 'bg-slate-600 text-white'
                      }`}
                    >
                      CLASS {profile.driver.current_tier}
                    </span>
                    <span className="mono text-xs text-[var(--muted)]">
                      {profile.driver.nationality} · Age {profile.driver.age} · #{profile.driver.car_number}
                      {profile.driver.driving_style ? ` · ${profile.driver.driving_style}` : ''}
                      {profile.driver.status === 'retired'
                        ? ` · Retired (${profile.driver.retired_year})`
                        : ''}
                    </span>
                  </div>
                  <h3 className="text-3xl font-bold m-0">{profile.driver.full_name}</h3>
                  <div className="text-sm text-[var(--muted)]">
                    Current Series: <b>{profile.driver.assigned_series_name}</b>
                  </div>
                </div>
              </div>
              <button type="button" className="btn ghost small" onClick={onClose}>
                Close
              </button>
            </div>

            {/* Career Stats Strip */}
            <div className="grid grid-cols-3 sm:grid-cols-6 gap-2 text-center">
              {[
                ['Skill', Math.round(profile.driver.skill)],
                ['Potential', Math.round(profile.driver.potential)],
                ['Starts', profile.driver.career_starts],
                ['Wins', profile.driver.career_wins],
                ['Podiums', profile.driver.career_podiums],
                ['Titles', profile.driver.career_titles],
              ].map(([lbl, val]) => (
                <div
                  key={lbl}
                  className="p-2 rounded-lg bg-[var(--panel2)] border border-[var(--line)]"
                >
                  <div className="mono text-[10px] uppercase text-[var(--faint)]">{lbl}</div>
                  <div className="cond text-xl font-bold">{val}</div>
                </div>
              ))}
            </div>

            {/* Head-to-Head vs Player */}
            {profile.head_to_head?.races_together > 0 && (
              <div className="p-3 rounded-lg bg-[var(--panel2)] border border-[var(--line)] flex items-center justify-between text-sm flex-wrap gap-2">
                <b>Head-to-Head vs You</b>
                <span className="mono">
                  {profile.head_to_head.races_together} races · You ahead{' '}
                  <b className="text-[var(--green)]">{profile.head_to_head.player_ahead}</b> —{' '}
                  {profile.driver.full_name} ahead{' '}
                  <b className="text-[var(--red)]">{profile.head_to_head.driver_ahead}</b>
                </span>
              </div>
            )}

            {/* Season-by-Season History */}
            <div>
              <h4 className="cond text-lg font-bold mb-2">Career History</h4>
              {!profile.history || profile.history.length === 0 ? (
                <div className="text-xs text-[var(--muted)]">
                  Debut season ({profile.driver.debut_year}) in progress — completed season records appear here after Advance Year.
                </div>
              ) : (
                <table className="results">
                  <thead>
                    <tr>
                      <th>Year</th>
                      <th>Series &amp; Team</th>
                      <th>Class</th>
                      <th className="num">Pos</th>
                      <th className="num">Wins</th>
                      <th className="num">Pods</th>
                      <th className="num">Pts</th>
                    </tr>
                  </thead>
                  <tbody>
                    {profile.history.map((h) => (
                      <tr key={h.id}>
                        <td className="mono">{h.season_year}</td>
                        <td>
                          <span className="font-medium">{h.series_name}</span>
                          {h.team_name && (
                            <span className="text-xs text-[var(--muted)]"> · {h.team_name}</span>
                          )}
                          {h.is_historical && (
                            <span className="tag ml-1.5 text-[9px]">Archive</span>
                          )}
                        </td>
                        <td className="mono">{h.license_tier}</td>
                        <td className="num mono font-bold">
                          {h.final_position ? `P${h.final_position}` : '—'}
                          {h.final_position === 1 ? ' 🏆' : ''}
                        </td>
                        <td className="num mono">{h.wins}</td>
                        <td className="num mono">{h.podiums}</td>
                        <td className="num mono">{h.points}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              )}
            </div>
          </>
        ) : (
          /* Fallback for custom AI roster drivers (non-career or not in world pool) */
          <>
            <div className="flex items-start justify-between gap-3">
              <div className="flex items-center gap-4">
                <DriverAvatar name={fallbackDriver.driver_name} size="lg" />
                <div>
                  <div className="mono text-xs text-[var(--muted)] mb-1">
                    #{fallbackDriver.car_number || '—'} · {fallbackDriver.class_name || 'AI Driver'}
                    {fallbackDriver.roster_stats?.age ? ` · Age ${fallbackDriver.roster_stats.age}` : ''}
                  </div>
                  <h3 className="text-3xl font-bold m-0">{fallbackDriver.driver_name}</h3>
                </div>
              </div>
              <button type="button" className="btn ghost small" onClick={onClose}>
                Close
              </button>
            </div>

            {fallbackDriver.roster_stats && (
              <div className="grid grid-cols-2 sm:grid-cols-4 gap-2 text-center">
                {[
                  ['Skill', fallbackDriver.roster_stats.skill ?? '—'],
                  ['Aggression', fallbackDriver.roster_stats.aggression ?? '—'],
                  ['Optimism', fallbackDriver.roster_stats.optimism ?? '—'],
                  ['Smoothness', fallbackDriver.roster_stats.smoothness ?? '—'],
                ].map(([lbl, val]) => (
                  <div
                    key={lbl}
                    className="p-2 rounded-lg bg-[var(--panel2)] border border-[var(--line)]"
                  >
                    <div className="mono text-[10px] uppercase text-[var(--faint)]">{lbl}</div>
                    <div className="cond text-xl font-bold">{val}</div>
                  </div>
                ))}
              </div>
            )}

            <div className="grid grid-cols-3 sm:grid-cols-5 gap-2 text-center">
              {[
                ['Pos', fallbackDriver.position ? `P${fallbackDriver.position}` : '—'],
                ['Points', fallbackDriver.points ?? 0],
                ['Wins', fallbackDriver.wins ?? 0],
                ['Podiums', fallbackDriver.podiums ?? 0],
                ['Poles', fallbackDriver.poles ?? 0],
              ].map(([lbl, val]) => (
                <div
                  key={lbl}
                  className="p-2 rounded-lg bg-[var(--panel2)] border border-[var(--line)]"
                >
                  <div className="mono text-[10px] uppercase text-[var(--faint)]">{lbl}</div>
                  <div className="cond text-xl font-bold">{val}</div>
                </div>
              ))}
            </div>
          </>
        )}
      </div>
    </div>
  )
}
