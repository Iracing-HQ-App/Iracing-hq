import React, { useEffect, useState } from 'react'
import { api } from '../api.js'
import CarGraphic from './CarGraphic.jsx'
import TrackMapSvg from './TrackMapSvg.jsx'

function fmtLapMs(ms) {
  if (!ms || ms <= 0) return '—'
  const totalSec = ms / 1000
  const mins = Math.floor(totalSec / 60)
  const secs = (totalSec % 60).toFixed(3).padStart(6, '0')
  return mins > 0 ? `${mins}:${secs}` : `${secs}s`
}

const SOURCE_BADGES = {
  career: { label: 'Career', cls: 'bg-primary/15 text-primary border-primary/40' },
  marquee: { label: 'Marquee', cls: 'bg-amber-500/15 text-amber-400 border-amber-500/40' },
  custom: { label: 'Custom', cls: 'bg-sky-500/15 text-sky-400 border-sky-500/40' },
}

export default function HomeView({
  activeCareerId = null,
  onOpenCareer,
  onOpenWeekendDirect,
  onOpenChampionship,
  onOpenMarquee,
  onNewChampionship,
  onOpenDriverStats,
}) {
  const [data, setData] = useState(null)
  const [loading, setLoading] = useState(true)

  useEffect(() => {
    let cancelled = false
    setLoading(true)
    api
      .getCommandCenter(activeCareerId)
      .then((res) => {
        if (!cancelled) setData(res)
      })
      .catch(() => {})
      .finally(() => {
        if (!cancelled) setLoading(false)
      })
    return () => {
      cancelled = true
    }
  }, [activeCareerId])

  const career = data?.active_career || null
  const nextUp = data?.next_up || null
  const recentResults = data?.recent_results || []
  const activePrograms = data?.active_programs || []
  const stats = data?.lifetime_stats || { starts: 0, wins: 0, podiums: 0, best_ai_pace: null }

  return (
    <section className="flex flex-col gap-gutter-xl">
      {/* FULL-WIDTH HERO "NEXT UP" PIT-WALL BANNER */}
      <header className="bg-[#0f141c] text-white border border-outline-variant rounded overflow-hidden border-t-4 border-t-primary">
        {loading && !data ? (
          <div className="p-gutter-xl font-mono text-mono-sm text-slate-400">
            Loading Driver Command Center...
          </div>
        ) : nextUp ? (
          <div className="p-gutter-xl grid grid-cols-1 lg:grid-cols-12 gap-gutter-lg items-center">
            {/* Left 6 cols: Next Event telemetry & actions */}
            <div className="lg:col-span-6 flex flex-col gap-gutter-md min-w-0">
              <div className="flex items-center gap-gutter-sm flex-wrap">
                <span className="px-2 py-0.5 rounded-xs bg-primary text-on-primary font-mono text-[10px] uppercase font-bold">
                  Next Up
                </span>
                <span
                  className={`px-2 py-0.5 rounded-xs border font-mono text-[10px] uppercase font-bold ${
                    (SOURCE_BADGES[nextUp.source] || SOURCE_BADGES.career).cls
                  }`}
                >
                  {(SOURCE_BADGES[nextUp.source] || SOURCE_BADGES.career).label}
                </span>
                {nextUp.next_round_date && (
                  <span className="px-2 py-0.5 rounded-xs bg-white/10 font-mono text-[11px] text-white tabular-nums">
                    {nextUp.next_round_date}
                  </span>
                )}
                {career && nextUp.source === 'career' && (
                  <span className="font-mono text-[11px] text-slate-300">
                    {career.driver_name} · Class {career.career_tier}
                  </span>
                )}
              </div>

              <div>
                <div className="font-mono text-[11px] uppercase tracking-wider text-slate-400">
                  Round {nextUp.next_round_number} of {nextUp.total_rounds} · {nextUp.name}
                </div>
                <h1 className="font-headline text-3xl md:text-4xl uppercase text-white m-0 mt-0.5 leading-none">
                  {nextUp.track_name}
                </h1>
              </div>

              <div className="flex items-center gap-gutter-md flex-wrap font-mono text-mono-sm text-slate-300">
                <span className="inline-flex items-center gap-1 text-white font-semibold">
                  <span className="material-symbols-outlined text-[16px]" aria-hidden="true">
                    directions_car
                  </span>
                  {nextUp.car_name}
                </span>
                <span className="px-2 py-0.5 rounded-xs bg-white/10 text-white tabular-nums">
                  {nextUp.user_position} · {Math.round(nextUp.player_points || 0)} pts
                </span>
                {nextUp.weather_summary && (
                  <span className="inline-flex items-center gap-1 text-sky-300">
                    <span className="material-symbols-outlined text-[16px]" aria-hidden="true">
                      partly_cloudy_day
                    </span>
                    {nextUp.weather_summary}
                  </span>
                )}
              </div>

              <div className="flex items-center gap-gutter-sm flex-wrap pt-1">
                <button
                  type="button"
                  onClick={() =>
                    onOpenWeekendDirect && nextUp.next_round_id
                      ? onOpenWeekendDirect(
                          nextUp.championship_id,
                          nextUp.next_round_id,
                          nextUp.source,
                          nextUp.career_id
                        )
                      : onOpenChampionship &&
                        onOpenChampionship(nextUp.championship_id, nextUp.source, nextUp.career_id)
                  }
                  className="inline-flex items-center gap-gutter-sm px-gutter-xl py-2.5 rounded-sm bg-primary text-on-primary hover:bg-primary-hover font-headline font-bold text-label-lg uppercase cursor-pointer"
                >
                  <span>Enter Next Race</span>
                  <span className="material-symbols-outlined text-[18px]" aria-hidden="true">
                    arrow_forward
                  </span>
                </button>
                <button
                  type="button"
                  onClick={() => onOpenCareer && onOpenCareer(career?.id || null)}
                  className="px-gutter-lg py-2.5 rounded-sm bg-white/10 hover:bg-white/15 text-white border border-white/15 font-headline font-bold text-label-sm uppercase cursor-pointer"
                >
                  Open Career Hub
                </button>
              </div>
            </div>

            {/* Center 3 cols: Active Car Graphic */}
            <div className="lg:col-span-3 flex items-center justify-center bg-white/5 rounded p-4 border border-white/10 min-h-[150px]">
              <CarGraphic
                carId={nextUp.car_id}
                carName={nextUp.car_name}
                discipline={nextUp.discipline}
                fullWidth
              />
            </div>

            {/* Right 3 cols: Next Track Map SVG */}
            <div className="lg:col-span-3 flex items-center justify-center bg-black/30 rounded p-4 border border-white/10 min-h-[150px]">
              {nextUp.track_id && (
                <TrackMapSvg
                  trackId={nextUp.track_id}
                  trackName={nextUp.track_name}
                  className="w-full h-32 object-contain"
                />
              )}
            </div>
          </div>
        ) : (
          <div className="p-gutter-xl flex flex-col md:flex-row md:items-center justify-between gap-gutter-lg">
            <div>
              <div className="font-mono text-[10px] uppercase tracking-wider text-primary font-bold">
                Driver Command Center
              </div>
              <h1 className="font-headline text-3xl md:text-4xl uppercase text-white m-0 mt-1 leading-none">
                {career ? `${career.driver_name} · Ready for Next Season` : 'Ready to Hit the Track'}
              </h1>
              <p className="text-body-sm text-slate-300 m-0 mt-1.5">
                {career
                  ? 'No upcoming race scheduled yet — open Career Hub to enter a series or start a Marquee Event.'
                  : 'Start your Career, jump into a Marquee Event, or build a Custom Championship.'}
              </p>
            </div>
            <div className="flex items-center gap-gutter-sm flex-wrap shrink-0">
              <button
                type="button"
                onClick={() => onOpenCareer && onOpenCareer(career?.id || null)}
                className="px-gutter-xl py-2.5 rounded-sm bg-primary text-on-primary hover:bg-primary-hover font-headline font-bold text-label-lg uppercase cursor-pointer"
              >
                {career ? 'Open Career Hub →' : 'Start Career →'}
              </button>
              <button
                type="button"
                onClick={onOpenMarquee}
                className="px-gutter-lg py-2.5 rounded-sm bg-white/10 hover:bg-white/15 text-white border border-white/15 font-headline font-bold text-label-sm uppercase cursor-pointer"
              >
                Marquee Events
              </button>
            </div>
          </div>
        )}
      </header>

      {/* BOTTOM 2-COLUMN LIVE DASHBOARD */}
      <div className="grid grid-cols-1 xl:grid-cols-12 gap-gutter-lg items-start">
        {/* LEFT (7 cols): RECENT RACE RESULTS */}
        <section className="xl:col-span-7 bg-surface-container border border-outline-variant rounded overflow-hidden">
          <div className="px-gutter-xl py-gutter-md bg-surface-container-high border-b border-outline-variant flex items-center justify-between gap-2">
            <div className="flex items-center gap-gutter-sm">
              <span className="w-1 h-4 bg-primary rounded-xs" aria-hidden="true" />
              <h2 className="font-headline text-headline-md uppercase text-on-surface m-0">
                Recent Race Results
              </h2>
            </div>
            {onOpenDriverStats && (
              <button
                type="button"
                onClick={onOpenDriverStats}
                className="font-mono text-mono-sm text-primary hover:underline bg-transparent border-0 p-0 cursor-pointer uppercase"
              >
                Full Telemetry →
              </button>
            )}
          </div>

          {recentResults.length === 0 ? (
            <div className="p-gutter-xl text-body-sm text-on-surface-variant">
              No completed races logged yet. Finish your first race weekend to see finish positions, incidents, and best laps here.
            </div>
          ) : (
            <ul className="divide-y divide-outline-variant m-0 p-0 list-none">
              {recentResults.map((r, idx) => {
                const badge = SOURCE_BADGES[r.source] || SOURCE_BADGES.career
                return (
                  <li key={`${r.championship_id}-${r.round_id}-${idx}`}>
                    <button
                      type="button"
                      onClick={() =>
                        onOpenWeekendDirect &&
                        onOpenWeekendDirect(r.championship_id, r.round_id, r.source, career?.id || null)
                      }
                      className="w-full px-gutter-xl py-gutter-md flex items-center justify-between gap-gutter-md text-left bg-transparent border-0 hover:bg-surface-container-high/70 transition-colors cursor-pointer"
                    >
                      <div className="flex items-center gap-gutter-md min-w-0">
                        <span
                          className={`w-11 h-9 rounded-xs flex items-center justify-center font-mono text-mono-md font-bold tabular-nums shrink-0 border ${
                            r.position === 1
                              ? 'bg-amber-500/20 text-amber-400 border-amber-400/60'
                              : r.position && r.position <= 3
                                ? 'bg-success-container text-on-success-container border-success'
                                : 'bg-surface text-on-surface border-outline-variant'
                          }`}
                        >
                          {r.position != null ? `P${r.position}` : '—'}
                        </span>
                        <div className="min-w-0">
                          <div className="flex items-center gap-1.5 flex-wrap">
                            <span className={`px-1.5 py-0.2 rounded-xs border font-mono text-[9px] uppercase font-bold ${badge.cls}`}>
                              {badge.label}
                            </span>
                            <span className="text-body-md font-semibold text-on-surface truncate">
                              {r.track_name}
                            </span>
                          </div>
                          <div className="font-mono text-[11px] text-on-surface-muted truncate">
                            {r.round_date ? `${r.round_date} · ` : ''}
                            {r.car_name} · {r.championship_name}
                          </div>
                        </div>
                      </div>

                      <div className="flex items-center gap-gutter-md shrink-0 font-mono text-mono-sm tabular-nums">
                        <div className="text-right">
                          <div className="text-on-surface font-semibold">{fmtLapMs(r.best_lap_ms)}</div>
                          <div className="text-[10px] text-on-surface-muted">{r.incidents}x inc</div>
                        </div>
                        <span className="material-symbols-outlined text-[18px] text-on-surface-muted" aria-hidden="true">
                          chevron_right
                        </span>
                      </div>
                    </button>
                  </li>
                )
              })}
            </ul>
          )}
        </section>

        {/* RIGHT (5 cols): ACTIVE PROGRAMS & LIFETIME STATS SNAPSHOT */}
        <div className="xl:col-span-5 flex flex-col gap-gutter-lg">
          {/* Compact Lifetime Stats Strip */}
          <section
            aria-label="Lifetime Driver Statistics"
            className="grid grid-cols-2 sm:grid-cols-4 gap-gutter-sm"
          >
            {[
              { label: 'Starts', value: stats.starts },
              { label: 'Wins', value: stats.wins },
              { label: 'Podiums', value: stats.podiums },
              {
                label: 'Best AI Pace',
                value: stats.best_ai_pace != null ? `${stats.best_ai_pace.toFixed(1)}%` : '—',
              },
            ].map((kpi) => (
              <div
                key={kpi.label}
                className="bg-surface-container border border-outline-variant rounded p-gutter-md text-center"
              >
                <div className="font-mono text-[10px] uppercase text-on-surface-muted">
                  {kpi.label}
                </div>
                <div className="font-headline text-2xl text-on-surface tabular-nums mt-0.5 leading-none">
                  {kpi.value}
                </div>
              </div>
            ))}
          </section>

          {/* Active Programs 1-Click Resume List */}
          <section className="bg-surface-container border border-outline-variant rounded overflow-hidden">
            <div className="px-gutter-xl py-gutter-md bg-surface-container-high border-b border-outline-variant flex items-center justify-between gap-2">
              <div className="flex items-center gap-gutter-sm">
                <span className="w-1 h-4 bg-primary rounded-xs" aria-hidden="true" />
                <h2 className="font-headline text-headline-md uppercase text-on-surface m-0">
                  Active Programs ({activePrograms.length})
                </h2>
              </div>
              {onNewChampionship && (
                <button
                  type="button"
                  onClick={onNewChampionship}
                  className="font-mono text-mono-sm text-primary hover:underline bg-transparent border-0 p-0 cursor-pointer uppercase"
                >
                  + New Custom
                </button>
              )}
            </div>

            {activePrograms.length === 0 ? (
              <div className="p-gutter-xl text-body-sm text-on-surface-variant">
                No active programs running. Open Career, Marquee Events, or Championships from the top bar to begin.
              </div>
            ) : (
              <ul className="divide-y divide-outline-variant m-0 p-0 list-none">
                {activePrograms.map((p) => {
                  const badge = SOURCE_BADGES[p.source] || SOURCE_BADGES.career
                  return (
                    <li key={`${p.source}-${p.championship_id}`}>
                      <button
                        type="button"
                        onClick={() =>
                          p.source === 'marquee' && p.next_round_id && onOpenWeekendDirect
                            ? onOpenWeekendDirect(p.championship_id, p.next_round_id, 'marquee', null)
                            : onOpenChampionship &&
                              onOpenChampionship(p.championship_id, p.source, p.career_id)
                        }
                        className="w-full px-gutter-xl py-gutter-sm flex items-center justify-between gap-gutter-md text-left bg-transparent border-0 hover:bg-surface-container-high/70 transition-colors cursor-pointer"
                      >
                        <div className="min-w-0">
                          <div className="flex items-center gap-1.5 flex-wrap">
                            <span className={`px-1.5 py-0.2 rounded-xs border font-mono text-[9px] uppercase font-bold ${badge.cls}`}>
                              {badge.label}
                            </span>
                            <span className="text-body-sm font-semibold text-on-surface truncate">
                              {p.name}
                            </span>
                          </div>
                          <div className="font-mono text-[11px] text-on-surface-muted truncate">
                            {p.car_name} · {p.completed_rounds}/{p.total_rounds} Rnds · {p.user_position}
                          </div>
                        </div>
                        <span className="font-mono text-mono-sm text-primary font-bold uppercase shrink-0">
                          Resume →
                        </span>
                      </button>
                    </li>
                  )
                })}
              </ul>
            )}
          </section>
        </div>
      </div>
    </section>
  )
}
