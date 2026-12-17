import React from 'react'

const PALETTE = [
  '#e63329',
  '#f5a623',
  '#2fbf71',
  '#8e6cc8',
  '#e2713a',
  '#38bdf8',
  '#f472b6',
  '#a3e635',
]

function colorFor(driverName, isPlayer, idx) {
  if (isPlayer) return '#3d9bdc'
  return PALETTE[idx % PALETTE.length]
}

export function fmtLapSec(sec) {
  if (!sec || sec <= 0) return '—'
  const m = Math.floor(sec / 60)
  const s = sec - m * 60
  return `${m}:${s < 10 ? '0' : ''}${s.toFixed(3)}`
}

export function IncidentBarChart({ rows = [], title = 'Incidents — All Cars' }) {
  const top = rows.slice(0, 12)
  if (!top.length) return null
  const W = 520
  const H = 130
  const base = 104
  const maxV = Math.max(1, ...top.map((r) => r.incidents || 0))
  const bw = W / top.length

  return (
    <div className="mt-3">
      <div className="mono text-[11px] uppercase tracking-wider text-[var(--faint)] mb-1">
        {title}
      </div>
      <svg viewBox={`0 0 ${W} ${H}`} className="w-full h-auto block">
        <line x1="0" y1={base} x2={W} y2={base} stroke="var(--line)" strokeWidth="1" />
        {top.map((d, i) => {
          const v = d.incidents || 0
          const h = (v / maxV) * 76
          const x = i * bw + bw * 0.2
          const w = bw * 0.6
          const col = colorFor(d.driver_name, d.is_player, i)
          return (
            <g key={`${d.driver_name}-${i}`}>
              <rect
                x={x}
                y={base - Math.max(h, 2)}
                width={w}
                height={Math.max(h, 2)}
                rx="2"
                fill={col}
              />
              <text
                x={i * bw + bw / 2}
                y={base - Math.max(h, 2) - 4}
                fill="var(--ink)"
                fontSize="9"
                textAnchor="middle"
                fontFamily="IBM Plex Mono"
              >
                {v}x
              </text>
              <text
                x={i * bw + bw / 2}
                y={base + 14}
                fill="var(--muted)"
                fontSize="8"
                textAnchor="middle"
                fontFamily="IBM Plex Mono"
              >
                {(d.driver_name || '').split(' ').slice(-1)[0].slice(0, 6)}
              </text>
            </g>
          )
        })}
      </svg>
    </div>
  )
}

export function BestLapBarChart({ rows = [], title = 'Best Lap — Top Cars' }) {
  const valid = rows.filter((r) => r.best_lap_ms && r.best_lap_ms > 0).slice(0, 10)
  if (!valid.length) return null
  const secs = valid.map((r) => r.best_lap_ms / 1000)
  const minS = Math.min(...secs) - 0.5
  const maxS = Math.max(...secs) + 0.5
  const W = 520
  const rowH = 22
  const H = valid.length * rowH + 6
  const labelW = 115
  const valW = 62

  return (
    <div className="mt-3">
      <div className="mono text-[11px] uppercase tracking-wider text-[var(--faint)] mb-1">
        {title}
      </div>
      <svg viewBox={`0 0 ${W} ${H}`} className="w-full h-auto block">
        {valid.map((d, i) => {
          const sec = d.best_lap_ms / 1000
          const y = i * rowH + 3
          const w = Math.max(
            6,
            ((sec - minS) / Math.max(0.1, maxS - minS)) * (W - labelW - valW)
          )
          const col = colorFor(d.driver_name, d.is_player, i)
          return (
            <g key={`${d.driver_name}-${i}`}>
              <text
                x="0"
                y={y + 13}
                fill={d.is_player ? 'var(--ink)' : 'var(--muted)'}
                fontSize="10"
                fontFamily="IBM Plex Mono"
              >
                {d.driver_name.slice(0, 14)}
              </text>
              <rect x={labelW} y={y + 3} width={w} height="11" rx="2" fill={col} />
              <text
                x={labelW + w + 6}
                y={y + 13}
                fill="var(--ink)"
                fontSize="10"
                fontFamily="IBM Plex Mono"
              >
                {fmtLapSec(sec)}
              </text>
            </g>
          )
        })}
      </svg>
    </div>
  )
}

export function LapTelemetryCharts({ telemetry = [] }) {
  if (!telemetry.length) return null

  const byDriver = {}
  const lapsSet = new Set()
  const playerIncMarkers = []

  let prevPlayerInc = 0
  telemetry.forEach((rec) => {
    const lap = rec.lap_number
    lapsSet.add(lap)
    if (!byDriver[rec.driver_name]) {
      byDriver[rec.driver_name] = {
        driver_name: rec.driver_name,
        is_player: Boolean(rec.is_player),
        laps: {},
      }
    }
    byDriver[rec.driver_name].laps[lap] = rec
    if (rec.is_player && rec.player_incidents_cumulative != null) {
      if (rec.player_incidents_cumulative > prevPlayerInc) {
        playerIncMarkers.push({
          lap,
          delta: rec.player_incidents_cumulative - prevPlayerInc,
          total: rec.player_incidents_cumulative,
        })
        prevPlayerInc = rec.player_incidents_cumulative
      }
    }
  })

  const laps = Array.from(lapsSet).sort((a, b) => a - b)
  const drivers = Object.values(byDriver).slice(0, 8)
  if (!laps.length || !drivers.length) return null

  const lapTimes = telemetry
    .map((r) => r.lap_time_sec)
    .filter((v) => v != null && v > 0)
  const yMinLap = lapTimes.length ? Math.floor(Math.min(...lapTimes) - 1) : 60
  const yMaxLap = lapTimes.length ? Math.ceil(Math.max(...lapTimes) + 1) : 120

  const maxPos = Math.max(
    2,
    ...telemetry.map((r) => r.running_position || 1)
  )

  const W = 520
  const H = 160
  const L = 34
  const R = 10
  const T = 10
  const B = 22
  const X = (idx) =>
    laps.length === 1 ? (L + W - R) / 2 : L + (idx * (W - L - R)) / (laps.length - 1)
  const YLap = (v) =>
    T + ((v - yMinLap) / Math.max(1, yMaxLap - yMinLap)) * (H - T - B)
  const YPos = (p) =>
    T + ((p - 1) / Math.max(1, maxPos - 1)) * (H - T - B)

  return (
    <div className="space-y-4 mt-4">
      {lapTimes.length > 0 && (
        <div>
          <div className="mono text-[11px] uppercase tracking-wider text-[var(--faint)] mb-1">
            Lap Times by Lap — All Cars (seconds)
          </div>
          <svg viewBox={`0 0 ${W} ${H}`} className="w-full h-auto block">
            {[0, 1, 2, 3].map((g) => {
              const gv = yMinLap + ((yMaxLap - yMinLap) * g) / 3
              const gy = YLap(gv)
              return (
                <g key={g}>
                  <line x1={L} y1={gy} x2={W - R} y2={gy} stroke="var(--line-soft)" strokeWidth="1" />
                  <text x="2" y={gy + 3} fill="var(--faint)" fontSize="8" fontFamily="IBM Plex Mono">
                    {gv.toFixed(0)}s
                  </text>
                </g>
              )
            })}
            {laps.map((lap, i) => (
              <text
                key={lap}
                x={X(i)}
                y={H - 5}
                fill="var(--faint)"
                fontSize="8"
                textAnchor="middle"
                fontFamily="IBM Plex Mono"
              >
                L{lap}
              </text>
            ))}
            {drivers.map((d, dIdx) => {
              const pts = laps
                .map((lap, i) => {
                  const rec = d.laps[lap]
                  if (!rec || !rec.lap_time_sec) return null
                  return `${X(i).toFixed(1)},${YLap(rec.lap_time_sec).toFixed(1)}`
                })
                .filter(Boolean)
                .join(' ')
              if (!pts) return null
              return (
                <polyline
                  key={d.driver_name}
                  points={pts}
                  fill="none"
                  stroke={colorFor(d.driver_name, d.is_player, dIdx)}
                  strokeWidth={d.is_player ? '2.8' : '1.8'}
                />
              )
            })}
          </svg>
        </div>
      )}

      <div>
        <div className="mono text-[11px] uppercase tracking-wider text-[var(--faint)] mb-1">
          Running Order by Lap (with Player Incident Markers)
        </div>
        <svg viewBox={`0 0 ${W} ${H}`} className="w-full h-auto block">
          {[1, Math.ceil(maxPos / 2), maxPos].map((p) => {
            const gy = YPos(p)
            return (
              <g key={p}>
                <line x1={L} y1={gy} x2={W - R} y2={gy} stroke="var(--line-soft)" strokeWidth="1" />
                <text x="2" y={gy + 3} fill="var(--faint)" fontSize="8" fontFamily="IBM Plex Mono">
                  P{p}
                </text>
              </g>
            )
          })}
          {drivers.map((d, dIdx) => {
            const pts = laps
              .map((lap, i) => {
                const rec = d.laps[lap]
                if (!rec || !rec.running_position) return null
                return `${X(i).toFixed(1)},${YPos(rec.running_position).toFixed(1)}`
              })
              .filter(Boolean)
              .join(' ')
            if (!pts) return null
            return (
              <polyline
                key={d.driver_name}
                points={pts}
                fill="none"
                stroke={colorFor(d.driver_name, d.is_player, dIdx)}
                strokeWidth={d.is_player ? '2.8' : '1.8'}
              />
            )
          })}
          {playerIncMarkers.map((m) => {
            const i = laps.indexOf(m.lap)
            if (i < 0) return null
            return (
              <g key={`inc-${m.lap}`}>
                <circle cx={X(i)} cy={T + 6} r="5" fill="#f5a623" />
                <text
                  x={X(i)}
                  y={T + 9}
                  fill="#0c0e11"
                  fontSize="7"
                  fontWeight="bold"
                  textAnchor="middle"
                  fontFamily="IBM Plex Mono"
                >
                  +{m.delta}x
                </text>
              </g>
            )
          })}
        </svg>
        <div className="flex gap-3 flex-wrap text-xs text-[var(--muted)] mt-1">
          {drivers.map((d, dIdx) => (
            <span key={d.driver_name} className="flex items-center gap-1">
              <i
                className="inline-block w-3 h-1 rounded"
                style={{ background: colorFor(d.driver_name, d.is_player, dIdx) }}
              />
              {d.is_player ? `${d.driver_name} (You)` : d.driver_name}
            </span>
          ))}
        </div>
      </div>
    </div>
  )
}

export function AiSkillLapChart({ curve, title = 'AI Skill % vs. Best Lap Time' }) {
  const pts = curve?.points || []
  const hasPlayer = curve?.player_best_ms && curve.player_best_ms > 0
  if (pts.length === 0 && !hasPlayer) {
    return (
      <div className="mt-3 text-xs text-[var(--muted)]">
        Complete at least one race with lap times to plot the AI Skill % vs. Lap Time curve.
      </div>
    )
  }

  const W = 540
  const H = 200
  const L = 54
  const R = 20
  const T = 16
  const B = 28

  const allSkills = pts.map((p) => p.ai_skill)
  if (curve?.player_est_skill != null) allSkills.push(curve.player_est_skill)
  const rawMinX = allSkills.length ? Math.min(...allSkills) : 40
  const rawMaxX = allSkills.length ? Math.max(...allSkills) : 80
  const minX = Math.max(1, Math.floor(rawMinX - 3))
  const maxX = Math.min(125, Math.ceil(rawMaxX + 3))

  const allSec = pts.map((p) => p.best_lap_ms / 1000)
  if (hasPlayer) allSec.push(curve.player_best_ms / 1000)
  const minS = Math.min(...allSec) - 0.3
  const maxS = Math.max(...allSec) + 0.3

  const X = (skill) =>
    L + ((skill - minX) / Math.max(1, maxX - minX)) * (W - L - R)
  // Faster lap times sit lower (just like iRacing Series Insights pace curve)
  const Y = (sec) =>
    H - B - ((sec - minS) / Math.max(0.2, maxS - minS)) * (H - T - B)

  const midX = Math.round((minX + maxX) / 2)
  const yTicks = [minS, (minS + maxS) / 2, maxS]

  return (
    <div className="mt-3">
      <div className="flex items-center justify-between gap-2 flex-wrap mb-1">
        <span className="mono text-[11px] uppercase tracking-wider text-[var(--faint)]">
          {title}
        </span>
        {hasPlayer && (
          <span className="mono text-[11px] text-[var(--ink)]">
            Your Best: <b>{fmtLapSec(curve.player_best_ms / 1000)}</b>
            {curve.player_est_skill != null && (
              <> · Pace equiv: <b className="text-[#3d9bdc]">{curve.player_est_skill}% AI</b></>
            )}
          </span>
        )}
      </div>

      <svg viewBox={`0 0 ${W} ${H}`} className="w-full h-auto block">
        <line x1={L} y1={T} x2={L} y2={H - B} stroke="var(--line)" strokeWidth="1" />
        <line x1={L} y1={H - B} x2={W - R} y2={H - B} stroke="var(--line)" strokeWidth="1" />

        {yTicks.map((s, idx) => {
          const gy = Y(s)
          return (
            <g key={idx}>
              <line x1={L} y1={gy} x2={W - R} y2={gy} stroke="var(--line-soft)" strokeWidth="1" />
              <text
                x={L - 6}
                y={gy + 3}
                fill="var(--faint)"
                fontSize="8"
                textAnchor="end"
                fontFamily="IBM Plex Mono"
              >
                {fmtLapSec(s)}
              </text>
            </g>
          )
        })}

        {[minX, midX, maxX].map((sk) => (
          <text
            key={sk}
            x={X(sk)}
            y={H - 8}
            fill="var(--faint)"
            fontSize="8"
            textAnchor="middle"
            fontFamily="IBM Plex Mono"
          >
            {sk}% AI
          </text>
        ))}

        {/* Fitted AI pace trendline */}
        {curve?.trend && (
          <line
            x1={X(curve.trend.x1)}
            y1={Y(curve.trend.y1_ms / 1000)}
            x2={X(curve.trend.x2)}
            y2={Y(curve.trend.y2_ms / 1000)}
            stroke="#e8521a"
            strokeWidth="2"
            strokeDasharray="4 3"
          />
        )}

        {/* Horizontal dashed reference for Player's best lap */}
        {hasPlayer && (
          <line
            x1={L}
            y1={Y(curve.player_best_ms / 1000)}
            x2={W - R}
            y2={Y(curve.player_best_ms / 1000)}
            stroke="#3d9bdc"
            strokeWidth="1.5"
            strokeDasharray="3 3"
          />
        )}

        {/* AI scatter points */}
        {pts.map((p, i) => (
          <circle
            key={`${p.driver_name}-${i}`}
            cx={X(p.ai_skill)}
            cy={Y(p.best_lap_ms / 1000)}
            r="3.8"
            fill="#e8521a"
            fillOpacity="0.78"
            stroke="var(--panel)"
            strokeWidth="1"
          >
            <title>
              {`${p.driver_name} (P${p.position}) · ${p.ai_skill}% AI · ${fmtLapSec(p.best_lap_ms / 1000)}`}
            </title>
          </circle>
        ))}

        {/* Player highlighted star/dot on curve */}
        {hasPlayer && (
          <circle
            cx={X(curve.player_est_skill ?? midX)}
            cy={Y(curve.player_best_ms / 1000)}
            r="6"
            fill="#3d9bdc"
            stroke="#ffffff"
            strokeWidth="2"
          >
            <title>
              {`You (${curve.player_name || 'Player'}) · ${fmtLapSec(curve.player_best_ms / 1000)}${
                curve.player_est_skill != null ? ` (~${curve.player_est_skill}% AI)` : ''
              }`}
            </title>
          </circle>
        )}
      </svg>

      <div className="flex items-center justify-between text-[11px] text-[var(--muted)] mt-1 flex-wrap gap-2">
        <div className="flex items-center gap-4">
          <span className="flex items-center gap-1.5">
            <span className="inline-block w-2.5 h-2.5 rounded-full bg-[#e8521a]" />
            AI Opponents ({pts.length}) &amp; Pace Curve
          </span>
          {hasPlayer && (
            <span className="flex items-center gap-1.5">
              <span className="inline-block w-2.5 h-2.5 rounded-full bg-[#3d9bdc]" />
              Your Best Lap
            </span>
          )}
        </div>
        <span className="mono text-[10px] text-[var(--faint)]">
          Hover any point for driver lap &amp; AI skill %
        </span>
      </div>
    </div>
  )
}
