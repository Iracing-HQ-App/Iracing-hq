import React, { useEffect, useState } from 'react'
import { api } from '../api.js'
import TrackMapSvg from './TrackMapSvg.jsx'
import CarGraphic from './CarGraphic.jsx'
import DriverCarIcon from './DriverCarIcon.jsx'
import DriverAvatar from './DriverAvatar.jsx'

function fmtDriverLabel(name, isPlayer) {
  if (!isPlayer) return name
  if (!name || name.trim().toLowerCase() === 'you') return 'You'
  return `${name} (You)`
}

const SERIES_COLORS = ['#e63329', '#f5a623', '#3d9bdc', '#2fbf71', '#8e6cc8', '#e2713a']

function PointsProgressionChart({ roundsScored = [], progression = [] }) {
  if (!roundsScored.length || !progression.length) return null
  const W = 560
  const H = 150
  const L = 34
  const R = 14
  const T = 12
  const B = 22
  const maxPts = Math.max(
    10,
    ...progression.flatMap((s) => s.values || [0])
  )
  const n = roundsScored.length
  const X = (i) => (n === 1 ? (L + W - R) / 2 : L + (i * (W - L - R)) / (n - 1))
  const Y = (v) => H - B - (v / maxPts) * (H - T - B)

  return (
    <div className="mt-4">
      <svg viewBox={`0 0 ${W} ${H}`} className="w-full h-auto block">
        <line x1={L} y1={T} x2={L} y2={H - B} stroke="var(--line)" strokeWidth="1" />
        <line x1={L} y1={H - B} x2={W - R} y2={H - B} stroke="var(--line)" strokeWidth="1" />
        {roundsScored.map((rn, idx) => (
          <text
            key={rn}
            x={X(idx)}
            y={H - 5}
            fill="var(--faint)"
            fontSize="10"
            textAnchor="middle"
            fontFamily="IBM Plex Mono"
          >
            R{rn}
          </text>
        ))}
        {progression.map((s, sIdx) => {
          const color = s.is_player
            ? '#3d9bdc'
            : SERIES_COLORS[sIdx % SERIES_COLORS.length]
          const pts = (s.values || [])
            .map((v, i) => `${X(i).toFixed(1)},${Y(v).toFixed(1)}`)
            .join(' ')
          return (
            <polyline
              key={s.driver_name}
              points={pts}
              fill="none"
              stroke={color}
              strokeWidth={s.is_player ? '3' : '2'}
            />
          )
        })}
      </svg>
      <div className="flex gap-4 flex-wrap text-xs text-[var(--muted)] mt-2">
        {progression.map((s, sIdx) => {
          const color = s.is_player
            ? '#3d9bdc'
            : SERIES_COLORS[sIdx % SERIES_COLORS.length]
          return (
            <span key={s.driver_name} className="flex items-center gap-1.5">
              <i
                className="inline-block w-3.5 h-1 rounded"
                style={{ background: color }}
              />
              {s.is_player ? `${s.driver_name} (You)` : s.driver_name}
            </span>
          )
        })}
      </div>
    </div>
  )
}

export default function HubView({ championshipId, onBack, onOpenWeekend, onDeleted }) {
  const [data, setData] = useState(null)
  const [loading, setLoading] = useState(true)
  const [standingsTab, setStandingsTab] = useState('overall') // overall | my_class | all_classes
  const [showDeleteConfirm, setShowDeleteConfirm] = useState(false)
  const [deleting, setDeleting] = useState(false)
  const [relinkMsg, setRelinkMsg] = useState('')
  const [relinking, setRelinking] = useState(false)

  useEffect(() => {
    setLoading(true)
    api
      .getChampionship(championshipId)
      .then((res) => setData(res))
      .finally(() => setLoading(false))
  }, [championshipId])

  if (loading || !data) {
    return <div className="text-sm text-[var(--muted)]">Loading championship...</div>
  }

  const {
    championship: c,
    rounds,
    standings,
    class_standings = [],
    team_standings = [],
    teammate_h2h = null,
    rounds_scored,
    progression,
    reports,
  } = data
  const isMulticlass = Boolean(c.is_multiclass) || class_standings.length > 1
  const myClassGroup =
    class_standings.find((g) => g.is_user_class) || class_standings[0] || null
  const nextRound = rounds.find((r) => r.status !== 'completed') || rounds[rounds.length - 1]
  const completedCount = rounds.filter((r) => r.status === 'completed').length
  const playerRow = standings.find((s) => s.is_player)

  const handleConfirmDelete = async () => {
    setDeleting(true)
    try {
      await api.deleteChampionship(championshipId)
      setShowDeleteConfirm(false)
      if (onDeleted) onDeleted()
      else onBack()
    } finally {
      setDeleting(false)
    }
  }

  const handleRelinkPaints = async () => {
    setRelinking(true)
    setRelinkMsg('')
    try {
      const res = await api.relinkChampionshipPaints(championshipId)
      setRelinkMsg(
        `Paints relinked: ${res.exact_matches} exact, ${res.pool_matches} car-pool, ${res.hex_fallbacks} hex fallback.`
      )
    } catch (err) {
      setRelinkMsg(`Relink failed: ${err.message}`)
    } finally {
      setRelinking(false)
    }
  }

  const leaderRow = standings[0] || null
  const remainingRounds = Math.max(0, rounds.length - completedCount)

  return (
    <section className="flex flex-col gap-gutter-lg">
      {/* Stitch Championship Standings Header Banner */}
      <section className="bg-surface-container border border-outline-variant rounded p-gutter-xl">
        <div className="flex flex-col lg:flex-row lg:items-center justify-between gap-gutter-xl">
          <div className="flex flex-col gap-gutter-sm min-w-0">
            <div className="flex flex-wrap items-center gap-gutter-sm">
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

              <span className="inline-flex items-center px-gutter-md py-gutter-xs rounded-xs bg-surface-container-high text-on-surface border border-outline font-label text-label-sm uppercase">
                {c.car_name} · {c.season_year}
              </span>

              <span className="font-mono text-mono-sm text-on-surface-variant uppercase tabular-nums">
                After {completedCount} of {rounds.length} Rounds
              </span>
            </div>

            <h1 className="font-headline text-display-lg-mobile lg:text-display-lg uppercase tracking-wide text-on-surface m-0">
              {c.name}
            </h1>
            <p className="text-body-sm text-on-surface-variant m-0">
              {nextRound && nextRound.status !== 'completed'
                ? `Next Event: Round ${nextRound.round_number} · ${nextRound.track_name} (${nextRound.round_date})`
                : `Season Complete · ${completedCount} of ${rounds.length} rounds scored`}
            </p>
          </div>

          <div className="flex flex-wrap items-center gap-gutter-sm shrink-0">
            {standings.length > 0 && (
              <div
                className="inline-flex rounded-sm bg-surface p-1 border border-outline-variant"
                role="tablist"
                aria-label="Standings category"
              >
                {[
                  ['overall', `Drivers (${standings.length})`],
                  ...(isMulticlass
                    ? [
                        ['my_class', 'My Class'],
                        ['all_classes', 'All Classes'],
                      ]
                    : []),
                  ...(team_standings.length > 0 ? [['teams', `Teams (${team_standings.length})`]] : []),
                ].map(([id, label]) => (
                  <button
                    key={id}
                    type="button"
                    role="tab"
                    aria-selected={standingsTab === id}
                    onClick={() => setStandingsTab(id)}
                    className={`px-gutter-md py-gutter-xs rounded-xs font-label text-label-sm uppercase transition-colors cursor-pointer ${
                      standingsTab === id
                        ? 'bg-surface-container-high text-on-surface border border-outline'
                        : 'text-on-surface-variant hover:text-on-surface border border-transparent'
                    }`}
                  >
                    {label}
                  </button>
                ))}
              </div>
            )}

            {nextRound && (
              <button
                type="button"
                onClick={() => onOpenWeekend(nextRound.id)}
                className="inline-flex items-center justify-center gap-gutter-sm px-gutter-xl py-gutter-sm rounded-sm bg-primary text-on-primary hover:bg-primary-hover transition-colors cursor-pointer uppercase font-headline font-bold text-label-lg"
              >
                <span>
                  {nextRound.status === 'completed'
                    ? `View Round ${nextRound.round_number}`
                    : `Next: Round ${nextRound.round_number}`}
                </span>
                <span className="material-symbols-outlined text-[18px]" aria-hidden="true">
                  arrow_forward
                </span>
              </button>
            )}

            <button
              type="button"
              disabled={relinking}
              onClick={handleRelinkPaints}
              title="Relink Trading Paints liveries"
              className="inline-flex items-center justify-center px-gutter-md py-gutter-sm rounded-sm bg-surface-container-high text-on-surface-variant border border-outline-variant hover:text-on-surface hover:bg-surface-hover transition-colors cursor-pointer font-body text-body-sm"
            >
              {relinking ? 'Relinking...' : 'Relink Paints'}
            </button>
            <button
              type="button"
              onClick={() => setShowDeleteConfirm(true)}
              title="Delete Championship"
              className="inline-flex items-center justify-center w-9 h-9 rounded-sm bg-surface-container-high text-on-surface-variant border border-outline-variant hover:text-primary hover:border-primary transition-colors cursor-pointer"
            >
              <span className="material-symbols-outlined text-[18px]" aria-hidden="true">
                delete
              </span>
            </button>
          </div>
        </div>
        {relinkMsg && (
          <div className="mt-gutter-sm font-mono text-mono-sm text-success">{relinkMsg}</div>
        )}
      </section>

      {/* Stitch 3 Summary KPI Cards */}
      <section aria-label="Championship Leaders Summary" className="grid grid-cols-1 md:grid-cols-3 gap-gutter-lg items-stretch">
        <article className="bg-surface-container border border-outline-variant rounded p-gutter-lg flex flex-col justify-between gap-gutter-md h-full">
          <div className="flex items-center justify-between">
            <span className="font-mono text-mono-sm text-on-surface-variant uppercase">
              CHAMPIONSHIP LEADER
            </span>
            <span className="font-mono text-mono-sm text-success uppercase">P1</span>
          </div>
          <div className="flex items-center justify-between gap-gutter-md">
            <div className="min-w-0">
              <span className="font-headline text-headline-lg uppercase text-on-surface block truncate">
                {leaderRow ? leaderRow.driver_name : 'Season Ready'}
              </span>
              <span className="font-mono text-mono-sm text-on-surface-variant">
                {leaderRow ? `${c.car_name}` : 'Complete Round 1'}
              </span>
            </div>
            <div className="text-right shrink-0">
              <span className="font-headline text-headline-lg text-on-surface tabular-nums block">
                {leaderRow ? `${leaderRow.points} PTS` : '0 PTS'}
              </span>
              <span className="font-mono text-mono-sm text-success tabular-nums">
                {leaderRow ? `${leaderRow.wins} WIN${leaderRow.wins === 1 ? '' : 'S'}` : '—'}
              </span>
            </div>
          </div>
        </article>

        <article className="bg-surface-container border border-outline-variant rounded p-gutter-lg flex flex-col justify-between gap-gutter-md h-full">
          <div className="flex items-center justify-between">
            <span className="font-mono text-mono-sm text-on-surface-variant uppercase">
              YOUR STANDING
            </span>
            <span className="px-gutter-xs py-0.5 rounded-xs bg-surface text-on-primary-container border border-primary font-mono text-mono-sm uppercase">
              YOU
            </span>
          </div>
          <div className="flex items-center justify-between gap-gutter-md">
            <div className="min-w-0">
              <span className="font-headline text-headline-lg uppercase text-on-surface block truncate">
                {playerRow ? playerRow.driver_name : 'Not Yet Scored'}
              </span>
              <span className="font-mono text-mono-sm text-on-surface-variant">
                {playerRow ? `${playerRow.wins} Win${playerRow.wins === 1 ? '' : 's'}` : 'Grid Ready'}
              </span>
            </div>
            <div className="text-right shrink-0">
              <span className="font-headline text-headline-lg text-on-surface tabular-nums block">
                {playerRow ? `${playerRow.points} PTS` : '—'}
              </span>
              <span className="font-mono text-mono-sm text-warning tabular-nums">
                {playerRow ? `P${playerRow.position} · ${playerRow.gap}` : '—'}
              </span>
            </div>
          </div>
        </article>

        <article className="bg-surface-container border border-outline-variant rounded p-gutter-lg flex flex-col justify-between gap-gutter-md h-full">
          <div className="flex items-center justify-between">
            <span className="font-mono text-mono-sm text-on-surface-variant uppercase">
              NEXT ROUND
            </span>
            <span className="font-mono text-mono-sm text-on-surface-variant uppercase tabular-nums">
              {remainingRounds} LEFT
            </span>
          </div>
          <div className="flex items-center justify-between gap-gutter-md">
            <div className="min-w-0">
              <span className="font-headline text-headline-lg uppercase text-on-surface block truncate">
                {nextRound ? nextRound.track_name : 'Complete'}
              </span>
              <span className="font-mono text-mono-sm text-on-surface-variant tabular-nums">
                {nextRound
                  ? `${nextRound.round_date} · ${
                      nextRound.race_type === 'distance'
                        ? `${nextRound.race_laps_calc} laps`
                        : `${nextRound.race_value} min`
                    }`
                  : `${completedCount} rounds completed`}
              </span>
            </div>
            {nextRound && (
              <div className="bg-surface border border-outline-variant rounded-sm p-1.5 shrink-0">
                <TrackMapSvg
                  trackId={nextRound.track_id}
                  svgPath={nextRound.svg_path}
                  className="w-20 h-12"
                />
              </div>
            )}
          </div>
        </article>
      </section>

      {/* Stitch Season Calendar Strip (Clickable Round Cards) */}
      <section aria-label="Season Schedule" className="bg-surface-container border border-outline-variant rounded p-gutter-lg">
        <div className="flex items-center justify-between mb-gutter-md flex-wrap gap-2">
          <div className="flex items-center gap-gutter-sm">
            <span className="w-1 h-4 bg-primary rounded-xs" aria-hidden="true" />
            <span className="font-headline text-label-lg uppercase text-on-surface">
              {c.season_year} Calendar · {rounds.length} Rounds
            </span>
          </div>
          <span className="font-mono text-mono-sm text-on-surface-variant tabular-nums">
            {completedCount} COMPLETED · {remainingRounds} REMAINING
          </span>
        </div>
        <div className="grid grid-cols-2 sm:grid-cols-4 lg:grid-cols-6 xl:grid-cols-8 gap-gutter-sm">
          {rounds.map((r) => {
            const isNext = nextRound && nextRound.id === r.id && r.status !== 'completed'
            const isDone = r.status === 'completed'
            return (
              <button
                key={r.id}
                type="button"
                onClick={() => onOpenWeekend(r.id)}
                className={`text-left p-gutter-sm rounded-sm border flex flex-col gap-gutter-xs transition-colors cursor-pointer ${
                  isNext
                    ? 'bg-surface-container-high border-primary'
                    : isDone
                      ? 'bg-surface-container-high border-outline-variant hover:border-outline'
                      : 'bg-surface border-outline-variant hover:border-outline'
                }`}
              >
                <span
                  className={`font-mono text-mono-sm uppercase truncate ${
                    isDone
                      ? 'text-success'
                      : isNext
                        ? 'text-on-primary-container'
                        : 'text-on-surface-muted'
                  }`}
                >
                  R{r.round_number} · {isDone ? r.player_finish || 'DONE' : isNext ? 'NEXT' : r.round_date}
                </span>
                <span
                  className={`font-body text-body-sm truncate ${
                    isDone || isNext ? 'text-on-surface' : 'text-on-surface-variant'
                  }`}
                >
                  {r.track_name}
                </span>
              </button>
            )
          })}
        </div>
      </section>

      {/* Full Drivers / Teams Championship Points Table */}
      <section className="bg-surface-container border border-outline-variant rounded overflow-hidden flex flex-col">
        <div className="px-gutter-xl py-gutter-md bg-surface-container-high border-b border-outline-variant flex items-center justify-between gap-gutter-md flex-wrap">
          <div className="flex items-center gap-gutter-sm">
            <span className="w-1 h-4 bg-primary rounded-xs" aria-hidden="true" />
            <h2 className="font-headline text-headline-md uppercase text-on-surface m-0">
              {standingsTab === 'teams'
                ? 'Teams Championship Standings'
                : 'Drivers Championship Standings'}
            </h2>
          </div>
          <span className="font-mono text-mono-sm text-on-surface-variant tabular-nums">
            {standings.length > 0
              ? `${c.season_year} SEASON · ${standings.length} CLASSIFIED DRIVERS`
              : 'NO ROUNDS SCORED YET'}
          </span>
        </div>

        {teammate_h2h && (
          <div className="px-gutter-xl py-gutter-sm bg-surface border-b border-outline-variant flex items-center justify-between gap-gutter-md flex-wrap">
            <div className="flex items-center gap-gutter-sm">
              <span className="font-mono text-mono-sm uppercase text-on-surface-muted">
                Teammate H2H ({teammate_h2h.team_name}):
              </span>
              <span className="font-body text-body-md text-on-surface">
                {teammate_h2h.player_name} vs {teammate_h2h.teammate_name}
              </span>
            </div>
            <div className="flex gap-gutter-lg font-mono text-mono-sm text-on-surface-variant tabular-nums">
              <span>
                Quali: <b className="text-on-surface">{teammate_h2h.quali_player}–{teammate_h2h.quali_teammate}</b>
              </span>
              <span>
                Race: <b className="text-on-surface">{teammate_h2h.race_player}–{teammate_h2h.race_teammate}</b>
              </span>
              <span>
                Pts: <b className="text-on-surface">{teammate_h2h.player_points}–{teammate_h2h.teammate_points}</b>
              </span>
            </div>
          </div>
        )}

        {standings.length === 0 ? (
          <div className="p-gutter-xl text-body-md text-on-surface-variant">
            Complete Round 1 to populate the championship standings table.
          </div>
        ) : standingsTab === 'teams' && team_standings.length > 0 ? (
          <div className="telemetry-scroll overflow-x-auto">
            <table className="w-full text-left border-collapse">
              <thead className="bg-surface-container-high border-b border-outline-variant">
                <tr>
                  <th className="py-gutter-sm px-gutter-md uppercase text-on-surface-variant font-label text-label-sm">Pos</th>
                  <th className="py-gutter-sm px-gutter-md uppercase text-on-surface-variant font-label text-label-sm">Team</th>
                  <th className="py-gutter-sm px-gutter-md uppercase text-on-surface-variant font-label text-label-sm">Drivers</th>
                  <th className="py-gutter-sm px-gutter-md uppercase text-on-surface-variant font-label text-label-sm text-right">Wins</th>
                  <th className="py-gutter-sm px-gutter-md uppercase text-on-surface-variant font-label text-label-sm text-right">Pts</th>
                  <th className="py-gutter-sm px-gutter-md uppercase text-on-surface-variant font-label text-label-sm text-right">Gap</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-outline-variant">
                {team_standings.map((t) => (
                  <tr
                    key={t.team_name}
                    className={
                      t.is_player_team
                        ? 'bg-surface-container-high border-y border-primary'
                        : 'hover:bg-surface-container-high transition-colors'
                    }
                  >
                    <td className="py-gutter-sm px-gutter-md font-mono text-mono-md text-on-surface tabular-nums">
                      {t.position}
                    </td>
                    <td className="py-gutter-sm px-gutter-md font-body text-body-md text-on-surface">
                      {t.team_name}
                      {t.is_player_team && (
                        <span className="ml-2 px-gutter-xs py-0.5 rounded-xs bg-surface text-on-primary-container border border-primary font-mono text-mono-sm uppercase">
                          YOUR TEAM
                        </span>
                      )}
                    </td>
                    <td className="py-gutter-sm px-gutter-md text-body-sm text-on-surface-variant">
                      {(t.drivers || []).join(', ')}
                    </td>
                    <td className="py-gutter-sm px-gutter-md font-mono text-mono-md text-right tabular-nums">
                      {t.wins}
                    </td>
                    <td className="py-gutter-sm px-gutter-md font-mono text-mono-lg text-on-surface text-right tabular-nums">
                      {t.points}
                    </td>
                    <td className="py-gutter-sm px-gutter-md font-mono text-mono-md text-on-surface-variant text-right tabular-nums">
                      {t.position === 1 ? '—' : `-${t.gap}`}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ) : standingsTab === 'all_classes' && isMulticlass ? (
          <div className="p-gutter-xl flex flex-col gap-gutter-lg">
            {class_standings.map((grp) => (
              <div key={grp.car_class_id} className="border border-outline-variant rounded overflow-hidden">
                <div className="px-gutter-lg py-gutter-sm bg-surface-container-high border-b border-outline-variant font-mono text-mono-sm uppercase text-on-surface">
                  {grp.class_name} {grp.is_user_class ? '· YOUR CLASS' : ''}
                </div>
                <div className="telemetry-scroll overflow-x-auto">
                  <table className="w-full text-left border-collapse">
                    <thead className="bg-surface border-b border-outline-variant">
                      <tr>
                        <th className="py-gutter-sm px-gutter-md uppercase text-on-surface-variant font-label text-label-sm">Pos</th>
                        <th className="py-gutter-sm px-gutter-md uppercase text-on-surface-variant font-label text-label-sm">Driver</th>
                        <th className="py-gutter-sm px-gutter-md uppercase text-on-surface-variant font-label text-label-sm text-right">Wins</th>
                        <th className="py-gutter-sm px-gutter-md uppercase text-on-surface-variant font-label text-label-sm text-right">Pts</th>
                        <th className="py-gutter-sm px-gutter-md uppercase text-on-surface-variant font-label text-label-sm text-right">Gap</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-outline-variant">
                      {grp.standings.slice(0, 15).map((s) => (
                        <tr
                          key={s.driver_name}
                          className={
                            s.is_player
                              ? 'bg-surface-container-high border-y border-primary'
                              : 'hover:bg-surface-container-high transition-colors'
                          }
                        >
                          <td className="py-gutter-sm px-gutter-md font-mono text-mono-md tabular-nums">
                            {s.class_position}
                          </td>
                          <td className="py-gutter-sm px-gutter-md">
                            <div className="flex items-center gap-gutter-sm">
                              <span
                                className="w-1 h-5 rounded-xs shrink-0"
                                style={{
                                  backgroundColor:
                                    s.livery_colors?.[0] ||
                                    (s.is_player ? 'var(--st-primary)' : 'var(--st-outline)'),
                                }}
                              />
                              <DriverCarIcon
                                colors={s.livery_colors}
                                carName={s.class_name || c.car_name}
                                discipline={c.discipline}
                              />
                              <span className="font-body text-body-md text-on-surface whitespace-nowrap">
                                {s.driver_name}
                              </span>
                              {s.is_player && (
                                <span className="px-gutter-xs py-0.5 rounded-xs bg-surface text-on-primary-container border border-primary font-mono text-mono-sm uppercase">
                                  YOU
                                </span>
                              )}
                            </div>
                          </td>
                          <td className="py-gutter-sm px-gutter-md font-mono text-mono-md text-right tabular-nums">
                            {s.wins}
                          </td>
                          <td className="py-gutter-sm px-gutter-md font-mono text-mono-lg text-right tabular-nums">
                            {s.points}
                          </td>
                          <td className="py-gutter-sm px-gutter-md font-mono text-mono-md text-on-surface-variant text-right tabular-nums">
                            {s.class_gap}
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </div>
            ))}
          </div>
        ) : (
          <div className="telemetry-scroll overflow-x-auto">
            <table className="w-full text-left border-collapse">
              <thead className="bg-surface-container-high border-b border-outline-variant">
                <tr>
                  <th className="py-gutter-sm px-gutter-md uppercase text-on-surface-variant font-label text-label-sm">Pos</th>
                  <th className="py-gutter-sm px-gutter-md uppercase text-on-surface-variant font-label text-label-sm">Driver</th>
                  {isMulticlass && standingsTab === 'overall' && (
                    <th className="py-gutter-sm px-gutter-md uppercase text-on-surface-variant font-label text-label-sm">Class</th>
                  )}
                  <th className="py-gutter-sm px-gutter-md uppercase text-on-surface-variant font-label text-label-sm text-right">Wins</th>
                  <th className="py-gutter-sm px-gutter-md uppercase text-on-surface-variant font-label text-label-sm text-right">Pts</th>
                  <th className="py-gutter-sm px-gutter-md uppercase text-on-surface-variant font-label text-label-sm text-right">Gap</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-outline-variant">
                {(standingsTab === 'my_class' && myClassGroup
                  ? myClassGroup.standings
                  : standings
                ).map((s) => (
                  <tr
                    key={s.driver_name}
                    className={
                      s.is_player
                        ? 'bg-surface-container-high border-y border-primary'
                        : 'hover:bg-surface-container-high transition-colors'
                    }
                  >
                    <td className="py-gutter-sm px-gutter-md font-mono text-mono-md text-on-surface tabular-nums">
                      {standingsTab === 'my_class' ? s.class_position : s.position}
                    </td>
                    <td className="py-gutter-sm px-gutter-md">
                      <div className="flex items-center gap-gutter-sm">
                        <span
                          className="w-1 h-5 rounded-xs shrink-0"
                          style={{
                            backgroundColor:
                              s.livery_colors?.[0] ||
                              (s.is_player ? 'var(--st-primary)' : 'var(--st-outline)'),
                          }}
                        />
                        <DriverAvatar name={s.driver_name} isPlayer={s.is_player} size="sm" />
                        <DriverCarIcon
                          colors={s.livery_colors}
                          carName={s.class_name || c.car_name}
                          discipline={c.discipline}
                        />
                        <span className="font-body text-body-md text-on-surface whitespace-nowrap">
                          {s.driver_name}
                        </span>
                        {s.is_player && (
                          <span className="px-gutter-xs py-0.5 rounded-xs bg-surface text-on-primary-container border border-primary font-mono text-mono-sm uppercase">
                            YOU
                          </span>
                        )}
                        {s.is_teammate && (
                          <span className="px-1.5 py-0.5 rounded-xs bg-blue-600 text-white font-mono text-[10px] uppercase">
                            Teammate
                          </span>
                        )}
                        {s.rivalry && s.rivalry.races_together >= 2 && (
                          <span className="px-1.5 py-0.5 rounded-xs bg-warning-container text-on-warning-container border border-warning font-mono text-[10px] uppercase">
                            Rival {s.rivalry.player_ahead}–{s.rivalry.driver_ahead}
                          </span>
                        )}
                      </div>
                    </td>
                    {isMulticlass && standingsTab === 'overall' && (
                      <td className="py-gutter-sm px-gutter-md font-mono text-mono-sm text-on-surface-variant">
                        {s.class_name}
                      </td>
                    )}
                    <td className="py-gutter-sm px-gutter-md font-mono text-mono-md text-on-surface text-right tabular-nums">
                      {s.wins}
                    </td>
                    <td className="py-gutter-sm px-gutter-md font-mono text-mono-lg text-on-surface text-right tabular-nums">
                      {s.points}
                    </td>
                    <td
                      className={`py-gutter-sm px-gutter-md font-mono text-mono-md text-right tabular-nums ${
                        s.is_player && s.position > 1 ? 'text-warning' : 'text-on-surface-variant'
                      }`}
                    >
                      {standingsTab === 'my_class' ? s.class_gap : s.gap}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}

        {rounds_scored && rounds_scored.length > 0 && (
          <div className="p-gutter-xl border-t border-outline-variant">
            <PointsProgressionChart roundsScored={rounds_scored} progression={progression} />
          </div>
        )}
      </section>

      {/* Race Reports */}
      {reports.length > 0 && (
        <section className="bg-surface-container border border-outline-variant rounded overflow-hidden">
          <div className="px-gutter-xl py-gutter-md bg-surface-container-high border-b border-outline-variant flex items-center gap-gutter-sm">
            <span className="w-1 h-4 bg-primary rounded-xs" aria-hidden="true" />
            <h2 className="font-headline text-headline-md uppercase text-on-surface m-0">
              Season Race Reports
            </h2>
          </div>
          <div className="divide-y divide-outline-variant">
            {reports.map((rep) => (
              <div key={rep.round_id} className="px-gutter-xl py-gutter-md">
                <div className="font-mono text-mono-sm uppercase text-on-surface-muted">
                  Round {rep.round_number} · {rep.track_name}
                </div>
                <h4 className="font-headline text-title-md uppercase text-on-surface mt-1 mb-1">
                  {rep.headline}
                </h4>
                <p className="text-body-md text-on-surface-variant m-0">{rep.body}</p>
              </div>
            ))}
          </div>
        </section>
      )}

      {/* Delete Championship Confirmation Dialog */}
      {showDeleteConfirm && (
        <div
          className="fixed inset-0 z-50 bg-black/70 flex items-center justify-center p-4"
          role="dialog"
          aria-modal="true"
          aria-labelledby="deleteChampTitle"
        >
          <div className="bg-surface-container border border-outline rounded p-gutter-xl w-full max-w-md flex flex-col gap-gutter-md">
            <h3 id="deleteChampTitle" className="font-headline text-headline-md uppercase text-on-surface m-0">
              Delete Championship?
            </h3>
            <p className="text-body-md text-on-surface-variant m-0">
              Are you sure you want to delete <b className="text-on-surface">{c.name}</b>? This will permanently remove its calendar, standings, and race reports.
            </p>
            <div className="flex justify-end gap-gutter-sm pt-gutter-xs">
              <button
                type="button"
                disabled={deleting}
                onClick={() => setShowDeleteConfirm(false)}
                className="px-gutter-lg py-gutter-xs rounded-sm bg-surface-container-high text-on-surface border border-outline cursor-pointer font-body text-body-sm"
              >
                Cancel
              </button>
              <button
                type="button"
                disabled={deleting}
                onClick={handleConfirmDelete}
                className="px-gutter-lg py-gutter-xs rounded-sm bg-primary text-on-primary hover:bg-primary-hover cursor-pointer font-headline text-label-sm uppercase"
              >
                {deleting ? 'Deleting...' : 'Yes, Delete'}
              </button>
            </div>
          </div>
        </div>
      )}
    </section>
  )
}
