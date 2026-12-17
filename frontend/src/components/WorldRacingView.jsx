import React, { useEffect, useState } from 'react'
import { api } from '../api.js'
import DriverCarIcon from './DriverCarIcon.jsx'
import DriverAvatar from './DriverAvatar.jsx'

const TIER_COLORS = {
  R: 'bg-red-600 text-white',
  D: 'bg-orange-500 text-white',
  C: 'bg-amber-500 text-slate-950',
  B: 'bg-emerald-600 text-white',
  A: 'bg-blue-600 text-white',
}

export default function WorldRacingView({ careerId, onBack }) {
  const [world, setWorld] = useState(null)
  const [selectedYear, setSelectedYear] = useState('')
  const [discipline, setDiscipline] = useState('all')
  const [tier, setTier] = useState('all')
  const [worldTab, setWorldTab] = useState('standings') // standings | hof
  const [selectedSeriesId, setSelectedSeriesId] = useState('')
  const [driverModal, setDriverModal] = useState(null)
  const [loadingDriver, setLoadingDriver] = useState(false)
  const [error, setError] = useState('')

  const loadWorld = (opts = {}) => {
    const params = {}
    const yr = opts.year !== undefined ? opts.year : selectedYear
    const disc = opts.discipline !== undefined ? opts.discipline : discipline
    const tr = opts.tier !== undefined ? opts.tier : tier
    const sid = opts.seriesId !== undefined ? opts.seriesId : selectedSeriesId
    if (yr) params.season_year = String(yr)
    if (disc && disc !== 'all') params.discipline = disc
    if (tr && tr !== 'all') params.license_tier = tr
    if (sid) params.series_id = sid

    api
      .getWorldRacing(careerId, params)
      .then((res) => {
        setWorld(res)
        if (!selectedYear && res.selected_year) setSelectedYear(String(res.selected_year))
        if (res.selected_series_id) setSelectedSeriesId(res.selected_series_id)
      })
      .catch((err) => setError(err.message))
  }

  useEffect(() => {
    if (careerId) loadWorld()
  }, [careerId])

  const openDriverProfile = async (driverId) => {
    setLoadingDriver(true)
    try {
      const res = await api.getWorldDriver(careerId, driverId)
      setDriverModal(res)
    } catch (err) {
      setError(err.message)
    } finally {
      setLoadingDriver(false)
    }
  }

  if (!world) {
    return (
      <section>
        <button type="button" className="back-link" onClick={onBack}>
          ← Back to Career Hub
        </button>
        <div className="text-sm text-[var(--muted)]">
          {error || 'Loading World Racing championships...'}
        </div>
      </section>
    )
  }

  const activeSeries = (world.series || []).find(
    (s) => s.series_id === world.selected_series_id
  )

  return (
    <section className="space-y-5">
      <div className="flex items-start justify-between gap-4 flex-wrap">
        <div>
          <button type="button" className="back-link" onClick={onBack}>
            ← Back to Career Hub
          </button>
          <h1 className="text-4xl md:text-5xl font-bold leading-none m-0">
            World Racing
          </h1>
          <p className="text-sm text-[var(--muted)] mt-1.5 mb-0">
            {world.total_active_drivers} active drivers across {world.series.length} championships
            {world.total_retired_drivers > 0
              ? ` · ${world.total_retired_drivers} retired legends`
              : ''}
            . Click any driver to inspect their career history.
          </p>
        </div>

        {/* Filters & View Toggle */}
        <div className="flex items-center gap-2 flex-wrap">
          <button
            type="button"
            className={`btn small ${worldTab === 'standings' ? '' : 'ghost'}`}
            onClick={() => setWorldTab('standings')}
          >
            Season Standings
          </button>
          <button
            type="button"
            className={`btn small ${worldTab === 'hof' ? '' : 'ghost'}`}
            onClick={() => setWorldTab('hof')}
          >
            Hall of Fame ({(world.hall_of_fame || []).length})
          </button>
          <select
            className="px-2.5 py-1.5 rounded-lg border border-[var(--line)] bg-[var(--panel)] text-sm font-semibold text-[var(--ink)]"
            value={selectedYear || world.selected_year}
            onChange={(e) => {
              setSelectedYear(e.target.value)
              loadWorld({ year: e.target.value })
            }}
          >
            {(world.available_years || [world.selected_year]).map((y) => (
              <option key={y} value={y}>
                {y} Season
              </option>
            ))}
          </select>
          <select
            className="px-2.5 py-1.5 rounded-lg border border-[var(--line)] bg-[var(--panel)] text-sm text-[var(--ink)]"
            value={discipline}
            onChange={(e) => {
              setDiscipline(e.target.value)
              setSelectedSeriesId('')
              loadWorld({ discipline: e.target.value, seriesId: '' })
            }}
          >
            <option value="all">All Disciplines</option>
            <option value="formula">Formula</option>
            <option value="sports_car">Sports Car / GT</option>
          </select>
          <select
            className="px-2.5 py-1.5 rounded-lg border border-[var(--line)] bg-[var(--panel)] text-sm text-[var(--ink)]"
            value={tier}
            onChange={(e) => {
              setTier(e.target.value)
              setSelectedSeriesId('')
              loadWorld({ tier: e.target.value, seriesId: '' })
            }}
          >
            <option value="all">All Classes</option>
            <option value="A">Class A</option>
            <option value="B">Class B</option>
            <option value="C">Class C</option>
            <option value="D">Class D</option>
            <option value="R">Rookie (R)</option>
          </select>
        </div>
      </div>

      {error && (
        <div className="p-3 rounded-lg border border-[var(--red)] bg-red-500/10 text-sm text-[var(--red)]">
          {error}
        </div>
      )}

      {worldTab === 'hof' ? (
        <div className="panel space-y-3">
          <div className="flex items-center justify-between gap-2 flex-wrap">
            <h3 className="text-2xl font-bold m-0">World Racing Hall of Fame</h3>
            <span className="mono text-xs text-[var(--muted)]">
              All-time most decorated drivers in this career save · Click any driver for full career history
            </span>
          </div>
          {!(world.hall_of_fame && world.hall_of_fame.length > 0) ? (
            <p className="text-sm text-[var(--muted)] m-0">
              Complete your first season to crown World Racing champions and populate the Hall of Fame.
            </p>
          ) : (
            <div className="overflow-x-auto">
              <table className="standings">
                <thead>
                  <tr>
                    <th>Rank</th>
                    <th>Driver</th>
                    <th>Nat</th>
                    <th>Class</th>
                    <th>Status</th>
                    <th className="num">Titles</th>
                    <th className="num">Wins</th>
                    <th className="num">Podiums</th>
                    <th className="num">Starts</th>
                  </tr>
                </thead>
                <tbody>
                  {world.hall_of_fame.map((d, idx) => (
                    <tr
                      key={d.driver_id}
                      className="cursor-pointer"
                      onClick={() => openDriverProfile(d.driver_id)}
                    >
                      <td className="mono font-semibold">{idx + 1}</td>
                      <td className="font-semibold">
                        <span className="inline-flex items-center gap-2">
                          <DriverAvatar name={d.full_name} size="sm" />
                          <span>
                            {d.full_name}
                            {d.career_titles > 0 ? ' 🏆' : ''}
                          </span>
                        </span>
                      </td>
                      <td className="mono text-xs text-[var(--muted)]">{d.nationality}</td>
                      <td className="mono text-xs">Class {d.current_tier}</td>
                      <td className="text-xs text-[var(--muted)]">
                        {d.status === 'retired'
                          ? `Retired (${d.retired_year || '—'})`
                          : 'Active'}
                      </td>
                      <td className="num mono font-bold">{d.career_titles}</td>
                      <td className="num mono">{d.career_wins}</td>
                      <td className="num mono">{d.career_podiums}</td>
                      <td className="num mono text-[var(--muted)]">{d.career_starts}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>
      ) : (
      /* Main Split: Championships List (left) + Selected Series Standings (right) */
      <div className="grid grid-cols-1 lg:grid-cols-[340px_1fr] gap-4 items-start">
        {/* Series List */}
        <div className="panel space-y-2 max-h-[640px] overflow-y-auto">
          <div className="mono text-xs uppercase text-[var(--faint)] px-1">
            Championships ({world.series.length})
          </div>
          {world.series.map((s) => {
            const isSel = s.series_id === world.selected_series_id
            return (
              <button
                key={s.series_id}
                type="button"
                onClick={() => {
                  setSelectedSeriesId(s.series_id)
                  loadWorld({ seriesId: s.series_id })
                }}
                className={`w-full text-left p-2.5 rounded-lg border transition ${
                  isSel
                    ? 'border-[var(--red)] bg-[var(--panel2)]'
                    : 'border-[var(--line)] bg-[var(--panel)] hover:border-[var(--muted)]'
                }`}
              >
                <div className="flex items-start justify-between gap-2">
                  <b className="text-sm leading-tight">{s.series_name}</b>
                  <span
                    className={`mono text-[10px] font-bold px-1.5 py-0.5 rounded shrink-0 ${
                      TIER_COLORS[s.license_tier] || 'bg-slate-600 text-white'
                    }`}
                  >
                    {s.license_tier}
                  </span>
                </div>
                <div className="mono text-[11px] text-[var(--muted)] mt-1 flex items-center justify-between gap-2">
                  <span>{s.grid_size} drivers · {s.rounds_completed}/{s.typical_rounds} rnds</span>
                  <span className="truncate max-w-[130px]">{s.leader_name}</span>
                </div>
              </button>
            )
          })}
        </div>

        {/* Selected Series Standings */}
        <div className="panel space-y-3">
          {activeSeries ? (
            <div className="flex items-center justify-between gap-2 flex-wrap pb-2 border-b border-[var(--line)]">
              <div>
                <div className="flex items-center gap-2">
                  <span
                    className={`mono text-[11px] font-bold px-2 py-0.5 rounded ${
                      TIER_COLORS[activeSeries.license_tier] || 'bg-slate-600 text-white'
                    }`}
                  >
                    CLASS {activeSeries.license_tier}
                  </span>
                  <span className="mono text-xs text-[var(--muted)]">
                    {world.selected_year} Season · {activeSeries.grid_size} Drivers · {activeSeries.rounds_completed}/{activeSeries.typical_rounds} rounds completed
                  </span>
                </div>
                <h2 className="text-2xl font-bold m-0 mt-1">{activeSeries.series_name}</h2>
              </div>
              <span className="mono text-xs text-[var(--muted)]">
                Click any driver for Career Profile
              </span>
            </div>
          ) : null}

          <div className="overflow-x-auto max-h-[540px] overflow-y-auto">
            <table className="results">
              <thead>
                <tr>
                  <th className="num">Pos</th>
                  <th>#</th>
                  <th>Driver</th>
                  <th>Nat</th>
                  <th className="num">Age</th>
                  <th className="num">Skill</th>
                  <th className="num">Wins</th>
                  <th className="num">Pods</th>
                  <th className="num">Pts</th>
                </tr>
              </thead>
              <tbody>
                {(world.standings || []).map((r) => {
                  const colors = (r.livery_hex || '#e8521a,#ffffff,#141921').split(',')
                  return (
                    <tr
                      key={r.driver_id}
                      onClick={() => openDriverProfile(r.driver_id)}
                      className="cursor-pointer hover:bg-[var(--panel2)] transition"
                    >
                      <td className="num mono font-bold">{r.position}</td>
                      <td className="mono text-xs text-[var(--muted)]">#{r.car_number}</td>
                      <td>
                        <span className="inline-flex items-center gap-2">
                          <DriverAvatar name={r.full_name} size="sm" />
                          <DriverCarIcon
                            colors={colors}
                            discipline={activeSeries?.discipline === 'formula' ? 'Road' : 'Road'}
                          />
                          <b className="underline decoration-dotted underline-offset-2">
                            {r.full_name}
                          </b>
                          {r.career_titles > 0 && (
                            <span className="mono text-[10px] text-amber-600 font-bold">
                              🏆×{r.career_titles}
                            </span>
                          )}
                        </span>
                      </td>
                      <td className="mono text-xs text-[var(--muted)]">{r.nationality}</td>
                      <td className="num mono text-xs">{r.age}</td>
                      <td className="num mono text-xs">{Math.round(r.skill)}</td>
                      <td className="num mono">{r.wins}</td>
                      <td className="num mono">{r.podiums}</td>
                      <td className="num mono font-bold">{r.points}</td>
                    </tr>
                  )
                })}
              </tbody>
            </table>
          </div>
        </div>
      </div>
      )}

      {/* World Motorsport News & Off-Season Transfers */}
      {world.news?.length > 0 && (
        <div className="panel space-y-2">
          <h3 className="text-xl font-bold m-0">World Motorsport News &amp; Transfers</h3>
          <div className="space-y-1.5 max-h-56 overflow-y-auto">
            {world.news.map((n) => (
              <div
                key={n.id}
                className="flex items-center justify-between gap-3 text-sm py-1.5 border-b border-[var(--line-soft)] last:border-0"
              >
                <div className="flex items-center gap-2">
                  <span className="mono text-[11px] font-bold text-[var(--muted)]">
                    {n.season_year}
                  </span>
                  <span className="tag todo text-[10px]">{n.category}</span>
                  <span>{n.headline}</span>
                </div>
                {n.driver_id && (
                  <button
                    type="button"
                    className="btn ghost small shrink-0"
                    onClick={() => openDriverProfile(n.driver_id)}
                  >
                    Profile
                  </button>
                )}
              </div>
            ))}
          </div>
        </div>
      )}

      {/* Driver Career Profile Modal */}
      {(driverModal || loadingDriver) && (
        <div className="fixed inset-0 z-50 bg-black/60 flex items-center justify-center p-4">
          <div className="panel max-w-2xl w-full max-h-[85vh] overflow-y-auto space-y-4">
            {loadingDriver || !driverModal ? (
              <div className="text-sm text-[var(--muted)]">Loading driver profile...</div>
            ) : (
              <>
                <div className="flex items-start justify-between gap-3">
                  <div className="flex items-center gap-4">
                    <DriverAvatar name={driverModal.driver.full_name} size="lg" />
                    <div>
                      <div className="flex items-center gap-2 mb-1">
                      <span
                        className={`mono text-xs font-bold px-2 py-0.5 rounded ${
                          TIER_COLORS[driverModal.driver.current_tier] || 'bg-slate-600 text-white'
                        }`}
                      >
                        CLASS {driverModal.driver.current_tier}
                      </span>
                      <span className="mono text-xs text-[var(--muted)]">
                        {driverModal.driver.nationality} · Age {driverModal.driver.age} · #{driverModal.driver.car_number}
                        {driverModal.driver.driving_style ? ` · ${driverModal.driver.driving_style}` : ''}
                        {driverModal.driver.status === 'retired'
                          ? ` · Retired (${driverModal.driver.retired_year})`
                          : ''}
                      </span>
                    </div>
                    <h3 className="text-3xl font-bold m-0">{driverModal.driver.full_name}</h3>
                    <div className="text-sm text-[var(--muted)]">
                      Current Series: <b>{driverModal.driver.assigned_series_name}</b>
                    </div>
                    </div>
                  </div>
                  <button
                    type="button"
                    className="btn ghost small"
                    onClick={() => setDriverModal(null)}
                  >
                    Close
                  </button>
                </div>

                {/* Career Stats Strip */}
                <div className="grid grid-cols-3 sm:grid-cols-6 gap-2 text-center">
                  {[
                    ['Skill', Math.round(driverModal.driver.skill)],
                    ['Potential', Math.round(driverModal.driver.potential)],
                    ['Starts', driverModal.driver.career_starts],
                    ['Wins', driverModal.driver.career_wins],
                    ['Podiums', driverModal.driver.career_podiums],
                    ['Titles', driverModal.driver.career_titles],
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
                {driverModal.head_to_head?.races_together > 0 && (
                  <div className="p-3 rounded-lg bg-[var(--panel2)] border border-[var(--line)] flex items-center justify-between text-sm">
                    <b>Head-to-Head vs You</b>
                    <span className="mono">
                      {driverModal.head_to_head.races_together} races · You ahead{' '}
                      <b className="text-[var(--green)]">
                        {driverModal.head_to_head.player_ahead}
                      </b>{' '}
                      — {driverModal.driver.full_name} ahead{' '}
                      <b className="text-[var(--red)]">
                        {driverModal.head_to_head.driver_ahead}
                      </b>
                    </span>
                  </div>
                )}

                {/* Season-by-Season History */}
                <div>
                  <h4 className="cond text-lg font-bold mb-2">Career History</h4>
                  {driverModal.history.length === 0 ? (
                    <div className="text-xs text-[var(--muted)]">
                      Debut season ({driverModal.driver.debut_year}) in progress — completed season records appear here after Advance Year.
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
                        {driverModal.history.map((h) => (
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
            )}
          </div>
        </div>
      )}
    </section>
  )
}
