import React, { useEffect, useMemo, useState } from 'react'
import { api } from '../api.js'
import CarGraphic from './CarGraphic.jsx'
import { AiSkillLapChart, fmtLapSec } from './Charts.jsx'

export default function DriverStatsView({ onBack }) {
  const [data, setData] = useState(null)
  const [loading, setLoading] = useState(true)
  const [search, setSearch] = useState('')
  const [typeFilter, setTypeFilter] = useState('All')
  const [expandedCarId, setExpandedCarId] = useState(null)
  const [selectedComboKey, setSelectedComboKey] = useState('')
  const [curve, setCurve] = useState(null)
  const [loadingCurve, setLoadingCurve] = useState(false)

  useEffect(() => {
    setLoading(true)
    api
      .getDriverStats()
      .then((res) => {
        setData(res)
        if (res.curve_combos?.length) {
          const first = res.curve_combos[0]
          setSelectedComboKey(`${first.car_id}:${first.track_id}`)
        }
      })
      .finally(() => setLoading(false))
  }, [])

  useEffect(() => {
    if (!selectedComboKey) {
      setCurve(null)
      return
    }
    const [cid, tid] = selectedComboKey.split(':')
    if (!cid || !tid) return
    setLoadingCurve(true)
    api
      .getSkillLapCurve(cid, tid)
      .then(setCurve)
      .catch(() => setCurve(null))
      .finally(() => setLoadingCurve(false))
  }, [selectedComboKey])

  const carTypes = useMemo(() => {
    const types = new Set((data?.cars || []).map((c) => c.car_type).filter(Boolean))
    return ['All', ...Array.from(types).sort()]
  }, [data])

  const filteredCars = useMemo(() => {
    const q = search.trim().toLowerCase()
    return (data?.cars || []).filter((c) => {
      if (typeFilter !== 'All' && c.car_type !== typeFilter) return false
      if (q && !c.car_name.toLowerCase().includes(q) && !c.car_path.toLowerCase().includes(q)) {
        return false
      }
      return true
    })
  }, [data, search, typeFilter])

  if (loading || !data) {
    return (
      <div className="p-gutter-xl text-body-md text-on-surface-variant font-mono">
        Loading driver pace &amp; telemetry archive...
      </div>
    )
  }

  const summary = data.summary || {}
  const topRatedCars = [...(data.cars || [])]
    .filter((c) => (c.all_rating ?? c.global_rating) != null)
    .sort((a, b) => (b.all_rating ?? b.global_rating ?? 0) - (a.all_rating ?? a.global_rating ?? 0))
    .slice(0, 5)
  const totalRaces = (data.cars || []).reduce((acc, c) => acc + Number(c.races || 0), 0)
  const totalWins = (data.cars || []).reduce((acc, c) => acc + Number(c.wins || 0), 0)
  const totalPodiums = (data.cars || []).reduce((acc, c) => acc + Number(c.podiums || 0), 0)

  return (
    <section className="flex flex-col gap-gutter-lg">
      {/* Stitch Driver Identity & Telemetry Header */}
      <section className="bg-surface-container border border-outline-variant rounded p-gutter-xl">
        <div className="flex flex-col lg:flex-row lg:items-center justify-between gap-gutter-xl">
          <div className="flex flex-col gap-gutter-xs min-w-0">
            <div className="flex flex-wrap items-center gap-gutter-sm">
              {onBack && (
                <button
                  type="button"
                  onClick={onBack}
                  className="inline-flex items-center gap-gutter-xs px-gutter-md py-gutter-xs rounded-xs bg-surface-container-high text-on-surface-variant border border-outline-variant hover:text-on-surface hover:bg-surface-hover transition-colors cursor-pointer font-body text-body-sm"
                >
                  <span className="material-symbols-outlined text-[15px]" aria-hidden="true">
                    arrow_back
                  </span>
                  <span>Back</span>
                </button>
              )}
              <span className="px-gutter-sm py-0.5 rounded-xs bg-surface-container-high border border-outline font-mono text-mono-sm text-on-surface uppercase">
                DRIVER PACE &amp; TELEMETRY
              </span>
              {summary.avg_global_rating != null && (
                <span className="px-gutter-sm py-0.5 rounded-xs bg-success-container border border-success font-mono text-mono-sm text-on-success-container tabular-nums uppercase">
                  AVG AI PACE {summary.avg_global_rating}%
                </span>
              )}
            </div>
            <h1 className="font-headline text-display-lg-mobile lg:text-display-lg uppercase tracking-wide text-on-surface m-0">
              Driver Performance &amp; Telemetry
            </h1>
            <p className="text-body-sm text-on-surface-variant m-0">
              Global AI pace ratings across every car tested or raced, per-track pace breakdowns, and local AI Skill % vs. Lap Time curves.
            </p>
          </div>

          <div className="flex flex-wrap items-center gap-gutter-sm shrink-0">
            <a
              href="https://iracingdata.com"
              target="_blank"
              rel="noreferrer"
              className="inline-flex items-center justify-center gap-gutter-sm px-gutter-lg py-gutter-sm rounded-sm bg-surface-container-high text-on-surface border border-outline hover:bg-surface-hover transition-colors font-body text-body-md no-underline"
            >
              <span className="material-symbols-outlined text-[16px] text-on-surface-variant" aria-hidden="true">
                compare_arrows
              </span>
              <span>Compare Online iRating Pace</span>
            </a>
          </div>
        </div>
      </section>

      {/* Stitch 4 Performance KPI Cards */}
      <section aria-label="Season Performance Metrics" className="grid grid-cols-2 lg:grid-cols-4 gap-gutter-lg items-stretch">
        <article className="bg-surface-container border border-outline-variant rounded p-gutter-lg flex flex-col justify-between gap-gutter-sm h-full">
          <span className="font-mono text-mono-sm text-on-surface-variant uppercase">
            CARS DRIVEN / RATED
          </span>
          <div className="flex items-baseline justify-between gap-2">
            <span className="font-headline text-headline-lg text-on-surface tabular-nums">
              {summary.cars_driven ?? 0}
            </span>
            <span className="font-mono text-mono-sm text-on-surface-variant tabular-nums">
              {totalRaces} RACES
            </span>
          </div>
        </article>

        <article className="bg-surface-container border border-outline-variant rounded p-gutter-lg flex flex-col justify-between gap-gutter-sm h-full">
          <span className="font-mono text-mono-sm text-on-surface-variant uppercase">
            AVG GLOBAL AI PACE
          </span>
          <div className="flex items-baseline justify-between gap-2">
            <span className="font-headline text-headline-lg text-success tabular-nums">
              {summary.avg_global_rating != null ? `${summary.avg_global_rating}%` : '—'}
            </span>
            <span className="font-mono text-mono-sm text-success tabular-nums">
              {data.ai_offsets?.low ?? -7}% / +{data.ai_offsets?.high ?? 8}%
            </span>
          </div>
        </article>

        <article className="bg-surface-container border border-outline-variant rounded p-gutter-lg flex flex-col justify-between gap-gutter-sm h-full">
          <span className="font-mono text-mono-sm text-on-surface-variant uppercase">
            PER-TRACK ENTRIES
          </span>
          <div className="flex items-baseline justify-between gap-2">
            <span className="font-headline text-headline-lg text-on-surface tabular-nums">
              {summary.track_entries ?? 0}
            </span>
            <span className="font-mono text-mono-sm text-on-surface-variant tabular-nums">
              DRIVER PACE
            </span>
          </div>
        </article>

        <article className="bg-surface-container border border-outline-variant rounded p-gutter-lg flex flex-col justify-between gap-gutter-sm h-full">
          <span className="font-mono text-mono-sm text-on-surface-variant uppercase">
            TRACK RECORDS &amp; PODIUMS
          </span>
          <div className="flex items-baseline justify-between gap-2">
            <span className="font-headline text-headline-lg text-on-surface tabular-nums">
              {summary.track_records ?? 0} PB
            </span>
            <span className="font-mono text-mono-sm text-success tabular-nums">
              {totalWins}W · {totalPodiums}P
            </span>
          </div>
        </article>
      </section>

      {/* Stitch Main Telemetry Grid (7/12 Curve Explorer + 5/12 Pace Profile Bars) */}
      <section className="grid grid-cols-1 lg:grid-cols-12 gap-gutter-lg items-start">
        {/* Left (7/12): AI Skill % vs Lap Time Curve */}
        <article className="lg:col-span-7 bg-surface-container border border-outline-variant rounded overflow-hidden flex flex-col">
          <div className="px-gutter-xl py-gutter-md bg-surface-container-high border-b border-outline-variant flex items-center justify-between gap-gutter-md flex-wrap">
            <div className="flex items-center gap-gutter-sm">
              <span className="w-1 h-4 bg-primary rounded-xs" aria-hidden="true" />
              <h2 className="font-headline text-headline-md uppercase text-on-surface m-0">
                AI Skill % vs. Lap Time Curve
              </h2>
            </div>
            {data.curve_combos?.length > 0 && (
              <select
                className="px-gutter-md py-gutter-xs rounded-sm border border-outline bg-surface text-on-surface font-mono text-mono-sm max-w-full"
                value={selectedComboKey}
                onChange={(e) => setSelectedComboKey(e.target.value)}
              >
                {data.curve_combos.map((cb) => (
                  <option key={`${cb.car_id}:${cb.track_id}`} value={`${cb.car_id}:${cb.track_id}`}>
                    {cb.car_name} @ {cb.track_name} ({cb.samples} laps)
                  </option>
                ))}
              </select>
            )}
          </div>
          <div className="p-gutter-xl">
            {loadingCurve ? (
              <div className="font-mono text-mono-sm text-on-surface-variant">Loading telemetry curve...</div>
            ) : (
              <AiSkillLapChart
                curve={curve}
                title={
                  curve?.car_name
                    ? `${curve.car_name} @ ${curve.track_name}`
                    : 'AI Skill % vs. Best Lap Time'
                }
              />
            )}
          </div>
        </article>

        {/* Right (5/12): Top Rated Chassis Pace Profile */}
        <article className="lg:col-span-5 bg-surface-container border border-outline-variant rounded p-gutter-xl flex flex-col gap-gutter-lg">
          <div className="flex items-center justify-between border-b border-outline-variant pb-gutter-md">
            <h2 className="font-headline text-headline-md uppercase text-on-surface m-0">
              Telemetry Pace Profile
            </h2>
            <span className="font-mono text-mono-sm text-success uppercase">
              {summary.avg_global_rating != null ? `OVR ${Math.round(summary.avg_global_rating)}` : 'READY'}
            </span>
          </div>

          {topRatedCars.length === 0 ? (
            <p className="text-body-sm text-on-surface-variant m-0">
              Complete a Practice or Testing session in iRacing to populate your per-chassis Driver Pace profile.
            </p>
          ) : (
            <div className="flex flex-col gap-gutter-md">
              {topRatedCars.map((c) => {
                const rating = Number(c.all_rating ?? c.global_rating ?? 0)
                const pct = Math.min(100, Math.max(5, (rating / 125) * 100))
                return (
                  <div key={c.car_id} className="flex flex-col gap-gutter-xs">
                    <div className="flex justify-between gap-2">
                      <span className="text-body-md text-on-surface truncate">{c.car_name}</span>
                      <span
                        className={`font-mono text-mono-md tabular-nums shrink-0 ${
                          rating >= 85 ? 'text-success' : 'text-on-surface'
                        }`}
                      >
                        {rating.toFixed(1)}%
                      </span>
                    </div>
                    <div className="w-full h-2 rounded-full bg-surface-container-high overflow-hidden">
                      <div
                        className={`h-full rounded-full ${rating >= 85 ? 'bg-success' : 'bg-primary'}`}
                        style={{ width: `${pct}%` }}
                      />
                    </div>
                  </div>
                )
              })}
            </div>
          )}

          <div className="p-gutter-md rounded-sm bg-surface-container-high border border-outline-variant">
            <p className="font-mono text-mono-sm text-on-surface-variant uppercase mb-gutter-xs m-0">
              RACE ENGINEER NOTE
            </p>
            <p className="text-body-sm text-on-surface m-0">
              AI race spreads use your calibrated Driver Pace rating with your configured{' '}
              <b>{data.ai_offsets?.low ?? -7}% / +{data.ai_offsets?.high ?? 8}%</b> offsets. Run Adaptive Practice sessions to refine any track.
            </p>
          </div>
        </article>
      </section>

      {/* Cars & Global AI Ratings Table */}
      <section className="bg-surface-container border border-outline-variant rounded overflow-hidden flex flex-col">
        <div className="px-gutter-xl py-gutter-md bg-surface-container-high border-b border-outline-variant flex items-center justify-between gap-gutter-md flex-wrap">
          <div className="flex items-center gap-gutter-sm">
            <span className="w-1 h-4 bg-primary rounded-xs" aria-hidden="true" />
            <h2 className="font-headline text-headline-md uppercase text-on-surface m-0">
              AI Ratings by Car ({filteredCars.length})
            </h2>
          </div>
          <div className="flex items-center gap-gutter-sm flex-wrap">
            <select
              className="px-gutter-md py-gutter-xs rounded-sm border border-outline bg-surface text-on-surface font-body text-body-sm"
              value={typeFilter}
              onChange={(e) => setTypeFilter(e.target.value)}
            >
              {carTypes.map((t) => (
                <option key={t} value={t}>{t}</option>
              ))}
            </select>
            <input
              type="text"
              placeholder="Search car..."
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              className="px-gutter-md py-gutter-xs rounded-sm border border-outline bg-surface text-on-surface font-body text-body-sm w-48"
            />
          </div>
        </div>

        {filteredCars.length === 0 ? (
          <div className="p-gutter-xl text-body-md text-on-surface-variant">
            {data.cars.length === 0
              ? 'No cars found in Driver Pace or Career HQ race history yet.'
              : 'No cars match your current search filter.'}
          </div>
        ) : (
          <div className="telemetry-scroll overflow-x-auto">
            <table className="w-full text-left border-collapse">
              <thead className="bg-surface-container-high border-b border-outline-variant">
                <tr>
                  <th className="py-gutter-sm px-gutter-md uppercase text-on-surface-variant font-label text-label-sm">Car</th>
                  <th className="py-gutter-sm px-gutter-md uppercase text-on-surface-variant font-label text-label-sm">Type</th>
                  <th className="py-gutter-sm px-gutter-md uppercase text-on-surface-variant font-label text-label-sm text-right">Global AI</th>
                  <th className="py-gutter-sm px-gutter-md uppercase text-on-surface-variant font-label text-label-sm text-right">Road</th>
                  <th className="py-gutter-sm px-gutter-md uppercase text-on-surface-variant font-label text-label-sm text-right">AI Spread</th>
                  <th className="py-gutter-sm px-gutter-md uppercase text-on-surface-variant font-label text-label-sm text-right">Tracks</th>
                  <th className="py-gutter-sm px-gutter-md uppercase text-on-surface-variant font-label text-label-sm text-right">R / W / P</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-outline-variant">
                {filteredCars.map((c) => {
                  const isExp = expandedCarId === c.car_id
                  return (
                    <React.Fragment key={c.car_id}>
                      <tr
                        className="cursor-pointer hover:bg-surface-container-high transition-colors"
                        onClick={() => setExpandedCarId(isExp ? null : c.car_id)}
                      >
                        <td className="py-gutter-sm px-gutter-md">
                          <div className="flex items-center gap-gutter-md">
                            <div className="w-16 shrink-0">
                              <CarGraphic
                                carId={c.car_id}
                                carName={c.car_name}
                                discipline={c.discipline}
                                fullWidth
                              />
                            </div>
                            <div>
                              <div className="font-body text-body-md text-on-surface">{c.car_name}</div>
                              <div className="font-mono text-[11px] text-on-surface-muted">
                                Class {c.license_tier} · {c.car_path}
                              </div>
                            </div>
                          </div>
                        </td>
                        <td className="py-gutter-sm px-gutter-md text-body-sm text-on-surface-variant">
                          {c.car_type}
                        </td>
                        <td className="py-gutter-sm px-gutter-md font-mono text-mono-lg text-on-surface text-right tabular-nums">
                          {c.all_rating != null
                            ? `${c.all_rating.toFixed(1)}%`
                            : c.global_rating != null
                              ? `${c.global_rating.toFixed(1)}%`
                              : '—'}
                        </td>
                        <td className="py-gutter-sm px-gutter-md font-mono text-mono-sm text-on-surface-variant text-right tabular-nums">
                          {c.road_rating != null ? `${c.road_rating.toFixed(1)}%` : '—'}
                        </td>
                        <td className="py-gutter-sm px-gutter-md text-right">
                          {c.spread ? (
                            <span className="px-gutter-sm py-0.5 rounded-xs bg-surface text-on-primary-container border border-primary font-mono text-mono-sm tabular-nums">
                              {c.spread.min_skill}–{c.spread.max_skill}%
                            </span>
                          ) : (
                            <span className="font-mono text-mono-sm text-on-surface-muted">—</span>
                          )}
                        </td>
                        <td className="py-gutter-sm px-gutter-md font-mono text-mono-sm text-on-surface text-right tabular-nums">
                          {c.track_ratings.length > 0
                            ? `${c.track_ratings.length} ${isExp ? '▲' : '▼'}`
                            : '0'}
                        </td>
                        <td className="py-gutter-sm px-gutter-md font-mono text-mono-sm text-on-surface-variant text-right tabular-nums">
                          {c.races} / {c.wins}W / {c.podiums}P
                        </td>
                      </tr>
                      {isExp && c.track_ratings.length > 0 && (
                        <tr>
                          <td colSpan={7} className="bg-surface p-gutter-lg">
                            <div className="font-mono text-mono-sm uppercase text-on-surface-muted mb-gutter-sm">
                              Per-Track AI Pace Ratings · {c.car_name}
                            </div>
                            <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-gutter-sm">
                              {c.track_ratings.map((tr) => (
                                <div
                                  key={tr.track_key}
                                  className="px-gutter-md py-gutter-xs rounded-xs border border-outline-variant bg-surface-container flex items-center justify-between gap-2"
                                >
                                  <span className="text-body-sm text-on-surface truncate">{tr.track_name}</span>
                                  <span className="font-mono text-mono-sm text-success shrink-0 tabular-nums">
                                    {tr.rating.toFixed(2)}%
                                  </span>
                                </div>
                              ))}
                            </div>
                          </td>
                        </tr>
                      )}
                    </React.Fragment>
                  )
                })}
              </tbody>
            </table>
          </div>
        )}
      </section>

      {/* Personal Track Record Book */}
      <section className="bg-surface-container border border-outline-variant rounded overflow-hidden flex flex-col">
        <div className="px-gutter-xl py-gutter-md bg-surface-container-high border-b border-outline-variant flex items-center justify-between">
          <div className="flex items-center gap-gutter-sm">
            <span className="w-1 h-4 bg-primary rounded-xs" aria-hidden="true" />
            <h2 className="font-headline text-headline-md uppercase text-on-surface m-0">
              Personal Track Record Book
            </h2>
          </div>
          <span className="font-mono text-mono-sm text-on-surface-variant tabular-nums">
            {data.track_records?.length || 0} RECORDS
          </span>
        </div>

        {!(data.track_records && data.track_records.length > 0) ? (
          <div className="p-gutter-xl text-body-md text-on-surface-variant">
            Your fastest confirmed Qualifying &amp; Race laps per car and circuit will appear here automatically.
          </div>
        ) : (
          <div className="telemetry-scroll overflow-x-auto max-h-80 overflow-y-auto">
            <table className="w-full text-left border-collapse">
              <thead className="sticky top-0 bg-surface-container-high border-b border-outline-variant">
                <tr>
                  <th className="py-gutter-sm px-gutter-md uppercase text-on-surface-variant font-label text-label-sm">Car</th>
                  <th className="py-gutter-sm px-gutter-md uppercase text-on-surface-variant font-label text-label-sm">Track</th>
                  <th className="py-gutter-sm px-gutter-md uppercase text-on-surface-variant font-label text-label-sm">Session</th>
                  <th className="py-gutter-sm px-gutter-md uppercase text-on-surface-variant font-label text-label-sm">Championship</th>
                  <th className="py-gutter-sm px-gutter-md uppercase text-on-surface-variant font-label text-label-sm text-right">Best Lap</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-outline-variant">
                {data.track_records.map((rec) => (
                  <tr key={`${rec.car_id}-${rec.track_id}`} className="hover:bg-surface-container-high transition-colors">
                    <td className="py-gutter-sm px-gutter-md font-body text-body-md text-on-surface">
                      {rec.car_name}
                    </td>
                    <td className="py-gutter-sm px-gutter-md text-body-md text-on-surface-variant">
                      {rec.track_name}
                    </td>
                    <td className="py-gutter-sm px-gutter-md font-mono text-mono-sm text-on-surface-variant">
                      {rec.session_label} · {rec.season_year}
                    </td>
                    <td className="py-gutter-sm px-gutter-md text-body-sm text-on-surface-muted">
                      {rec.championship_name}
                    </td>
                    <td className="py-gutter-sm px-gutter-md font-mono text-mono-md text-success text-right tabular-nums">
                      {fmtLapSec(rec.best_lap_ms / 1000)}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>
    </section>
  )
}
