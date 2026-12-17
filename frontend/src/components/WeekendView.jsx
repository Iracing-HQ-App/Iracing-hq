import React, { useEffect, useState } from 'react'
import { api } from '../api.js'
import TrackMapSvg from './TrackMapSvg.jsx'
import DriverCarIcon from './DriverCarIcon.jsx'
import DriverAvatar from './DriverAvatar.jsx'
import DriverProfileModal from './DriverProfileModal.jsx'
import { AiSkillLapChart, BestLapBarChart, IncidentBarChart, LapTelemetryCharts } from './Charts.jsx'

function fmtDriverLabel(name, isPlayer) {
  if (!isPlayer) return name
  if (!name || name.trim().toLowerCase() === 'you') return 'You'
  return `${name} (You)`
}

function fmtLapMs(ms) {
  if (!ms || ms <= 0) return '—'
  const sec = ms / 1000
  const m = Math.floor(sec / 60)
  const s = sec - m * 60
  return `${m}:${s < 10 ? '0' : ''}${s.toFixed(3)}`
}

function seededUnit(seedStr) {
  let h = 2166136261
  for (let i = 0; i < seedStr.length; i += 1) {
    h ^= seedStr.charCodeAt(i)
    h = Math.imul(h, 16777619)
  }
  return ((h >>> 0) % 10000) / 10000
}

function compassFromDeg(deg) {
  const dirs = ['N', 'NE', 'E', 'SE', 'S', 'SW', 'W', 'NW']
  const norm = ((deg % 360) + 360) % 360
  return dirs[Math.round(norm / 45) % 8]
}

function outlookForEventType(et, jitterRoll) {
  // Broad meteorological phrasing with slight deterministic uncertainty so forecasts aren't exact
  if (et === 7) {
    return jitterRoll < 0.35
      ? { icon: '🌦️', label: 'Wet Spells Expected', tone: 'wet' }
      : { icon: '🌧️', label: 'Rain Likely', tone: 'wet' }
  }
  if (et === 6) {
    if (jitterRoll < 0.25) return { icon: '🌧️', label: 'Periods of Rain', tone: 'wet' }
    if (jitterRoll > 0.78) return { icon: '⛅', label: 'Shower Risk', tone: 'risk' }
    return { icon: '🌦️', label: 'Light Rain Possible', tone: 'risk' }
  }
  if (et === 9) {
    if (jitterRoll < 0.3) return { icon: '⛅', label: 'Isolated Showers', tone: 'risk' }
    return { icon: '🌦️', label: 'Passing Showers', tone: 'risk' }
  }
  if (et === 4 || et === 5) {
    return { icon: '🌫️', label: 'Mist / Low Cloud', tone: 'cloudy' }
  }
  if (et === 3) {
    return jitterRoll < 0.35
      ? { icon: '☁️', label: 'Threatening Skies', tone: 'cloudy' }
      : { icon: '☁️', label: 'Overcast', tone: 'cloudy' }
  }
  if (et === 2) {
    return jitterRoll < 0.35
      ? { icon: '☁️', label: 'Building Cloud', tone: 'cloudy' }
      : { icon: '⛅', label: 'Variable Cloud', tone: 'dry' }
  }
  if (et === 1) {
    return jitterRoll < 0.35
      ? { icon: '☀️', label: 'Bright Intervals', tone: 'dry' }
      : { icon: '🌤️', label: 'Partly Cloudy', tone: 'dry' }
  }
  return jitterRoll < 0.25
    ? { icon: '🌤️', label: 'Mostly Sunny', tone: 'dry' }
    : { icon: '☀️', label: 'Clear & Bright', tone: 'dry' }
}

function buildImperfectForecast(roundId, weather, fallbackSummary) {
  if (!weather || typeof weather !== 'object') {
    if (!fallbackSummary) return null
    return {
      headline: fallbackSummary,
      tempRange: '—',
      rainChance: null,
      windRange: '—',
      humidityEst: '—',
      confidence: 'Low',
      blocks: [],
    }
  }

  const key = String(roundId || weather.weather_id || 'round')
  const kfs = Array.isArray(weather.keyframes) && weather.keyframes.length > 0
    ? weather.keyframes
    : Array.isArray(weather.weather_timeline?.keyframes)
      ? weather.weather_timeline.keyframes
      : []

  const ets = kfs.map((k) => Number(k.event_type ?? 1))
  const earlyEt = ets.length ? ets[0] : 1
  const midEt = ets.length ? ets[Math.floor(ets.length / 2)] : 1
  const lateEt = ets.length ? ets[ets.length - 1] : 1

  // Temperature band (+/- 2°C with slight deterministic center drift)
  const rawTemp = Number(weather.temp_value ?? 18)
  const tempDrift = Math.round((seededUnit(`${key}:td`) - 0.5) * 2) // -1, 0, or +1
  const tempLow = Math.max(2, rawTemp + tempDrift - 2)
  const tempHigh = tempLow + 4

  // Wind speed range (m/s -> km/h, jittered) + approximate compass direction
  const rawWindKmh = Math.round(Number(weather.wind_value ?? 3) * 3.6)
  const windDrift = Math.round((seededUnit(`${key}:wd`) - 0.5) * 4)
  const windLow = Math.max(0, rawWindKmh + windDrift - 3)
  const windHigh = Math.max(windLow + 5, rawWindKmh + windDrift + 4)
  const windDirJitter = (seededUnit(`${key}:wdir`) - 0.5) * 40
  const windCompass = compassFromDeg(Number(weather.wind_dir ?? 180) + windDirJitter)

  // Humidity estimate rounded to nearest 5% with slight drift
  const rawHum = Number(weather.rel_humidity ?? 55)
  const humDrift = Math.round((seededUnit(`${key}:hd`) - 0.5) * 10)
  const humEst = Math.max(15, Math.min(95, Math.round((rawHum + humDrift) / 5) * 5))

  // Rain probability (%) — intentionally imprecise, rounded to nearest 5%
  const maxWet = ets.includes(7)
    ? 7
    : ets.includes(6)
      ? 6
      : ets.includes(9)
        ? 9
        : ets.includes(3) || ets.includes(4) || ets.includes(5)
          ? 3
          : ets.includes(2)
            ? 2
            : 0

  const rJitter = seededUnit(`${key}:rain`)
  let rainChance = 5
  if (maxWet === 7) rainChance = 60 + Math.round(rJitter * 25) // 60-85%
  else if (maxWet === 6) rainChance = 40 + Math.round(rJitter * 25) // 40-65%
  else if (maxWet === 9) rainChance = 30 + Math.round(rJitter * 25) // 30-55%
  else if (maxWet === 3) rainChance = 10 + Math.round(rJitter * 20) // 10-30%
  else if (maxWet === 2) rainChance = 5 + Math.round(rJitter * 15) // 5-20%
  else rainChance = rJitter < 0.6 ? 5 : 10 // 5-10%
  rainChance = Math.round(rainChance / 5) * 5

  // Session blocks
  const pBlock = outlookForEventType(earlyEt, seededUnit(`${key}:p`))
  const qBlock = outlookForEventType(midEt, seededUnit(`${key}:q`))
  const rBlock = outlookForEventType(lateEt, seededUnit(`${key}:r`))

  const changeable = new Set([earlyEt, midEt, lateEt]).size > 1
  const confidence = changeable || maxWet === 9 || maxWet === 6 ? 'Moderate' : 'High'

  // Headline uses broad race-day outlook without spoiling exact transitions
  const headlineCondition = changeable
    ? (rainChance >= 35 ? 'Changeable · Shower Risk' : 'Changeable Skies')
    : rBlock.label

  return {
    headline: `${rBlock.icon} ${headlineCondition} · ${tempLow}–${tempHigh}°C · ${rainChance}% rain chance`,
    tempRange: `${tempLow}°C – ${tempHigh}°C`,
    rainChance,
    windRange: `${windLow}–${windHigh} km/h ${windCompass}`,
    humidityEst: `~${humEst}%`,
    confidence,
    blocks: [
      { session: 'Practice', ...pBlock },
      { session: 'Qualifying', ...qBlock },
      { session: 'Race', ...rBlock },
    ],
  }
}

function summarizeSessionWeather(weatherObj) {
  if (!weatherObj) return { icon: '☀️', label: 'Clear & Dry', tone: 'dry', tempC: null, windKmh: null, humidity: null, rainRisk: 5 }
  const kfs = weatherObj.keyframes || weatherObj.weather_timeline?.keyframes || []
  const ets = kfs.map((k) => Number(k.event_type ?? 1))
  const maxEt = ets.length ? Math.max(...ets) : Number(weatherObj.skies ?? 1)
  let icon = '☀️'
  let label = 'Clear & Bright'
  let tone = 'dry'
  let rainRisk = 5
  if (maxEt >= 7) {
    icon = '⛈️'
    label = 'Heavy Rain'
    tone = 'wet'
    rainRisk = 90
  } else if (maxEt === 6) {
    icon = '🌧️'
    label = 'Wet / Rain'
    tone = 'wet'
    rainRisk = 75
  } else if (maxEt === 5) {
    icon = '🌦️'
    label = 'Light Showers'
    tone = 'wet'
    rainRisk = 55
  } else if (maxEt === 4) {
    icon = '🌥️'
    label = 'Threatening / Damp'
    tone = 'risk'
    rainRisk = 30
  } else if (maxEt === 3) {
    icon = '☁️'
    label = 'Overcast'
    tone = 'dry'
    rainRisk = 15
  } else if (maxEt === 2) {
    icon = '⛅'
    label = 'Partly Cloudy'
    tone = 'dry'
    rainRisk = 10
  } else if (maxEt === 1) {
    icon = '🌤️'
    label = 'Mostly Sunny'
    tone = 'dry'
    rainRisk = 5
  }
  const tempC = weatherObj.temp_value != null ? Math.round(Number(weatherObj.temp_value)) : null
  const windKmh = weatherObj.wind_value != null ? Math.round(Number(weatherObj.wind_value) * 3.6) : null
  const humidity = weatherObj.rel_humidity != null ? Math.round(Number(weatherObj.rel_humidity)) : null
  const windCompass = weatherObj.wind_dir != null ? compassFromDeg(Number(weatherObj.wind_dir)) : ''
  return { icon, label, tone, tempC, windKmh, windCompass, humidity, rainRisk }
}

function fmtShortDay(isoDate) {
  if (!isoDate) return ''
  try {
    const d = new Date(`${isoDate}T12:00:00Z`)
    return d.toLocaleDateString('en-GB', { weekday: 'short', day: 'numeric', month: 'short', timeZone: 'UTC' })
  } catch {
    return isoDate
  }
}

export default function WeekendView({ roundId, onBack, onRoundCompleted }) {
  const [data, setData] = useState(null)
  const [loading, setLoading] = useState(true)
  const [busy, setBusy] = useState(false)
  const [logLines, setLogLines] = useState([])
  const [error, setError] = useState('')

  // Separate Change AI override modal
  const [showAiModal, setShowAiModal] = useState(false)
  const [aiMinInput, setAiMinInput] = useState(40)
  const [aiMaxInput, setAiMaxInput] = useState(60)
  const [raceClassTab, setRaceClassTab] = useState('overall') // overall | my_class | all_classes
  const [payoutModal, setPayoutModal] = useState(null)
  const [devPos, setDevPos] = useState(3)
  const [devInc, setDevInc] = useState(0)
  const [showSwapTrack, setShowSwapTrack] = useState(false)
  const [ownedTracks, setOwnedTracks] = useState([])
  const [swapTrackId, setSwapTrackId] = useState('')
  const [gridMode, setGridMode] = useState('quali') // quali | prev_results | reverse_top8 | reverse_top10
  const [gridModeInitializedForRound, setGridModeInitializedForRound] = useState(null)
  const [activeSessionKey, setActiveSessionKey] = useState(null)
  const [splitQualiMode, setSplitQualiMode] = useState(false)
  const [showStandingsModal, setShowStandingsModal] = useState(false)
  const [driverModal, setDriverModal] = useState(null)
  const [fallbackDriverModal, setFallbackDriverModal] = useState(null)
  const [loadingDriver, setLoadingDriver] = useState(false)

  const openGridDriverProfile = async (g) => {
    if (g.is_player) return
    const careerId = data?.championship?.career_id
    if (careerId && g.world_driver_id) {
      setLoadingDriver(true)
      setDriverModal(null)
      setFallbackDriverModal(null)
      try {
        const res = await api.getWorldDriver(careerId, g.world_driver_id)
        setDriverModal(res)
      } catch {
        setFallbackDriverModal(g)
      } finally {
        setLoadingDriver(false)
      }
    } else {
      setDriverModal(null)
      setFallbackDriverModal(g)
    }
  }

  const appendLog = (line) => setLogLines((prev) => [...prev, line])

  const pickDefaultSessionKey = (res) => {
    const ws = res?.weekend_sessions || []
    if (!ws.length) return 'race'
    if (res?.round?.status === 'completed' || res?.round?.status === 'pending_confirm') {
      const raceS = ws.find((s) => s.kind === 'race')
      return raceS ? raceS.key : ws[ws.length - 1].key
    }
    const launched = ws.find((s) => s.status === 'launched')
    if (launched) return launched.key
    const nextUp = ws.find((s) => s.status !== 'completed' && s.status !== 'skipped')
    if (nextUp) return nextUp.key
    const raceS = ws.find((s) => s.kind === 'race')
    return raceS ? raceS.key : ws[0].key
  }

  const load = async (autoAdvance = false) => {
    const res = await api.getWeekend(roundId)
    setData(res)
    if (res.effective_ai?.min_skill) setAiMinInput(res.effective_ai.min_skill)
    if (res.effective_ai?.max_skill) setAiMaxInput(res.effective_ai.max_skill)
    const qStages = (res.weekend_sessions || []).filter((s) => s.kind === 'qualifying')
    setGridModeInitializedForRound((prev) => {
      if (prev !== roundId) {
        setGridMode(res.prev_race_grid_source?.default_grid_mode || 'quali')
        setSplitQualiMode(qStages.length > 1 || (res.locked_quali_grid || []).length > 0)
        setActiveSessionKey(pickDefaultSessionKey(res))
        return roundId
      }
      return prev
    })
    if (autoAdvance) {
      setActiveSessionKey(pickDefaultSessionKey(res))
    }
  }

  useEffect(() => {
    setLoading(true)
    load().finally(() => setLoading(false))
  }, [roundId])

  // Passive refresh while iRacing is open so post-exit Autosync updates the UI immediately
  const roundStatus = data?.round?.status
  useEffect(() => {
    if (
      roundStatus !== 'practice_launched' &&
      roundStatus !== 'quali_launched' &&
      roundStatus !== 'race_launched'
    )
      return
    const timer = setInterval(() => {
      load().catch(() => {})
    }, 3000)
    return () => clearInterval(timer)
  }, [roundId, roundStatus])

  if (loading || !data) {
    return <div className="text-sm text-[var(--muted)]">Loading race weekend...</div>
  }

  const { round: r, championship: c, effective_ai: ai } = data
  const weekendSessions = data.weekend_sessions || []
  const practiceSessions = weekendSessions.filter((s) => s.kind === 'practice')
  const qualiSessions = weekendSessions.filter((s) => s.kind === 'qualifying')
  const lockedQualiGrid = data.locked_quali_grid || []
  const noPracticeScheduled = practiceSessions.length === 0
  const practiceDone =
    noPracticeScheduled ||
    practiceSessions.every((s) => s.status === 'completed' || s.status === 'skipped') ||
    r.status === 'practice_synced' ||
    r.status === 'practice_skipped' ||
    r.status === 'quali_launched' ||
    r.status === 'quali_synced' ||
    r.status === 'race_launched' ||
    r.status === 'pending_confirm' ||
    r.status === 'completed'

  const handleLaunchPractice = async (sessionKey = null) => {
    setBusy(true)
    setError('')
    try {
      const res = await api.launchPractice(roundId, {
        launch_iracing_ui: true,
        start_watcher: true,
        session_key: sessionKey,
      })
      appendLog(`✓ ${res.session_label || 'Practice'} written: ${res.season_file}`)
      appendLog('✓ Practice session ready (AI Pace: Calibrating). Exit iRacing when finished, then click Sync.')
      await load()
    } catch (err) {
      setError(err.message)
    } finally {
      setBusy(false)
    }
  }

  const handleOpenSwapTrack = async () => {
    setShowSwapTrack((v) => !v)
    if (ownedTracks.length === 0) {
      try {
        const res = await api.getTracks({ ownership: 'owned', discipline: c.discipline || 'Road' })
        setOwnedTracks(res.tracks || [])
        if (res.tracks?.length) setSwapTrackId(String(res.tracks[0].track_id))
      } catch {
        setOwnedTracks([])
      }
    }
  }

  const handleSwapTrack = async () => {
    if (!swapTrackId) return
    setBusy(true)
    setError('')
    try {
      const res = await api.swapRoundTrack(roundId, Number(swapTrackId))
      appendLog(`✓ Swapped round venue to ${res.track_name} (${res.laps} laps)`)
      setShowSwapTrack(false)
      await load()
    } catch (err) {
      setError(err.message)
    } finally {
      setBusy(false)
    }
  }

  const handleSkipDns = async () => {
    setBusy(true)
    setError('')
    try {
      await api.skipRoundDns(roundId)
      appendLog('✓ Round skipped (DNS — 0 pts).')
      await load()
      if (onRoundCompleted) onRoundCompleted()
    } catch (err) {
      setError(err.message)
    } finally {
      setBusy(false)
    }
  }

  const handleDevSimulate = async () => {
    setBusy(true)
    setError('')
    try {
      const res = await api.devSimulateRound(roundId, {
        finish_position: Number(devPos),
        incidents: Number(devInc),
        pole_position: Number(devPos) === 1,
        fastest_lap: Number(devPos) <= 3,
      })
      appendLog(`✓ [Dev Mode] Simulated P${devPos} (${devInc}x) via official ingest pipeline.`)
      if (res.career_payout) setPayoutModal(res.career_payout)
      await load()
      if (onRoundCompleted) onRoundCompleted()
    } catch (err) {
      setError(err.message)
    } finally {
      setBusy(false)
    }
  }

  const handleSyncPractice = async (sessionKey = null) => {
    setBusy(true)
    setError('')
    try {
      const res = await api.syncPractice(roundId, { session_key: sessionKey })
      appendLog(
        `✓ Practice synced (${res.source}): rating ${res.rating.toFixed(2)} -> fixed AI ${res.spread.min_skill}–${res.spread.max_skill}%`
      )
      if (res.temp_practice_deleted) {
        appendLog('✓ Temporary Practice season JSON cleaned up.')
      }
      await load(true)
    } catch (err) {
      setError(err.message)
    } finally {
      setBusy(false)
    }
  }

  const handleSkipPractice = async (sessionKey = null, skipAll = false) => {
    setBusy(true)
    setError('')
    try {
      const res = await api.skipPractice(roundId, { session_key: sessionKey, skip_all: skipAll })
      appendLog(
        `✓ ${skipAll ? 'All remaining practices' : 'Practice'} skipped — fixed AI ${res.spread.min_skill}–${res.spread.max_skill}%`
      )
      await load(true)
    } catch (err) {
      setError(err.message)
    } finally {
      setBusy(false)
    }
  }

  const handleLaunchQuali = async (sessionKey = null) => {
    setBusy(true)
    setError('')
    try {
      const res = await api.launchQuali(roundId, {
        launch_iracing_ui: true,
        start_watcher: true,
        session_key: sessionKey,
      })
      appendLog(`✓ ${res.session_label} written: ${res.season_file}`)
      appendLog(
        `✓ Qualifying ready · ${res.ai_driver_count} cars · AI Pace: ${res.min_skill}–${res.max_skill}%`
      )
      await load()
    } catch (err) {
      setError(err.message)
    } finally {
      setBusy(false)
    }
  }

  const handleSyncQuali = async (sessionKey = null) => {
    setBusy(true)
    setError('')
    try {
      const res = await api.syncQuali(roundId, { session_key: sessionKey })
      if (!res.completed) {
        setError(res.reason || 'Qualifying results not found yet.')
        return
      }
      appendLog(
        `✓ ${res.session_label} synced${res.player_position ? ` (You qualified P${res.player_position})` : ''}${
          res.player_eliminated ? ' · Eliminated — grid locked!' : ''
        }`
      )
      await load(true)
    } catch (err) {
      setError(err.message)
    } finally {
      setBusy(false)
    }
  }

  const handleSaveAiOverride = async () => {
    setBusy(true)
    setError('')
    try {
      const res = await api.setAiOverride(roundId, {
        min_skill: Number(aiMinInput),
        max_skill: Number(aiMaxInput),
      })
      appendLog(`✓ Per-round AI override saved: ${res.min_skill}–${res.max_skill}%`)
      setShowAiModal(false)
      await load()
    } catch (err) {
      setError(err.message)
    } finally {
      setBusy(false)
    }
  }

  const handleLaunchRace = async () => {
    setBusy(true)
    setError('')
    try {
      const res = await api.launchRace(roundId, {
        launch_iracing_ui: true,
        start_watcher: true,
        grid_mode: gridMode,
      })
      if (res.mode === 'race_only') {
        appendLog(
          `✓ Launch 2 (Race-Only · Grid from R${data?.prev_race_grid_source?.prev_round_number}) written: ${res.season_file}`
        )
        appendLog(
          `✓ Race ready · Starting P${res.player_grid_position} · AI Pace: ${res.min_skill}–${res.max_skill}%`
        )
      } else {
        appendLog(`✓ Launch 2 (Qualifying + Race) written: ${res.season_file}`)
        appendLog(
          `✓ Qualifying & Race ready · AI Pace: ${res.min_skill}–${res.max_skill}%`
        )
      }
      await load()
    } catch (err) {
      setError(err.message)
    } finally {
      setBusy(false)
    }
  }

  const handleSyncRace = async () => {
    setBusy(true)
    setError('')
    try {
      const res = await api.syncRace(roundId)
      if (!res.completed) {
        setError(res.reason || 'Race not finished yet.')
        appendLog(`! Sync skipped: ${res.reason}`)
      } else {
        appendLog(
          `✓ Official race results detected (${res.lap_telemetry_count} lap records). Review below and Confirm or Discard.`
        )
        await load()
      }
    } catch (err) {
      setError(err.message)
    } finally {
      setBusy(false)
    }
  }

  const handleConfirmResults = async () => {
    setBusy(true)
    setError('')
    try {
      const res = await api.confirmResults(roundId)
      appendLog(
        `✓ Results locked into standings! Temp race season deleted: ${res.temp_race_deleted ? 'Yes' : 'No'}`
      )
      if (res.career_payout) {
        const cp = res.career_payout
        appendLog(
          `★ Career Payout: ${cp.total_awarded >= 0 ? '+' : '-'}$${Math.abs(Math.round(cp.total_awarded)).toLocaleString()} (New Balance: $${Math.round(cp.new_balance).toLocaleString()})`
        )
        await load()
        setPayoutModal(cp)
      } else {
        await load()
        if (onRoundCompleted) onRoundCompleted()
      }
    } catch (err) {
      setError(err.message)
    } finally {
      setBusy(false)
    }
  }

  const handleDiscardResults = async () => {
    setBusy(true)
    setError('')
    try {
      await api.discardResults(roundId)
      appendLog('↺ Pending results discarded — ready to re-run Qualifying + Race.')
      await load()
    } catch (err) {
      setError(err.message)
    } finally {
      setBusy(false)
    }
  }

  const spreadPctLeft = ai.min_skill ? Math.max(0, Math.min(100, ((ai.min_skill - 1) / 124) * 100)) : 0
  const spreadPctWidth =
    ai.min_skill && ai.max_skill
      ? Math.max(2, ((ai.max_skill - ai.min_skill) / 124) * 100)
      : 0

  const forecast = buildImperfectForecast(r.id, r.weather, r.weather_summary)

  const playerRaceRow = (data.race_results || []).find((x) => x.is_player) || null
  const winnerRaceRow = (data.race_results || [])[0] || null
  const fastestLapRow =
    (data.race_results || []).reduce(
      (best, row) =>
        row.best_lap_ms > 0 && (!best || row.best_lap_ms < best.best_lap_ms) ? row : best,
      null
    ) || null

  return (
    <section className="flex flex-col gap-gutter-lg">
      {/* Stitch Round Hero Header */}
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
                <span>Season Hub</span>
              </button>

              <span className="inline-flex items-center px-gutter-md py-gutter-xs rounded-xs bg-surface-container-high text-on-surface border border-outline font-label text-label-sm uppercase">
                {c.name} · {c.season_year}
              </span>

              {r.status === 'completed' ? (
                <span className="inline-flex items-center gap-gutter-xs px-gutter-md py-gutter-xs rounded-xs bg-success-container text-on-success-container border border-success font-mono text-mono-sm uppercase">
                  <span className="material-symbols-outlined text-[14px] text-success" aria-hidden="true">
                    verified
                  </span>
                  Official Result
                </span>
              ) : (
                <span className="inline-flex items-center px-gutter-md py-gutter-xs rounded-xs bg-surface text-on-primary-container border border-primary font-mono text-mono-sm uppercase tabular-nums">
                  Round {r.round_number} · {r.round_date}
                </span>
              )}

              {data.personal_track_record && (
                <span className="inline-flex items-center px-gutter-md py-gutter-xs rounded-xs bg-warning-container text-on-warning-container border border-warning font-mono text-mono-sm tabular-nums">
                  PB: {fmtLapMs(data.personal_track_record.best_lap_ms)} ({data.personal_track_record.season_year})
                </span>
              )}
            </div>

            <h1 className="font-headline text-display-lg-mobile lg:text-display-lg uppercase tracking-wide text-on-surface m-0">
              {r.status === 'completed'
                ? `Post-Race Results · ${r.track_name}`
                : `Round ${r.round_number} · ${r.track_name}`}
            </h1>

            <p className="text-body-sm text-on-surface-variant m-0">
              {c.car_name} · {Number(r.track_length_miles).toFixed(2)} mi / lap ·{' '}
              {r.race_type === 'distance'
                ? `${r.race_value} mi (${r.race_laps_calc} laps)`
                : `${r.race_value} min timed`}{' '}
              · {r.tod}
              {forecast ? ` · Outlook: ${forecast.headline}` : ''}
            </p>
          </div>

          <div className="flex flex-wrap sm:flex-nowrap items-center gap-gutter-md shrink-0">
            <div className="bg-surface border border-outline-variant rounded p-gutter-sm">
              <TrackMapSvg
                trackId={r.track_id}
                svgPath={r.svg_path}
                className="w-44 h-24"
              />
            </div>

            <div className="flex flex-col gap-gutter-sm">
              <button
                type="button"
                onClick={() => setShowStandingsModal(true)}
                className="inline-flex items-center justify-center gap-gutter-sm px-gutter-lg py-gutter-sm rounded-sm bg-surface-container-high text-on-surface border border-outline hover:bg-surface-hover transition-colors cursor-pointer font-body text-body-md whitespace-nowrap"
              >
                <span className="material-symbols-outlined text-[16px] text-on-surface-variant" aria-hidden="true">
                  leaderboard
                </span>
                <span>Standings &amp; Grid ({data.competing_grid?.length || 0})</span>
              </button>

              {r.status !== 'completed' ? (
                <div className="flex gap-gutter-sm">
                  <button
                    type="button"
                    disabled={busy}
                    onClick={handleOpenSwapTrack}
                    className="flex-1 inline-flex items-center justify-center gap-gutter-xs px-gutter-md py-gutter-xs rounded-sm bg-surface-container-high text-on-surface-variant border border-outline-variant hover:text-on-surface hover:bg-surface-hover transition-colors cursor-pointer font-body text-body-sm disabled:opacity-40"
                  >
                    <span className="material-symbols-outlined text-[15px]" aria-hidden="true">
                      swap_horiz
                    </span>
                    <span>Swap Track</span>
                  </button>
                  <button
                    type="button"
                    disabled={busy}
                    onClick={handleSkipDns}
                    className="flex-1 inline-flex items-center justify-center gap-gutter-xs px-gutter-md py-gutter-xs rounded-sm bg-surface-container-high text-on-surface-variant border border-outline-variant hover:text-on-surface hover:bg-surface-hover transition-colors cursor-pointer font-body text-body-sm disabled:opacity-40"
                  >
                    <span>Skip (DNS)</span>
                  </button>
                </div>
              ) : (
                <button
                  type="button"
                  onClick={onBack}
                  className="inline-flex items-center justify-center gap-gutter-sm px-gutter-xl py-gutter-sm rounded-sm bg-primary text-on-primary hover:bg-primary-hover transition-colors cursor-pointer uppercase font-headline font-bold text-label-lg whitespace-nowrap"
                >
                  <span>Back to Season Hub</span>
                  <span className="material-symbols-outlined text-[18px]" aria-hidden="true">
                    arrow_forward
                  </span>
                </button>
              )}
            </div>
          </div>
        </div>

        {showSwapTrack && r.status !== 'completed' && (
          <div className="mt-gutter-lg pt-gutter-md border-t border-outline-variant flex items-center gap-gutter-sm flex-wrap">
            <span className="font-mono text-mono-sm text-on-surface-variant uppercase">
              Swap to owned track:
            </span>
            <select
              className="px-gutter-md py-gutter-xs rounded-sm border border-outline bg-surface text-on-surface font-body text-body-sm flex-1 min-w-[220px]"
              value={swapTrackId}
              onChange={(e) => setSwapTrackId(e.target.value)}
            >
              {ownedTracks.map((t) => (
                <option key={t.track_id} value={t.track_id}>
                  {t.display_name} ({Number(t.track_length_miles).toFixed(2)} mi)
                </option>
              ))}
            </select>
            <button
              type="button"
              disabled={busy}
              onClick={handleSwapTrack}
              className="px-gutter-lg py-gutter-xs rounded-sm bg-primary text-on-primary hover:bg-primary-hover font-headline text-label-sm uppercase cursor-pointer disabled:opacity-40"
            >
              Confirm Swap
            </button>
            <button
              type="button"
              onClick={() => setShowSwapTrack(false)}
              className="px-gutter-md py-gutter-xs rounded-sm bg-surface-container-high text-on-surface-variant border border-outline-variant hover:text-on-surface font-body text-body-sm cursor-pointer"
            >
              Cancel
            </button>
          </div>
        )}
      </section>

      {/* Compact Multi-Day Weather Strip */}
      {weekendSessions.length > 0 && (
        <section className="bg-surface-container border border-outline-variant rounded p-gutter-lg">
          <div className="flex items-center justify-between gap-gutter-md flex-wrap mb-gutter-md">
            <div className="flex items-center gap-gutter-sm">
              <span className="w-1 h-4 bg-primary rounded-xs" aria-hidden="true" />
              <h2 className="font-headline text-headline-md uppercase text-on-surface m-0">
                Weekend Weather Forecast
              </h2>
              {forecast && (
                <span className="px-gutter-sm py-0.5 rounded-xs bg-surface-container-high border border-outline-variant font-mono text-mono-sm uppercase text-on-surface-variant tabular-nums">
                  Peak Rain Risk{' '}
                  {Math.max(...weekendSessions.map((ws) => summarizeSessionWeather(ws.weather).rainRisk))}%
                </span>
              )}
            </div>

            <div className="flex items-center gap-gutter-sm flex-wrap">
              {ai.min_skill && ai.max_skill && (
                <div className="inline-flex items-center gap-gutter-sm px-gutter-md py-gutter-xs rounded-xs bg-surface-container-high border border-outline-variant">
                  <span className="font-mono text-mono-sm text-on-surface-variant">
                    AI LOCK: <b className="text-on-surface">{ai.min_skill}–{ai.max_skill}%</b>
                  </span>
                  {r.status !== 'completed' && (
                    <button
                      type="button"
                      disabled={busy}
                      onClick={() => setShowAiModal(true)}
                      className="font-mono text-mono-sm text-primary hover:underline bg-transparent border-0 p-0 cursor-pointer uppercase"
                    >
                      Edit
                    </button>
                  )}
                </div>
              )}

              {data.dev_mode && r.status !== 'completed' && (
                <div className="inline-flex items-center gap-gutter-xs px-gutter-sm py-1 rounded-xs bg-warning-container border border-warning">
                  <span className="font-mono text-mono-sm text-on-warning-container uppercase">DEV:</span>
                  <select
                    className="px-1.5 py-0.5 rounded-xs border border-outline bg-surface text-on-surface font-mono text-mono-sm"
                    value={devPos}
                    onChange={(e) => setDevPos(Number(e.target.value))}
                  >
                    {[1, 2, 3, 5, 8, 10, 12, 15, 20].map((p) => (
                      <option key={p} value={p}>P{p}</option>
                    ))}
                  </select>
                  <select
                    className="px-1.5 py-0.5 rounded-xs border border-outline bg-surface text-on-surface font-mono text-mono-sm"
                    value={devInc}
                    onChange={(e) => setDevInc(Number(e.target.value))}
                  >
                    <option value={0}>0x</option>
                    <option value={4}>4x</option>
                    <option value={8}>8x</option>
                  </select>
                  <button
                    type="button"
                    disabled={busy}
                    onClick={handleDevSimulate}
                    className="px-2 py-0.5 rounded-xs bg-primary text-on-primary font-mono text-mono-sm uppercase cursor-pointer"
                  >
                    Sim
                  </button>
                </div>
              )}
            </div>
          </div>

          <div
            className="grid gap-gutter-sm"
            style={{
              gridTemplateColumns: `repeat(${Math.min(weekendSessions.length, 5)}, minmax(0, 1fr))`,
            }}
          >
            {weekendSessions.map((ws) => {
              const sw = summarizeSessionWeather(ws.weather)
              const isSelected = activeSessionKey === ws.key
              return (
                <button
                  key={ws.key}
                  type="button"
                  onClick={() => setActiveSessionKey(ws.key)}
                  className={`text-left rounded-sm border px-gutter-md py-gutter-sm flex items-center justify-between gap-gutter-sm transition-colors cursor-pointer ${
                    isSelected
                      ? 'bg-surface-container-high border-primary'
                      : 'bg-surface border-outline-variant hover:border-outline'
                  }`}
                >
                  <div className="min-w-0">
                    <div className="font-mono text-mono-sm uppercase text-on-surface-muted truncate">
                      {ws.label} {ws.date ? `· ${fmtShortDay(ws.date)}` : ''}
                    </div>
                    <div className="font-body text-body-sm text-on-surface truncate mt-0.5">
                      {sw.label}
                      {sw.tempC != null ? ` · ${sw.tempC}°C` : ''}
                    </div>
                  </div>
                  <span className="text-lg leading-none shrink-0" aria-hidden="true">
                    {sw.icon}
                  </span>
                </button>
              )
            })}
          </div>
        </section>
      )}

      {/* Horizontal P1 / P2 / Q / RACE Session Stepper Cards + 2-Column Active Session Workspace */}
      {(() => {
        const currentSess =
          weekendSessions.find((s) => s.key === activeSessionKey) || weekendSessions[0]
        if (!currentSess) return null
        const curIdx = weekendSessions.findIndex((s) => s.key === currentSess.key)
        const nextSess =
          curIdx >= 0 && curIdx + 1 < weekendSessions.length ? weekendSessions[curIdx + 1] : null
        const curWeather = summarizeSessionWeather(currentSess.weather)
        const isMultiStageQuali = qualiSessions.length > 1
        const remainingPractices = practiceSessions.filter(
          (s) => s.status !== 'completed' && s.status !== 'skipped'
        )
        const effectiveSplitQuali =
          isMultiStageQuali || splitQualiMode || lockedQualiGrid.length > 0

        return (
          <>
            {/* Horizontal Session Stepper Cards */}
            <section
              aria-label="Weekend Session Stepper"
              className="grid gap-gutter-sm"
              style={{
                gridTemplateColumns: `repeat(${Math.min(weekendSessions.length, 5)}, minmax(0, 1fr))`,
              }}
            >
              {weekendSessions.map((ws, idx) => {
                const isActive = ws.key === currentSess.key
                const isDone = ws.status === 'completed'
                const isSkipped = ws.status === 'skipped'
                const isLaunched = ws.status === 'launched'
                return (
                  <button
                    key={ws.key}
                    type="button"
                    onClick={() => setActiveSessionKey(ws.key)}
                    className={`text-left rounded p-gutter-md border flex flex-col justify-between gap-gutter-xs transition-colors cursor-pointer ${
                      isActive
                        ? 'bg-surface-container-high border-primary'
                        : 'bg-surface-container border-outline-variant hover:border-outline'
                    }`}
                  >
                    <div className="flex items-center justify-between gap-gutter-xs">
                      <span className="font-mono text-mono-sm text-on-surface-muted uppercase">
                        STEP {idx + 1}
                      </span>
                      <span
                        className={`px-1.5 py-0.5 rounded-xs font-mono text-[10px] uppercase border ${
                          isDone
                            ? 'bg-success-container text-on-success-container border-success'
                            : isLaunched
                              ? 'bg-warning-container text-on-warning-container border-warning'
                              : isSkipped
                                ? 'bg-surface text-on-surface-muted border-outline-variant'
                                : isActive
                                  ? 'bg-surface text-on-primary-container border-primary'
                                  : 'bg-surface text-on-surface-variant border-outline-variant'
                        }`}
                      >
                        {isDone ? 'DONE' : isLaunched ? 'LIVE' : isSkipped ? 'SKIP' : isActive ? 'ACTIVE' : 'NEXT'}
                      </span>
                    </div>
                    <div className={`font-headline text-headline-md uppercase text-on-surface ${isSkipped ? 'line-through opacity-60' : ''}`}>
                      {ws.label}
                    </div>
                    <div className="font-mono text-mono-sm text-on-surface-variant truncate">
                      {ws.date ? fmtShortDay(ws.date) : r.round_date} · {ws.tod?.split('—')[0]?.trim() || 'Afternoon'}
                    </div>
                  </button>
                )
              })}
            </section>

            {/* 2-Column Workspace (Active Session Brief 5/12 + Classification/Grid 7/12) when not completed */}
            {r.status !== 'completed' && (
              <section className="grid grid-cols-1 lg:grid-cols-12 gap-gutter-lg items-start">
                {/* Left (5/12): Active Session Brief */}
                <article className="lg:col-span-5 bg-surface-container border border-outline-variant rounded p-gutter-xl flex flex-col gap-gutter-md">
                  <div className="flex items-start justify-between gap-gutter-md border-b border-outline-variant pb-gutter-md">
                    <div>
                      <span className="font-mono text-mono-sm uppercase text-on-surface-variant block">
                        {currentSess.date ? fmtShortDay(currentSess.date) : r.round_date} ·{' '}
                        {currentSess.tod || r.tod}
                      </span>
                      <h2 className="font-headline text-headline-lg uppercase text-on-surface m-0 mt-1">
                        {currentSess.label}
                      </h2>
                    </div>
                    <span
                      className={`px-gutter-sm py-0.5 rounded-xs font-mono text-mono-sm uppercase border shrink-0 ${
                        currentSess.status === 'completed'
                          ? 'bg-success-container text-on-success-container border-success'
                          : currentSess.status === 'launched'
                            ? 'bg-warning-container text-on-warning-container border-warning'
                            : 'bg-surface text-on-primary-container border-primary'
                      }`}
                    >
                      {currentSess.status === 'completed'
                        ? 'Complete'
                        : currentSess.status === 'launched'
                          ? 'In Progress'
                          : currentSess.status === 'skipped'
                            ? 'Skipped'
                            : 'Ready'}
                    </span>
                  </div>

                  {/* Per-Session Weather Strip */}
                  <div className="p-gutter-md rounded-sm bg-surface-container-high border border-outline-variant flex items-center justify-between gap-gutter-md flex-wrap">
                    <div className="flex items-center gap-gutter-sm">
                      <span className="text-xl leading-none" aria-hidden="true">
                        {curWeather.icon}
                      </span>
                      <div>
                        <div className="font-mono text-mono-sm uppercase text-on-surface-muted">
                          Track Conditions
                        </div>
                        <div className="font-body text-body-md text-on-surface">
                          {curWeather.label}
                          {curWeather.tempC != null ? ` · ${curWeather.tempC}°C` : ''}
                        </div>
                      </div>
                    </div>
                    <div className="flex items-center gap-gutter-md font-mono text-mono-sm text-on-surface-variant tabular-nums">
                      {curWeather.windKmh != null && <span>{curWeather.windKmh} km/h</span>}
                      <span>Rain {curWeather.rainRisk}%</span>
                    </div>
                  </div>

                  {/* PRACTICE BRIEF */}
                  {currentSess.kind === 'practice' && (
                    <>
                      <div className="grid grid-cols-1 gap-gutter-sm">
                        <div className="p-gutter-md rounded-sm bg-surface border border-outline-variant flex items-center justify-between">
                          <span className="font-label text-label-sm uppercase text-on-surface-variant">Duration</span>
                          <span className="font-mono text-mono-md text-on-surface tabular-nums">
                            {currentSess.length_min || r.practice_min} min
                          </span>
                        </div>
                        <div className="p-gutter-md rounded-sm bg-surface border border-outline-variant flex items-center justify-between">
                          <span className="font-label text-label-sm uppercase text-on-surface-variant">AI Mode</span>
                          <span className="font-mono text-mono-sm text-on-surface">AI Pace: Calibrating</span>
                        </div>
                        <div className="p-gutter-md rounded-sm bg-surface border border-outline-variant flex items-center justify-between">
                          <span className="font-label text-label-sm uppercase text-on-surface-variant">AI Calibration</span>
                          <span className="font-mono text-mono-sm text-success tabular-nums">
                            {ai.min_skill && ai.max_skill
                              ? `${ai.min_skill}–${ai.max_skill}%`
                              : 'Pending Practice Sync'}
                          </span>
                        </div>
                      </div>

                      <div className="flex flex-col gap-gutter-sm pt-gutter-xs">
                        {currentSess.status !== 'completed' && (
                          <>
                            <button
                              type="button"
                              disabled={busy}
                              onClick={() => handleLaunchPractice(currentSess.key)}
                              className="w-full inline-flex items-center justify-center gap-gutter-sm px-gutter-xl py-gutter-md rounded-sm bg-primary text-on-primary hover:bg-primary-hover transition-colors cursor-pointer uppercase font-headline font-bold text-label-lg disabled:opacity-40"
                            >
                              <span className="material-symbols-outlined text-[18px]" aria-hidden="true">play_arrow</span>
                              <span>Start {currentSess.label}</span>
                            </button>
                            {currentSess.status === 'launched' && (
                              <button
                                type="button"
                                disabled={busy}
                                onClick={() => handleSyncPractice(currentSess.key)}
                                className="w-full inline-flex items-center justify-center gap-gutter-sm px-gutter-xl py-gutter-sm rounded-sm bg-success-container text-on-success-container border border-success hover:opacity-90 transition-opacity cursor-pointer uppercase font-headline font-bold text-label-lg disabled:opacity-40"
                              >
                                <span className="material-symbols-outlined text-[18px]" aria-hidden="true">sync</span>
                                <span>Sync {currentSess.label} &amp; Calibrate AI</span>
                              </button>
                            )}
                            <div className="flex gap-gutter-sm">
                              <button
                                type="button"
                                disabled={busy}
                                onClick={() => handleSkipPractice(currentSess.key, false)}
                                className="flex-1 px-gutter-md py-gutter-sm rounded-sm bg-surface-container-high text-on-surface-variant border border-outline-variant hover:text-on-surface hover:bg-surface-hover transition-colors cursor-pointer font-body text-body-sm disabled:opacity-40"
                              >
                                Skip {currentSess.label}
                              </button>
                              {remainingPractices.length > 1 && (
                                <button
                                  type="button"
                                  disabled={busy}
                                  onClick={() => handleSkipPractice(null, true)}
                                  className="flex-1 px-gutter-md py-gutter-sm rounded-sm bg-surface-container-high text-on-surface-variant border border-outline-variant hover:text-on-surface hover:bg-surface-hover transition-colors cursor-pointer font-body text-body-sm disabled:opacity-40"
                                >
                                  Skip All Remaining
                                </button>
                              )}
                            </div>
                          </>
                        )}
                        {(currentSess.status === 'completed' || currentSess.status === 'skipped') && nextSess && (
                          <button
                            type="button"
                            onClick={() => setActiveSessionKey(nextSess.key)}
                            className="w-full inline-flex items-center justify-center gap-gutter-sm px-gutter-xl py-gutter-md rounded-sm bg-primary text-on-primary hover:bg-primary-hover transition-colors cursor-pointer uppercase font-headline font-bold text-label-lg"
                          >
                            <span>Continue to {nextSess.label}</span>
                            <span className="material-symbols-outlined text-[18px]" aria-hidden="true">arrow_forward</span>
                          </button>
                        )}
                      </div>
                    </>
                  )}

                  {/* QUALIFYING BRIEF */}
                  {currentSess.kind === 'qualifying' && (
                    <>
                      <div className="grid grid-cols-1 gap-gutter-sm">
                        <div className="p-gutter-md rounded-sm bg-surface border border-outline-variant flex items-center justify-between">
                          <span className="font-label text-label-sm uppercase text-on-surface-variant">Format</span>
                          <span className="font-mono text-mono-sm text-on-surface tabular-nums">
                            {currentSess.length_min || r.quali_min}m · {r.quali_laps} laps
                            {currentSess.cutoff ? ` · Top ${currentSess.cutoff}` : ''}
                          </span>
                        </div>
                        <div className="p-gutter-md rounded-sm bg-surface border border-outline-variant flex items-center justify-between">
                          <span className="font-label text-label-sm uppercase text-on-surface-variant">AI Lock</span>
                          <span className="font-mono text-mono-sm text-on-surface tabular-nums">
                            {ai.min_skill && ai.max_skill
                              ? `Fixed ${ai.min_skill}–${ai.max_skill}%`
                              : 'Complete/skip Practice first'}
                          </span>
                        </div>
                        <div className="p-gutter-md rounded-sm bg-surface border border-outline-variant flex items-center justify-between">
                          <span className="font-label text-label-sm uppercase text-on-surface-variant">Launch Mode</span>
                          <span className="font-mono text-mono-sm text-on-surface">
                            {effectiveSplitQuali ? 'Split (Q Only)' : 'Combined (Q + R)'}
                          </span>
                        </div>
                      </div>

                      {!isMultiStageQuali &&
                        currentSess.status === 'upcoming' &&
                        gridMode === 'quali' &&
                        lockedQualiGrid.length === 0 && (
                          <div className="p-gutter-md rounded-sm bg-surface-container-high border border-outline-variant flex flex-col gap-gutter-sm">
                            <span className="font-mono text-mono-sm uppercase text-on-surface-variant">
                              Qualifying &amp; Race Mode
                            </span>
                            <div className="grid grid-cols-2 gap-gutter-xs bg-surface p-1 rounded-sm border border-outline-variant">
                              <button
                                type="button"
                                onClick={() => setSplitQualiMode(false)}
                                className={`py-1.5 px-2 rounded-xs font-label text-label-sm uppercase cursor-pointer transition-colors ${
                                  !splitQualiMode
                                    ? 'bg-primary text-on-primary'
                                    : 'text-on-surface-variant hover:text-on-surface'
                                }`}
                              >
                                Combined (Q+R)
                              </button>
                              <button
                                type="button"
                                onClick={() => setSplitQualiMode(true)}
                                className={`py-1.5 px-2 rounded-xs font-label text-label-sm uppercase cursor-pointer transition-colors ${
                                  splitQualiMode
                                    ? 'bg-primary text-on-primary'
                                    : 'text-on-surface-variant hover:text-on-surface'
                                }`}
                              >
                                Split (Q → Race)
                              </button>
                            </div>
                          </div>
                        )}

                      <div className="flex flex-col gap-gutter-sm pt-gutter-xs">
                        {currentSess.status !== 'completed' && currentSess.status !== 'skipped' && (
                          <>
                            {effectiveSplitQuali ? (
                              <>
                                <button
                                  type="button"
                                  disabled={!practiceDone || busy}
                                  onClick={() => handleLaunchQuali(currentSess.key)}
                                  className="w-full inline-flex items-center justify-center gap-gutter-sm px-gutter-xl py-gutter-md rounded-sm bg-primary text-on-primary hover:bg-primary-hover transition-colors cursor-pointer uppercase font-headline font-bold text-label-lg disabled:opacity-40"
                                >
                                  <span className="material-symbols-outlined text-[18px]" aria-hidden="true">play_arrow</span>
                                  <span>Start {currentSess.label} Only</span>
                                </button>
                                {currentSess.status === 'launched' && (
                                  <button
                                    type="button"
                                    disabled={busy}
                                    onClick={() => handleSyncQuali(currentSess.key)}
                                    className="w-full inline-flex items-center justify-center gap-gutter-sm px-gutter-xl py-gutter-sm rounded-sm bg-success-container text-on-success-container border border-success cursor-pointer uppercase font-headline font-bold text-label-lg disabled:opacity-40"
                                  >
                                    <span className="material-symbols-outlined text-[18px]" aria-hidden="true">sync</span>
                                    <span>Sync {currentSess.label} Results</span>
                                  </button>
                                )}
                              </>
                            ) : (
                              <>
                                <button
                                  type="button"
                                  disabled={!practiceDone || busy}
                                  onClick={handleLaunchRace}
                                  className="w-full inline-flex items-center justify-center gap-gutter-sm px-gutter-xl py-gutter-md rounded-sm bg-primary text-on-primary hover:bg-primary-hover transition-colors cursor-pointer uppercase font-headline font-bold text-label-lg disabled:opacity-40"
                                >
                                  <span className="material-symbols-outlined text-[18px]" aria-hidden="true">play_arrow</span>
                                  <span>Start Qualifying + Race</span>
                                </button>
                                {r.status === 'race_launched' && (
                                  <button
                                    type="button"
                                    disabled={busy}
                                    onClick={handleSyncRace}
                                    className="w-full inline-flex items-center justify-center gap-gutter-sm px-gutter-xl py-gutter-sm rounded-sm bg-success-container text-on-success-container border border-success cursor-pointer uppercase font-headline font-bold text-label-lg disabled:opacity-40"
                                  >
                                    <span className="material-symbols-outlined text-[18px]" aria-hidden="true">sync</span>
                                    <span>Sync Qualifying + Race Results</span>
                                  </button>
                                )}
                              </>
                            )}
                          </>
                        )}
                        {(currentSess.status === 'completed' || currentSess.status === 'skipped') && nextSess && (
                          <button
                            type="button"
                            onClick={() => setActiveSessionKey(nextSess.key)}
                            className="w-full inline-flex items-center justify-center gap-gutter-sm px-gutter-xl py-gutter-md rounded-sm bg-primary text-on-primary hover:bg-primary-hover transition-colors cursor-pointer uppercase font-headline font-bold text-label-lg"
                          >
                            <span>Continue to {nextSess.label}</span>
                            <span className="material-symbols-outlined text-[18px]" aria-hidden="true">arrow_forward</span>
                          </button>
                        )}
                      </div>
                    </>
                  )}

                  {/* RACE BRIEF */}
                  {currentSess.kind === 'race' && (
                    <>
                      <div className="grid grid-cols-1 gap-gutter-sm">
                        <div className="p-gutter-md rounded-sm bg-surface border border-outline-variant flex items-center justify-between">
                          <span className="font-label text-label-sm uppercase text-on-surface-variant">Race Length</span>
                          <span className="font-mono text-mono-sm text-on-surface tabular-nums">
                            {r.race_type === 'distance'
                              ? `${r.race_value} mi (${r.race_laps_calc} laps)`
                              : `${r.race_value} min timed`}
                          </span>
                        </div>
                        <div className="p-gutter-md rounded-sm bg-surface border border-outline-variant flex items-center justify-between gap-2">
                          <span className="font-label text-label-sm uppercase text-on-surface-variant shrink-0">Starting Grid</span>
                          <span className="font-mono text-mono-sm text-on-surface text-right">
                            {lockedQualiGrid.length > 0
                              ? `Locked from Q (P${lockedQualiGrid.find((x) => x.is_player)?.position ?? 1})`
                              : gridMode === 'quali'
                                ? `Combined Q (${r.quali_min}m) + Race`
                                : `${gridMode} (P${data.prev_race_grid_source?.player_grid_positions?.[gridMode] ?? 1})`}
                          </span>
                        </div>
                        <div className="p-gutter-md rounded-sm bg-surface border border-outline-variant flex items-center justify-between">
                          <span className="font-label text-label-sm uppercase text-on-surface-variant">AI Lock</span>
                          <span className="font-mono text-mono-sm text-on-surface tabular-nums">
                            {ai.min_skill && ai.max_skill
                              ? `Fixed ${ai.min_skill}–${ai.max_skill}%`
                              : 'Complete/skip Practice first'}
                          </span>
                        </div>
                      </div>

                      {!c.career_id &&
                        lockedQualiGrid.length === 0 &&
                        data.prev_race_grid_source && (
                          <div className="p-gutter-md rounded-sm bg-surface-container-high border border-outline-variant flex flex-col gap-gutter-xs">
                            <label className="font-mono text-mono-sm uppercase text-on-surface-variant">
                              Starting Grid Mode
                            </label>
                            <select
                              className="w-full px-gutter-sm py-gutter-xs rounded-xs border border-outline bg-surface text-on-surface font-body text-body-sm"
                              value={gridMode}
                              onChange={(e) => setGridMode(e.target.value)}
                              disabled={busy}
                            >
                              <option value="quali">Separate Qualifying (Q + Race)</option>
                              <option value="prev_results">
                                Round {data.prev_race_grid_source.prev_round_number} Order (P
                                {data.prev_race_grid_source.player_grid_positions?.prev_results})
                              </option>
                              <option value="reverse_top8">
                                Reverse Top 8 (P{data.prev_race_grid_source.player_grid_positions?.reverse_top8})
                              </option>
                              <option value="reverse_top10">
                                Reverse Top 10 (P{data.prev_race_grid_source.player_grid_positions?.reverse_top10})
                              </option>
                            </select>
                          </div>
                        )}

                      {lockedQualiGrid.length > 0 && (
                        <div className="p-gutter-md rounded-sm bg-success-container/30 border border-success">
                          <div className="font-mono text-mono-sm uppercase text-success mb-gutter-xs">
                            ✓ Grid Locked from Qualifying ({lockedQualiGrid.length} cars)
                          </div>
                          <div className="flex flex-wrap gap-1">
                            {lockedQualiGrid.slice(0, 8).map((q) => (
                              <span
                                key={q.position}
                                className={`font-mono text-[11px] px-1.5 py-0.5 rounded-xs border ${
                                  q.is_player
                                    ? 'bg-primary text-on-primary border-primary font-bold'
                                    : 'bg-surface text-on-surface border-outline-variant'
                                }`}
                              >
                                P{q.position} {q.driver_name}
                              </span>
                            ))}
                          </div>
                        </div>
                      )}

                      <div className="flex flex-col gap-gutter-sm pt-gutter-xs">
                        <button
                          type="button"
                          disabled={!practiceDone || busy}
                          onClick={handleLaunchRace}
                          className="w-full inline-flex items-center justify-center gap-gutter-sm px-gutter-xl py-gutter-md rounded-sm bg-primary text-on-primary hover:bg-primary-hover transition-colors cursor-pointer uppercase font-headline font-bold text-label-lg disabled:opacity-40"
                        >
                          <span className="material-symbols-outlined text-[18px]" aria-hidden="true">flag</span>
                          <span>
                            {lockedQualiGrid.length > 0
                              ? `Start Race (Locked P${lockedQualiGrid.find((x) => x.is_player)?.position ?? 1})`
                              : gridMode === 'quali'
                                ? 'Start Qualifying + Race'
                                : `Start Race (P${data.prev_race_grid_source?.player_grid_positions?.[gridMode] ?? 1})`}
                          </span>
                        </button>
                        {r.status === 'race_launched' && (
                          <button
                            type="button"
                            disabled={busy}
                            onClick={handleSyncRace}
                            className="w-full inline-flex items-center justify-center gap-gutter-sm px-gutter-xl py-gutter-sm rounded-sm bg-success-container text-on-success-container border border-success cursor-pointer uppercase font-headline font-bold text-label-lg disabled:opacity-40"
                          >
                            <span className="material-symbols-outlined text-[18px]" aria-hidden="true">sync</span>
                            <span>Sync Race Results</span>
                          </button>
                        )}
                      </div>
                    </>
                  )}
                </article>

                {/* Right (7/12): Active Session Classification OR Competing Grid */}
                <div className="lg:col-span-7 bg-surface-container border border-outline-variant rounded overflow-hidden flex flex-col min-w-0">
                  {currentSess.results && currentSess.results.length > 0 ? (() => {
                    const leaderMs =
                      currentSess.results.find((x) => x.best_lap_ms > 0)?.best_lap_ms || null
                    return (
                      <>
                        <div className="px-gutter-xl py-gutter-md bg-surface-container-high border-b border-outline-variant flex items-center justify-between gap-gutter-md">
                          <div className="flex items-center gap-gutter-sm">
                            <span className="w-1 h-4 bg-primary rounded-xs" aria-hidden="true" />
                            <h2 className="font-headline text-headline-md uppercase text-on-surface m-0">
                              {currentSess.label} Classification
                            </h2>
                          </div>
                          <span className="font-mono text-mono-sm text-on-surface-variant tabular-nums">
                            {currentSess.results.length} DRIVERS
                          </span>
                        </div>
                        <div className="telemetry-scroll overflow-x-auto overflow-y-auto max-h-[460px]">
                          <table className="w-full text-left border-collapse">
                            <thead className="sticky top-0 z-10 bg-surface-container-high border-b border-outline-variant">
                              <tr>
                                <th className="py-gutter-sm px-gutter-md uppercase text-on-surface-variant font-label text-label-sm">Pos</th>
                                <th className="py-gutter-sm px-gutter-md uppercase text-on-surface-variant font-label text-label-sm">Car #</th>
                                <th className="py-gutter-sm px-gutter-md uppercase text-on-surface-variant font-label text-label-sm">Driver</th>
                                <th className="py-gutter-sm px-gutter-md uppercase text-on-surface-variant font-label text-label-sm text-right">Best Lap</th>
                                <th className="py-gutter-sm px-gutter-md uppercase text-on-surface-variant font-label text-label-sm text-right">Gap</th>
                                <th className="py-gutter-sm px-gutter-md uppercase text-on-surface-variant font-label text-label-sm text-right">Laps</th>
                                {currentSess.cutoff ? (
                                  <th className="py-gutter-sm px-gutter-md uppercase text-on-surface-variant font-label text-label-sm text-right">Status</th>
                                ) : (
                                  <th className="py-gutter-sm px-gutter-md uppercase text-on-surface-variant font-label text-label-sm text-right">Inc</th>
                                )}
                              </tr>
                            </thead>
                            <tbody className="divide-y divide-outline-variant">
                              {currentSess.results.map((row) => {
                                const gapSec =
                                  leaderMs && row.best_lap_ms && row.best_lap_ms > leaderMs
                                    ? `+${((row.best_lap_ms - leaderMs) / 1000).toFixed(3)}`
                                    : row.position === 1 && row.best_lap_ms
                                      ? currentSess.kind === 'qualifying'
                                        ? 'POLE'
                                        : '—'
                                      : '—'
                                const advanced = currentSess.cutoff && row.position <= currentSess.cutoff
                                return (
                                  <tr
                                    key={row.position}
                                    className={
                                      row.is_player
                                        ? 'bg-surface-container-high border-y border-primary'
                                        : 'hover:bg-surface-container-high transition-colors'
                                    }
                                  >
                                    <td className="py-gutter-sm px-gutter-md font-mono text-mono-md text-on-surface tabular-nums">
                                      {row.position}
                                    </td>
                                    <td className="py-gutter-sm px-gutter-md font-mono text-mono-md text-on-surface-variant tabular-nums">
                                      #{row.car_number || '—'}
                                    </td>
                                    <td className="py-gutter-sm px-gutter-md">
                                      <div className="flex items-center gap-gutter-sm">
                                        <span
                                          className="w-1 h-5 rounded-xs shrink-0"
                                          style={{ backgroundColor: row.is_player ? 'var(--st-primary)' : 'var(--st-outline)' }}
                                        />
                                        <span className="font-body text-body-md text-on-surface whitespace-nowrap">
                                          {row.driver_name}
                                        </span>
                                        {row.is_player && (
                                          <span className="px-gutter-xs py-0.5 rounded-xs bg-surface text-on-primary-container border border-primary font-mono text-mono-sm uppercase">
                                            YOU
                                          </span>
                                        )}
                                      </div>
                                    </td>
                                    <td className={`py-gutter-sm px-gutter-md font-mono text-mono-md text-right tabular-nums ${row.position === 1 ? 'text-success' : 'text-on-surface'}`}>
                                      {fmtLapMs(row.best_lap_ms)}
                                    </td>
                                    <td className="py-gutter-sm px-gutter-md font-mono text-mono-md text-on-surface-variant text-right tabular-nums">
                                      {gapSec}
                                    </td>
                                    <td className="py-gutter-sm px-gutter-md font-mono text-mono-md text-on-surface-variant text-right tabular-nums">
                                      {row.laps_complete ?? 0}
                                    </td>
                                    {currentSess.cutoff ? (
                                      <td className="py-gutter-sm px-gutter-md text-right">
                                        <span
                                          className={`px-1.5 py-0.5 rounded-xs font-mono text-[10px] uppercase border ${
                                            advanced
                                              ? 'bg-success-container text-on-success-container border-success'
                                              : 'bg-error-container text-on-error-container border-error'
                                          }`}
                                        >
                                          {advanced ? 'Adv' : 'Out'}
                                        </span>
                                      </td>
                                    ) : (
                                      <td className="py-gutter-sm px-gutter-md font-mono text-mono-md text-on-surface-variant text-right tabular-nums">
                                        {row.incidents ?? 0}x
                                      </td>
                                    )}
                                  </tr>
                                )
                              })}
                            </tbody>
                          </table>
                        </div>
                      </>
                    )
                  })() : (
                    <>
                      <div className="px-gutter-xl py-gutter-md bg-surface-container-high border-b border-outline-variant flex items-center justify-between gap-gutter-md">
                        <div className="flex items-center gap-gutter-sm">
                          <span className="w-1 h-4 bg-primary rounded-xs" aria-hidden="true" />
                          <h2 className="font-headline text-headline-md uppercase text-on-surface m-0">
                            Competing Entry List &amp; Standings
                          </h2>
                        </div>
                        <span className="font-mono text-mono-sm text-on-surface-variant tabular-nums">
                          {data.competing_grid?.length || 0} ENTRIES · CLICK DRIVER FOR PROFILE
                        </span>
                      </div>
                      <div className="telemetry-scroll overflow-x-auto overflow-y-auto max-h-[460px]">
                        <table className="w-full text-left border-collapse">
                          <thead className="sticky top-0 z-10 bg-surface-container-high border-b border-outline-variant">
                            <tr>
                              {data.has_completed_rounds && (
                                <th className="py-gutter-sm px-gutter-md uppercase text-on-surface-variant font-label text-label-sm">Pos</th>
                              )}
                              <th className="py-gutter-sm px-gutter-md uppercase text-on-surface-variant font-label text-label-sm">Car #</th>
                              <th className="py-gutter-sm px-gutter-md uppercase text-on-surface-variant font-label text-label-sm">Driver</th>
                              {data.has_completed_rounds && (
                                <>
                                  <th className="py-gutter-sm px-gutter-md uppercase text-on-surface-variant font-label text-label-sm text-right">Wins</th>
                                  <th className="py-gutter-sm px-gutter-md uppercase text-on-surface-variant font-label text-label-sm text-right">Pts</th>
                                </>
                              )}
                            </tr>
                          </thead>
                          <tbody className="divide-y divide-outline-variant">
                            {(data.competing_grid || []).map((g, idx) => (
                              <tr
                                key={`${g.driver_name}-${idx}`}
                                className={
                                  g.is_player
                                    ? 'bg-surface-container-high border-y border-primary'
                                    : 'hover:bg-surface-container-high transition-colors'
                                }
                              >
                                {data.has_completed_rounds && (
                                  <td className="py-gutter-sm px-gutter-md font-mono text-mono-md text-on-surface tabular-nums">
                                    {g.position ?? '—'}
                                  </td>
                                )}
                                <td className="py-gutter-sm px-gutter-md font-mono text-mono-md text-on-surface-variant tabular-nums">
                                  #{g.car_number || '—'}
                                </td>
                                <td className="py-gutter-sm px-gutter-md">
                                  <div className="flex items-center gap-gutter-sm">
                                    <span
                                      className="w-1 h-5 rounded-xs shrink-0"
                                      style={{
                                        backgroundColor:
                                          g.livery_colors?.[0] ||
                                          (g.is_player ? 'var(--st-primary)' : 'var(--st-outline)'),
                                      }}
                                    />
                                    <DriverAvatar name={g.driver_name} isPlayer={g.is_player} size="sm" />
                                    <DriverCarIcon
                                      colors={g.livery_colors}
                                      carName={g.class_name || c.car_name}
                                      discipline={c.discipline}
                                    />
                                    {g.is_player ? (
                                      <span className="font-body text-body-md text-on-surface whitespace-nowrap">
                                        {g.driver_name}
                                      </span>
                                    ) : (
                                      <button
                                        type="button"
                                        onClick={() => openGridDriverProfile(g)}
                                        className="text-left font-body text-body-md text-on-surface hover:text-primary hover:underline bg-transparent border-0 p-0 cursor-pointer whitespace-nowrap"
                                        title={`View ${g.driver_name}'s profile & career history`}
                                      >
                                        {g.driver_name}
                                      </button>
                                    )}
                                    {g.is_player && (
                                      <span className="px-gutter-xs py-0.5 rounded-xs bg-surface text-on-primary-container border border-primary font-mono text-mono-sm uppercase">
                                        YOU
                                      </span>
                                    )}
                                    {g.is_teammate && (
                                      <span className="px-1.5 py-0.5 rounded-xs bg-blue-600 text-white font-mono text-[10px] uppercase">
                                        Teammate
                                      </span>
                                    )}
                                    {g.rivalry && g.rivalry.races_together >= 2 && (
                                      <span className="px-1.5 py-0.5 rounded-xs bg-warning-container text-on-warning-container border border-warning font-mono text-[10px] uppercase">
                                        Rival {g.rivalry.player_ahead}–{g.rivalry.driver_ahead}
                                      </span>
                                    )}
                                  </div>
                                </td>
                                {data.has_completed_rounds && (
                                  <>
                                    <td className="py-gutter-sm px-gutter-md font-mono text-mono-md text-on-surface-variant text-right tabular-nums">
                                      {g.wins}
                                    </td>
                                    <td className="py-gutter-sm px-gutter-md font-mono text-mono-lg text-on-surface text-right tabular-nums">
                                      {g.points}
                                    </td>
                                  </>
                                )}
                              </tr>
                            ))}
                          </tbody>
                        </table>
                      </div>
                    </>
                  )}
                </div>
              </section>
            )}
          </>
        )
      })()}

      {/* Pending Review Banner: Confirm Results vs Discard & Re-Run */}
      {r.status === 'pending_confirm' && r.pending_results && (
        <section className="bg-surface-container border border-warning rounded overflow-hidden flex flex-col">
          <div className="px-gutter-xl py-gutter-md bg-warning-container/40 border-b border-warning flex items-center justify-between gap-gutter-md flex-wrap">
            <div>
              <h2 className="font-headline text-headline-md uppercase text-warning m-0">
                Review Official Race Results
              </h2>
              <p className="text-body-sm text-on-surface-variant m-0 mt-0.5">
                Confirm to lock standings and generate the race report, or discard to re-run this round.
              </p>
            </div>
            <div className="flex gap-gutter-sm flex-wrap">
              <button
                type="button"
                disabled={busy}
                onClick={handleConfirmResults}
                className="px-gutter-xl py-gutter-sm rounded-sm bg-primary text-on-primary hover:bg-primary-hover font-headline text-label-lg uppercase cursor-pointer disabled:opacity-40"
              >
                Confirm &amp; Lock Standings
              </button>
              <button
                type="button"
                disabled={busy}
                onClick={handleDiscardResults}
                className="px-gutter-lg py-gutter-sm rounded-sm bg-surface-container-high text-on-surface border border-outline hover:bg-surface-hover font-body text-body-md cursor-pointer disabled:opacity-40"
              >
                Discard &amp; Re-Run
              </button>
            </div>
          </div>
          <div className="telemetry-scroll overflow-x-auto">
            <table className="w-full text-left border-collapse">
              <thead className="bg-surface-container-high border-b border-outline-variant">
                <tr>
                  <th className="py-gutter-sm px-gutter-md uppercase text-on-surface-variant font-label text-label-sm">Pos</th>
                  <th className="py-gutter-sm px-gutter-md uppercase text-on-surface-variant font-label text-label-sm">Grid</th>
                  <th className="py-gutter-sm px-gutter-md uppercase text-on-surface-variant font-label text-label-sm">Driver</th>
                  <th className="py-gutter-sm px-gutter-md uppercase text-on-surface-variant font-label text-label-sm text-right">Best Lap</th>
                  <th className="py-gutter-sm px-gutter-md uppercase text-on-surface-variant font-label text-label-sm text-right">Inc</th>
                  <th className="py-gutter-sm px-gutter-md uppercase text-on-surface-variant font-label text-label-sm text-right">Pts</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-outline-variant">
                {(r.pending_results.race?.results || []).slice(0, 15).map((row) => (
                  <tr
                    key={`${row.position}-${row.driver_name}`}
                    className={
                      row.is_player
                        ? 'bg-surface-container-high border-y border-primary'
                        : 'hover:bg-surface-container-high'
                    }
                  >
                    <td className="py-gutter-sm px-gutter-md font-mono text-mono-md tabular-nums">{row.position}</td>
                    <td className="py-gutter-sm px-gutter-md font-mono text-mono-md text-on-surface-variant tabular-nums">
                      {row.starting_position ? `P${row.starting_position}` : '—'}
                    </td>
                    <td className="py-gutter-sm px-gutter-md font-body text-body-md text-on-surface">
                      {row.driver_name}
                      {row.is_player && (
                        <span className="ml-2 px-gutter-xs py-0.5 rounded-xs bg-surface text-on-primary-container border border-primary font-mono text-mono-sm uppercase">
                          YOU
                        </span>
                      )}
                      {row.fastest_lap_flag ? ' · FL' : ''}
                      {row.pole_flag ? ' · Pole' : ''}
                    </td>
                    <td className="py-gutter-sm px-gutter-md font-mono text-mono-md text-right tabular-nums">
                      {fmtLapMs(row.best_lap_ms)}
                    </td>
                    <td className="py-gutter-sm px-gutter-md font-mono text-mono-md text-right tabular-nums">
                      {row.incidents}x
                    </td>
                    <td className="py-gutter-sm px-gutter-md font-mono text-mono-lg text-right tabular-nums">
                      {row.points_awarded}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </section>
      )}

      {/* Stitch Post-Race Results & Incident Breakdown (Completed Round) */}
      {r.status === 'completed' && (
        <div className="flex flex-col gap-gutter-lg">
          {/* 3 Equal-Height Post-Race KPI Cards */}
          <section aria-label="Race Performance Summary" className="grid grid-cols-1 md:grid-cols-3 gap-gutter-lg items-stretch">
            <article className="bg-surface-container border border-outline-variant rounded p-gutter-lg flex flex-col justify-between gap-gutter-md h-full">
              <div className="flex items-center justify-between">
                <span className="font-mono text-mono-sm text-on-surface-variant uppercase">
                  YOUR FINISH{playerRaceRow ? ` · ${playerRaceRow.driver_name}` : ''}
                </span>
                {playerRaceRow && playerRaceRow.position <= 3 && (
                  <span className="px-gutter-sm py-0.5 rounded-xs bg-success-container text-on-success-container border border-success font-mono text-mono-sm uppercase">
                    {playerRaceRow.position === 1 ? 'WINNER' : 'PODIUM'}
                  </span>
                )}
              </div>
              <div className="flex items-baseline justify-between gap-gutter-md">
                <span className="font-headline text-display-lg text-on-surface tabular-nums">
                  {playerRaceRow ? `P${playerRaceRow.position}` : '—'}
                </span>
                <div className="text-right">
                  <span className="font-mono text-mono-lg text-on-surface tabular-nums block">
                    {playerRaceRow ? fmtLapMs(playerRaceRow.best_lap_ms) : '—'}
                  </span>
                  <span className="font-mono text-mono-sm text-success tabular-nums">
                    +{playerRaceRow?.points_awarded ?? 0} PTS
                    {playerRaceRow?.starting_position ? ` · STARTED P${playerRaceRow.starting_position}` : ''}
                  </span>
                </div>
              </div>
            </article>

            <article className="bg-surface-container border border-outline-variant rounded p-gutter-lg flex flex-col justify-between gap-gutter-md h-full">
              <div className="flex items-center justify-between">
                <span className="font-mono text-mono-sm text-on-surface-variant uppercase">
                  RACE WINNER &amp; FASTEST LAP
                </span>
                <span className="material-symbols-outlined text-[18px] text-success" aria-hidden="true">
                  speed
                </span>
              </div>
              <div className="flex items-baseline justify-between gap-gutter-md">
                <div className="min-w-0">
                  <span className="font-headline text-headline-lg uppercase text-on-surface block truncate">
                    {winnerRaceRow?.driver_name || '—'}
                  </span>
                  <span className="font-mono text-mono-sm text-on-surface-variant tabular-nums">
                    {data.race_results?.length || 0} Classified
                  </span>
                </div>
                <div className="text-right shrink-0">
                  <span className="font-mono text-mono-lg text-success tabular-nums block">
                    {fastestLapRow ? fmtLapMs(fastestLapRow.best_lap_ms) : '—'}
                  </span>
                  <span className="font-mono text-mono-sm text-on-surface-variant truncate block">
                    {fastestLapRow?.driver_name || 'Fastest Lap'}
                  </span>
                </div>
              </div>
            </article>

            <article className="bg-surface-container border border-outline-variant rounded p-gutter-lg flex flex-col justify-between gap-gutter-md h-full">
              <div className="flex items-center justify-between">
                <span className="font-mono text-mono-sm text-on-surface-variant uppercase">
                  YOUR INCIDENTS &amp; SAFETY
                </span>
                <span
                  className={`px-gutter-sm py-0.5 rounded-xs border font-mono text-mono-sm uppercase ${
                    (playerRaceRow?.incidents ?? 0) === 0
                      ? 'bg-success-container text-on-success-container border-success'
                      : 'bg-warning-container text-on-warning-container border-warning'
                  }`}
                >
                  {(playerRaceRow?.incidents ?? 0) === 0 ? 'CLEAN RACE' : 'INCIDENTS'}
                </span>
              </div>
              <div className="flex items-baseline justify-between gap-gutter-md">
                <span
                  className={`font-headline text-display-lg tabular-nums ${
                    (playerRaceRow?.incidents ?? 0) === 0 ? 'text-success' : 'text-warning'
                  }`}
                >
                  {playerRaceRow ? `${playerRaceRow.incidents}x` : '—'}
                </span>
                <div className="text-right">
                  <span className="font-mono text-mono-lg text-on-surface tabular-nums block">
                    {r.race_laps_calc || '—'} Laps
                  </span>
                  <span className="font-mono text-mono-sm text-on-surface-variant">
                    {(playerRaceRow?.incidents ?? 0) === 0 ? 'A+ Clean Stint' : 'Watch Track Limits'}
                  </span>
                </div>
              </div>
            </article>
          </section>

          {r.race_report_headline && (
            <section className="bg-surface-container border border-outline-variant rounded p-gutter-xl">
              <div className="flex items-center gap-gutter-sm mb-gutter-xs">
                <span className="w-1 h-4 bg-primary rounded-xs" aria-hidden="true" />
                <span className="font-mono text-mono-sm uppercase text-on-surface-variant">
                  Post-Race Report
                </span>
              </div>
              <h3 className="font-headline text-headline-md uppercase text-on-surface m-0">
                {r.race_report_headline}
              </h3>
              <p className="text-body-md text-on-surface-variant m-0 mt-gutter-xs">
                {r.race_report_body}
              </p>
            </section>
          )}

          {/* Main Split: 7/12 Official Race Classification + 5/12 Incident Breakdown & Qualifying */}
          <section className="grid grid-cols-1 lg:grid-cols-12 gap-gutter-lg items-start">
            {/* Left (7/12): Official Race Classification */}
            {data.race_results && data.race_results.length > 0 && (() => {
              const classIds = Array.from(
                new Set(data.race_results.map((x) => x.car_class_id ?? 0))
              ).sort((a, b) => a - b)
              const multiRace = Boolean(c.is_multiclass) || classIds.length > 1
              const userClassId =
                data.race_results.find((x) => x.is_player)?.car_class_id ??
                c.user_car_class_id ??
                classIds[0]
              const filteredRace =
                raceClassTab === 'my_class' && multiRace
                  ? data.race_results.filter((x) => (x.car_class_id ?? 0) === userClassId)
                  : data.race_results

              return (
                <div className="lg:col-span-7 bg-surface-container border border-outline-variant rounded overflow-hidden flex flex-col min-w-0">
                  <div className="px-gutter-xl py-gutter-md bg-surface-container-high border-b border-outline-variant flex items-center justify-between gap-gutter-md flex-wrap">
                    <div className="flex items-center gap-gutter-sm">
                      <span className="w-1 h-4 bg-primary rounded-xs" aria-hidden="true" />
                      <h2 className="font-headline text-headline-md uppercase text-on-surface m-0">
                        Official Race Classification
                      </h2>
                    </div>
                    {multiRace ? (
                      <div className="inline-flex rounded-sm bg-surface p-0.5 border border-outline-variant">
                        {[
                          ['overall', 'Overall'],
                          ['my_class', 'My Class'],
                          ['all_classes', 'All Classes'],
                        ].map(([id, label]) => (
                          <button
                            key={id}
                            type="button"
                            onClick={() => setRaceClassTab(id)}
                            className={`px-2.5 py-1 rounded-xs font-label text-label-sm uppercase cursor-pointer ${
                              raceClassTab === id
                                ? 'bg-surface-container-high text-on-surface border border-outline'
                                : 'text-on-surface-variant'
                            }`}
                          >
                            {label}
                          </button>
                        ))}
                      </div>
                    ) : (
                      <span className="font-mono text-mono-sm text-on-surface-variant tabular-nums">
                        {filteredRace.length} CLASSIFIED
                      </span>
                    )}
                  </div>

                  <div className="telemetry-scroll overflow-x-auto overflow-y-auto max-h-[540px]">
                    <table className="w-full text-left border-collapse">
                      <thead className="sticky top-0 z-10 bg-surface-container-high border-b border-outline-variant">
                        <tr>
                          <th className="py-gutter-sm px-gutter-md uppercase text-on-surface-variant font-label text-label-sm">Pos</th>
                          <th className="py-gutter-sm px-gutter-md uppercase text-on-surface-variant font-label text-label-sm">Grid</th>
                          <th className="py-gutter-sm px-gutter-md uppercase text-on-surface-variant font-label text-label-sm">Driver</th>
                          <th className="py-gutter-sm px-gutter-md uppercase text-on-surface-variant font-label text-label-sm text-right">Best Lap</th>
                          <th className="py-gutter-sm px-gutter-md uppercase text-on-surface-variant font-label text-label-sm text-right">Inc</th>
                          <th className="py-gutter-sm px-gutter-md uppercase text-on-surface-variant font-label text-label-sm text-right">Pts</th>
                        </tr>
                      </thead>
                      <tbody className="divide-y divide-outline-variant">
                        {filteredRace.map((row) => (
                          <tr
                            key={row.id}
                            className={
                              row.is_player
                                ? 'bg-surface-container-high border-y border-primary'
                                : 'hover:bg-surface-container-high transition-colors'
                            }
                          >
                            <td className="py-gutter-sm px-gutter-md font-mono text-mono-md text-on-surface tabular-nums">
                              {raceClassTab === 'my_class'
                                ? row.finish_position_in_class ?? row.position
                                : row.position}
                            </td>
                            <td className="py-gutter-sm px-gutter-md font-mono text-mono-md text-on-surface-variant tabular-nums">
                              {row.starting_position ? `P${row.starting_position}` : '—'}
                            </td>
                            <td className="py-gutter-sm px-gutter-md">
                              <div className="flex items-center gap-gutter-sm">
                                <span
                                  className="w-1 h-5 rounded-xs shrink-0"
                                  style={{
                                    backgroundColor:
                                      row.livery_colors?.[0] ||
                                      (row.is_player ? 'var(--st-primary)' : 'var(--st-outline)'),
                                  }}
                                />
                                <DriverCarIcon
                                  colors={row.livery_colors}
                                  carName={c.car_name}
                                  discipline={c.discipline}
                                />
                                <span className="font-body text-body-md text-on-surface whitespace-nowrap">
                                  {row.driver_name}
                                </span>
                                {row.is_player && (
                                  <span className="px-gutter-xs py-0.5 rounded-xs bg-surface text-on-primary-container border border-primary font-mono text-mono-sm uppercase">
                                    YOU
                                  </span>
                                )}
                              </div>
                            </td>
                            <td
                              className={`py-gutter-sm px-gutter-md font-mono text-mono-md text-right tabular-nums ${
                                fastestLapRow && row.id === fastestLapRow.id
                                  ? 'text-success'
                                  : 'text-on-surface'
                              }`}
                            >
                              {fmtLapMs(row.best_lap_ms)}
                            </td>
                            <td
                              className={`py-gutter-sm px-gutter-md font-mono text-mono-md text-right tabular-nums ${
                                row.incidents === 0
                                  ? 'text-success'
                                  : row.incidents >= 4
                                    ? 'text-warning'
                                    : 'text-on-surface-variant'
                              }`}
                            >
                              {row.incidents}x
                            </td>
                            <td className="py-gutter-sm px-gutter-md font-mono text-mono-lg text-on-surface text-right tabular-nums">
                              {row.points_awarded}
                            </td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                </div>
              )
            })()}

            {/* Right (5/12): Incident Breakdown & Qualifying Summary */}
            <div className="lg:col-span-5 flex flex-col gap-gutter-lg">
              <article className="bg-surface-container border border-outline-variant rounded p-gutter-xl flex flex-col gap-gutter-md">
                <div className="flex items-center justify-between border-b border-outline-variant pb-gutter-md">
                  <div className="flex items-center gap-gutter-sm">
                    <span className="w-1 h-4 bg-success rounded-xs" aria-hidden="true" />
                    <h2 className="font-headline text-headline-md uppercase text-on-surface m-0">
                      Field Incident Breakdown
                    </h2>
                  </div>
                  <span className="font-mono text-mono-sm text-success tabular-nums">
                    YOU: {playerRaceRow?.incidents ?? 0}x
                  </span>
                </div>
                {data.race_results && data.race_results.length > 0 && (
                  <IncidentBarChart
                    rows={data.race_results}
                    title="Official Race Incidents — All Cars"
                  />
                )}
              </article>

              {data.quali_results && data.quali_results.length > 0 && (
                <article className="bg-surface-container border border-outline-variant rounded overflow-hidden flex flex-col">
                  <div className="px-gutter-xl py-gutter-md bg-surface-container-high border-b border-outline-variant flex items-center justify-between">
                    <h3 className="font-headline text-headline-md uppercase text-on-surface m-0">
                      Qualifying Classification
                    </h3>
                    <span className="font-mono text-mono-sm text-on-surface-variant tabular-nums">
                      TOP {Math.min(10, data.quali_results.length)}
                    </span>
                  </div>
                  <div className="telemetry-scroll overflow-x-auto max-h-[280px] overflow-y-auto">
                    <table className="w-full text-left border-collapse">
                      <thead className="sticky top-0 bg-surface-container-high border-b border-outline-variant">
                        <tr>
                          <th className="py-gutter-xs px-gutter-md font-label text-label-sm uppercase text-on-surface-variant">Pos</th>
                          <th className="py-gutter-xs px-gutter-md font-label text-label-sm uppercase text-on-surface-variant">Driver</th>
                          <th className="py-gutter-xs px-gutter-md font-label text-label-sm uppercase text-on-surface-variant text-right">Best Lap</th>
                        </tr>
                      </thead>
                      <tbody className="divide-y divide-outline-variant">
                        {data.quali_results.slice(0, 10).map((row) => (
                          <tr
                            key={row.id}
                            className={row.is_player ? 'bg-surface-container-high border-y border-primary' : ''}
                          >
                            <td className="py-gutter-xs px-gutter-md font-mono text-mono-sm tabular-nums">{row.position}</td>
                            <td className="py-gutter-xs px-gutter-md font-body text-body-sm text-on-surface">
                              {row.is_player ? `${row.driver_name} (You)` : row.driver_name}
                            </td>
                            <td className="py-gutter-xs px-gutter-md font-mono text-mono-sm text-right tabular-nums">
                              {fmtLapMs(row.best_lap_ms)}
                            </td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                </article>
              )}
            </div>
          </section>

          {/* Telemetry & AI Pace Curve Charts */}
          {((data.lap_telemetry && data.lap_telemetry.length > 0) || data.skill_lap_curve) && (
            <section className="grid grid-cols-1 lg:grid-cols-2 gap-gutter-lg">
              {data.lap_telemetry && data.lap_telemetry.length > 0 && (
                <div className="bg-surface-container border border-outline-variant rounded p-gutter-xl">
                  <LapTelemetryCharts telemetry={data.lap_telemetry} />
                </div>
              )}
              {data.skill_lap_curve && (
                <div className="bg-surface-container border border-outline-variant rounded p-gutter-xl">
                  <AiSkillLapChart
                    curve={data.skill_lap_curve}
                    title="Race Pace Curve — AI Skill % vs. Best Lap Time"
                  />
                </div>
              )}
            </section>
          )}
        </div>
      )}

      {/* Championship Standings & Competing Grid Modal */}
      {showStandingsModal && data.competing_grid && data.competing_grid.length > 0 && (
        <div
          className="fixed inset-0 z-40 bg-black/70 flex items-center justify-center p-4"
          onClick={(e) => {
            if (e.target === e.currentTarget) setShowStandingsModal(false)
          }}
        >
          <div className="bg-surface-container border border-outline rounded max-w-4xl w-full max-h-[85vh] overflow-hidden flex flex-col">
            <div className="px-gutter-xl py-gutter-md bg-surface-container-high border-b border-outline-variant flex items-center justify-between gap-gutter-md">
              <div>
                <h3 className="font-headline text-headline-md uppercase text-on-surface m-0">
                  Championship Standings &amp; Competing Grid
                </h3>
                <span className="font-mono text-mono-sm text-on-surface-variant">
                  {data.competing_grid.length} entries · Click any driver for profile
                </span>
              </div>
              <button
                type="button"
                onClick={() => setShowStandingsModal(false)}
                className="px-gutter-md py-gutter-xs rounded-sm bg-surface text-on-surface-variant border border-outline-variant hover:text-on-surface cursor-pointer font-body text-body-sm"
              >
                Close
              </button>
            </div>
            <div className="telemetry-scroll overflow-auto">
              <table className="w-full text-left border-collapse">
                <thead className="sticky top-0 bg-surface-container-high border-b border-outline-variant">
                  <tr>
                    {data.has_completed_rounds && (
                      <th className="py-gutter-sm px-gutter-md font-label text-label-sm uppercase text-on-surface-variant">Pos</th>
                    )}
                    <th className="py-gutter-sm px-gutter-md font-label text-label-sm uppercase text-on-surface-variant">Car #</th>
                    <th className="py-gutter-sm px-gutter-md font-label text-label-sm uppercase text-on-surface-variant">Driver</th>
                    {new Set(data.competing_grid.map((g) => g.class_name)).size > 1 && (
                      <th className="py-gutter-sm px-gutter-md font-label text-label-sm uppercase text-on-surface-variant">Class</th>
                    )}
                    {data.has_completed_rounds && (
                      <>
                        <th className="py-gutter-sm px-gutter-md font-label text-label-sm uppercase text-on-surface-variant text-right">Pts</th>
                        <th className="py-gutter-sm px-gutter-md font-label text-label-sm uppercase text-on-surface-variant text-right">Wins</th>
                        <th className="py-gutter-sm px-gutter-md font-label text-label-sm uppercase text-on-surface-variant text-right">Pod</th>
                        <th className="py-gutter-sm px-gutter-md font-label text-label-sm uppercase text-on-surface-variant text-right">Poles</th>
                        <th className="py-gutter-sm px-gutter-md font-label text-label-sm uppercase text-on-surface-variant text-right">FL</th>
                      </>
                    )}
                  </tr>
                </thead>
                <tbody className="divide-y divide-outline-variant">
                  {data.competing_grid.map((g, idx) => {
                    const isMulti =
                      new Set(data.competing_grid.map((x) => x.class_name)).size > 1
                    return (
                      <tr
                        key={`${g.driver_name}-${idx}`}
                        className={
                          g.is_player
                            ? 'bg-surface-container-high border-y border-primary'
                            : 'hover:bg-surface-container-high'
                        }
                      >
                        {data.has_completed_rounds && (
                          <td className="py-gutter-sm px-gutter-md font-mono text-mono-md tabular-nums">
                            {g.position ?? '—'}
                          </td>
                        )}
                        <td className="py-gutter-sm px-gutter-md font-mono text-mono-md text-on-surface-variant tabular-nums">
                          #{g.car_number || '—'}
                        </td>
                        <td className="py-gutter-sm px-gutter-md">
                          <div className="flex items-center gap-gutter-sm">
                            <span
                              className="w-1 h-5 rounded-xs shrink-0"
                              style={{
                                backgroundColor:
                                  g.livery_colors?.[0] ||
                                  (g.is_player ? 'var(--st-primary)' : 'var(--st-outline)'),
                              }}
                            />
                            <DriverAvatar name={g.driver_name} isPlayer={g.is_player} size="sm" />
                            <DriverCarIcon
                              colors={g.livery_colors}
                              carName={g.class_name || c.car_name}
                              discipline={c.discipline}
                            />
                            {g.is_player ? (
                              <span className="font-body text-body-md text-on-surface">
                                {fmtDriverLabel(g.driver_name, g.is_player)}
                              </span>
                            ) : (
                              <button
                                type="button"
                                className="text-left font-body text-body-md text-on-surface hover:text-primary hover:underline bg-transparent border-0 p-0 cursor-pointer"
                                onClick={() => openGridDriverProfile(g)}
                                title={`View ${g.driver_name}'s profile & career history`}
                              >
                                {fmtDriverLabel(g.driver_name, g.is_player)}
                              </button>
                            )}
                          </div>
                        </td>
                        {isMulti && (
                          <td className="py-gutter-sm px-gutter-md font-mono text-mono-sm text-on-surface-variant">
                            {g.class_name}
                          </td>
                        )}
                        {data.has_completed_rounds && (
                          <>
                            <td className="py-gutter-sm px-gutter-md font-mono text-mono-lg text-right tabular-nums">
                              {g.points}
                            </td>
                            <td className="py-gutter-sm px-gutter-md font-mono text-mono-md text-right tabular-nums">
                              {g.wins}
                            </td>
                            <td className="py-gutter-sm px-gutter-md font-mono text-mono-md text-right tabular-nums">
                              {g.podiums}
                            </td>
                            <td className="py-gutter-sm px-gutter-md font-mono text-mono-md text-right tabular-nums">
                              {g.poles}
                            </td>
                            <td className="py-gutter-sm px-gutter-md font-mono text-mono-md text-right tabular-nums">
                              {g.fastest_laps}
                            </td>
                          </>
                        )}
                      </tr>
                    )
                  })}
                </tbody>
              </table>
            </div>
          </div>
        </div>
      )}

      {error && (
        <div className="p-gutter-md rounded-sm border border-error bg-error-container text-on-error-container text-body-md">
          {error}
        </div>
      )}

      {logLines.length > 0 && (
        <div className="launch-log">{logLines.join('\n')}</div>
      )}

      {/* Separate Change AI Override Modal */}
      {showAiModal && (
        <div className="fixed inset-0 z-50 bg-black/75 flex items-center justify-center p-4">
          <div className="panel w-full max-w-md space-y-4">
            <h3 className="m-0">Change AI Spread (This Round Only)</h3>
            <p className="text-sm text-[var(--muted)] m-0">
              Override the fixed AI skill range [1–125] for Qualifying + Race. This override is recorded for Round {r.round_number}.
            </p>
            <div className="grid grid-cols-2 gap-3">
              <div className="field">
                <label>Min Skill (1–125)</label>
                <input
                  type="number"
                  min={1}
                  max={125}
                  value={aiMinInput}
                  onChange={(e) => setAiMinInput(Number(e.target.value))}
                />
              </div>
              <div className="field">
                <label>Max Skill (1–125)</label>
                <input
                  type="number"
                  min={1}
                  max={125}
                  value={aiMaxInput}
                  onChange={(e) => setAiMaxInput(Number(e.target.value))}
                />
              </div>
            </div>
            <div className="flex justify-end gap-2">
              <button
                type="button"
                className="btn ghost small"
                onClick={() => setShowAiModal(false)}
              >
                Cancel
              </button>
              <button
                type="button"
                className="btn small"
                disabled={busy}
                onClick={handleSaveAiOverride}
              >
                Save Override
              </button>
            </div>
          </div>
        </div>
      )}
      {/* Career Payout Breakdown Modal */}
      {payoutModal && (
        <div className="fixed inset-0 z-50 bg-black/60 flex items-center justify-center p-4">
          <div className="panel max-w-md w-full space-y-4">
            <div>
              <div className="mono text-[11px] uppercase text-[var(--faint)]">
                Career Mode · {payoutModal.season_year} Season
              </div>
              <h3 className="text-2xl font-bold m-0 mt-0.5">Race Payout Summary</h3>
            </div>
            <div className="space-y-1.5 bg-[var(--panel2)] p-3 rounded-lg border border-[var(--line)]">
              {(payoutModal.line_items || []).map((li, i) => (
                <div key={i} className="flex items-center justify-between text-sm gap-2">
                  <span>{li.label}</span>
                  <span
                    className={`mono font-bold ${
                      li.amount >= 0 ? 'text-[var(--green)]' : 'text-[var(--red)]'
                    }`}
                  >
                    {li.amount >= 0 ? '+' : '-'}${Math.abs(Math.round(li.amount)).toLocaleString()}
                  </span>
                </div>
              ))}
              <div className="flex items-center justify-between text-base font-bold pt-2 mt-2 border-t border-[var(--line)]">
                <span>Net Deposited</span>
                <span
                  className={`mono ${
                    payoutModal.total_awarded >= 0 ? 'text-[var(--green)]' : 'text-[var(--red)]'
                  }`}
                >
                  {payoutModal.total_awarded >= 0 ? '+' : '-'}$
                  {Math.abs(Math.round(payoutModal.total_awarded)).toLocaleString()}
                </span>
              </div>
            </div>
            <div className="flex items-center justify-between text-sm">
              <span className="text-[var(--muted)]">New Bank Balance</span>
              <b className="mono text-lg text-[var(--green)]">
                ${Math.round(payoutModal.new_balance).toLocaleString()}
              </b>
            </div>
            {payoutModal.new_offers_generated > 0 && (
              <div className="p-2.5 rounded-lg border border-[var(--green)] bg-emerald-500/10 text-xs text-[var(--green)]">
                ★ {payoutModal.new_offers_generated} new Contract Offer(s) arrived in your Career Inbox!
              </div>
            )}
            <div className="flex justify-end">
              <button
                type="button"
                className="btn small"
                onClick={() => {
                  setPayoutModal(null)
                  if (onRoundCompleted) onRoundCompleted()
                }}
              >
                Continue to Season Hub →
              </button>
            </div>
          </div>
        </div>
      )}
      <DriverProfileModal
        profile={driverModal}
        fallbackDriver={fallbackDriverModal}
        loading={loadingDriver}
        onClose={() => {
          setDriverModal(null)
          setFallbackDriverModal(null)
          setLoadingDriver(false)
        }}
      />
    </section>
  )
}
