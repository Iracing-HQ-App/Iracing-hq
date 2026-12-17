import React, { useEffect, useMemo, useState } from 'react'
import { api } from '../api.js'
import TrackConfigPicker from './TrackConfigPicker.jsx'
import CarInfoCard from './CarInfoCard.jsx'
import TrackInfoCard from './TrackInfoCard.jsx'

const WEATHER_PRESETS = [
  { code: 0, label: 'Clear', wet: false },
  { code: 1, label: 'Partly Cloudy', wet: false },
  { code: 2, label: 'Mostly Cloudy', wet: false },
  { code: 3, label: 'Overcast', wet: false },
  { code: 6, label: 'Light Rain', wet: true },
  { code: 7, label: 'Rain', wet: true },
  { code: 9, label: 'Rain Spotty', wet: true },
]

const TOD_OPTIONS = [
  { value: 'morning', label: 'Morning (09:00)' },
  { value: 'noon', label: 'Noon (12:00)' },
  { value: 'afternoon', label: 'Afternoon (14:30)' },
  { value: 'late_afternoon', label: 'Late Afternoon (17:00)' },
]

const CAR_TYPE_OPTIONS = [
  'All Types',
  'Formula / Single Seater',
  'Sports Car / GT',
  'Prototype',
  'Oval',
  'Dirt Road',
  'Dirt Oval',
]

export default function TestingView({ onBack, careerContext = null }) {
  const [cars, setCars] = useState([])
  const [tracks, setTracks] = useState([])
  const [carTypeFilter, setCarTypeFilter] = useState('All Types')
  const [carOwnership, setCarOwnership] = useState(careerContext ? 'all' : 'owned') // all | owned | not_owned
  const [trackOwnership, setTrackOwnership] = useState('all') // all | owned | not_owned
  const [carSearch, setCarSearch] = useState('')
  const [trackSearch, setTrackSearch] = useState('')
  const [selectedCarId, setSelectedCarId] = useState(
    careerContext?.carId ? String(careerContext.carId) : ''
  )
  const [selectedTrackId, setSelectedTrackId] = useState('')
  const [weatherEventType, setWeatherEventType] = useState(1)
  const [timeOfDay, setTimeOfDay] = useState('afternoon')
  const [activeSession, setActiveSession] = useState(null)
  const [syncResult, setSyncResult] = useState(null)
  const [logLines, setLogLines] = useState([])
  const [busy, setBusy] = useState(false)
  const [rescanning, setRescanning] = useState(false)
  const [error, setError] = useState('')

  const appendLog = (line) => setLogLines((prev) => [...prev, line])

  const loadCatalog = (rescan = false) => {
    const carParams = { ownership: carOwnership }
    if (carTypeFilter !== 'All Types') carParams.car_type = carTypeFilter
    if (rescan) carParams.rescan = 'true'
    const trackParams = { ownership: trackOwnership }
    if (rescan) trackParams.rescan = 'true'

    return Promise.all([api.getCars(carParams), api.getTracks(trackParams)]).then(
      ([c, t]) => {
        setCars(c.cars || [])
        setTracks(t.tracks || [])
      }
    )
  }

  useEffect(() => {
    loadCatalog(false)
  }, [carTypeFilter, carOwnership, trackOwnership])

  const handleRefreshOwned = async () => {
    setRescanning(true)
    try {
      await loadCatalog(true)
    } finally {
      setRescanning(false)
    }
  }

  const filteredCars = useMemo(() => {
    const q = carSearch.trim().toLowerCase()
    if (!q) return cars
    return cars.filter(
      (c) =>
        c.car_name.toLowerCase().includes(q) ||
        c.car_path.toLowerCase().includes(q) ||
        (c.car_type || '').toLowerCase().includes(q) ||
        c.discipline.toLowerCase().includes(q)
    )
  }, [cars, carSearch])

  const filteredTracks = useMemo(() => {
    const q = trackSearch.trim().toLowerCase()
    if (!q) return tracks
    return tracks.filter(
      (t) =>
        t.display_name.toLowerCase().includes(q) ||
        (t.country || '').toLowerCase().includes(q)
    )
  }, [tracks, trackSearch])

  const selectedCar = cars.find((c) => String(c.car_id) === String(selectedCarId))
  const selectedTrack = tracks.find((t) => String(t.track_id) === String(selectedTrackId))
  const rainAllowed = Boolean(selectedCar?.is_rain_enabled)

  useEffect(() => {
    if (selectedCar && !selectedCar.is_rain_enabled && (weatherEventType === 6 || weatherEventType === 7 || weatherEventType === 9)) {
      setWeatherEventType(3)
    }
  }, [selectedCar, weatherEventType])

  const handleStartTest = async () => {
    if (!selectedCar || !selectedTrack) return
    setBusy(true)
    setError('')
    setSyncResult(null)
    try {
      const effectiveWeather =
        !rainAllowed && (weatherEventType === 6 || weatherEventType === 7 || weatherEventType === 9)
          ? 3
          : weatherEventType
      const res = await api.startTestSession({
        car_id: selectedCar.car_id,
        track_id: selectedTrack.track_id,
        weather_event_type: effectiveWeather,
        time_of_day: timeOfDay,
        career_id: careerContext?.careerId || null,
      })
      setActiveSession(res.session)
      const wLabel =
        WEATHER_PRESETS.find((w) => w.code === effectiveWeather)?.label ||
        'Partly Cloudy'
      const tLabel =
        TOD_OPTIONS.find((t) => t.value === timeOfDay)?.label || 'Afternoon'
      const testLine =
        Array.isArray(res.test_drivers) && res.test_drivers.length > 0
          ? `✓ ${res.target_year} Test-day grid (${res.test_drivers.length} drivers): ${res.test_drivers
              .map((d) => `#${d.carNumber} ${d.driverName}`)
              .join(', ')}`
          : null
      setLogLines(
        [
          `✓ Temporary Practice-only season written: ${res.season_file}`,
          `✓ 120 min · Practice · AI Pace: Calibrating · ${wLabel} · ${tLabel}`,
          testLine,
          `→ Open "${res.season_name}" in iRacing AI Seasons, complete laps, exit iRacing, then click Sync Baseline.`,
        ].filter(Boolean)
      )
    } catch (err) {
      setError(err.message)
    } finally {
      setBusy(false)
    }
  }

  const handleSync = async () => {
    if (!activeSession) return
    setBusy(true)
    setError('')
    try {
      const res = await api.syncTestSession(activeSession.id)
      setSyncResult(res)
      appendLog(
        `✓ AI Pace Rating synced: Overall ${res.baseline_all ?? '—'}%, Road ${res.baseline_road ?? '—'}%`
      )
      appendLog(
        `✓ Derived spread: ${res.derived_spread.min_skill}–${res.derived_spread.max_skill}% · Attached to ${res.attached_championships} untested championship(s)`
      )
      if (res.career_evaluation) {
        const ce = res.career_evaluation
        appendLog(
          ce.is_evaluated
            ? `★ CAREER EVALUATION PASSED (${Number(ce.eval_rating).toFixed(1)}% >= 50.0%)! Car cleared for Career Championships.`
            : `! Career Evaluation not yet passed (${Number(ce.eval_rating).toFixed(1)}% < 50.0%). Run another test to improve your pace.`
        )
      }
      if (res.temp_file_deleted) {
        appendLog('✓ Temporary test season JSON cleaned up safely.')
      }
    } catch (err) {
      setError(err.message)
    } finally {
      setBusy(false)
    }
  }

  const activeWeatherLabel =
    WEATHER_PRESETS.find((w) => w.code === weatherEventType)?.label || 'Partly Cloudy'
  const activeTodLabel =
    TOD_OPTIONS.find((t) => t.value === timeOfDay)?.label || 'Afternoon (14:30)'

  return (
    <section>
      <button type="button" className="back-link" onClick={onBack}>
        ← All championships
      </button>
      <div className="flex items-center justify-between gap-4 flex-wrap">
        <div>
          <h1 className="text-4xl md:text-5xl font-bold leading-none">Testing</h1>
          <p className="text-[var(--muted)] mt-2 max-w-2xl text-sm">
            Any car, any track — 120-minute Practice session to calibrate your AI Pace Rating.
          </p>
        </div>
        <button
          type="button"
          className="btn ghost small"
          onClick={handleRefreshOwned}
          disabled={rescanning}
        >
          {rescanning ? 'Scanning iRacing...' : 'Refresh Owned Content'}
        </button>
      </div>

      <div className="grid grid-cols-1 md:grid-cols-2 gap-4 mt-6">
        {/* Car searchable dropdown with Type & Owned/Not Owned filters */}
        <div className="panel space-y-3">
          <h2 className="text-2xl font-bold">1 · Car</h2>
          <div className="grid grid-cols-2 gap-2">
            <div className="field">
              <label htmlFor="carTypeFilter">Car Type</label>
              <select
                id="carTypeFilter"
                value={carTypeFilter}
                onChange={(e) => setCarTypeFilter(e.target.value)}
              >
                {CAR_TYPE_OPTIONS.map((t) => (
                  <option key={t} value={t}>
                    {t}
                  </option>
                ))}
              </select>
            </div>
            <div className="field">
              <label htmlFor="carOwnership">Ownership</label>
              <select
                id="carOwnership"
                value={carOwnership}
                onChange={(e) => setCarOwnership(e.target.value)}
              >
                <option value="all">All Cars</option>
                <option value="owned">Owned Only</option>
                <option value="not_owned">Not Owned</option>
              </select>
            </div>
          </div>
          <div className="field">
            <label htmlFor="carSearch">Search Cars</label>
            <input
              id="carSearch"
              type="text"
              placeholder="Filter by car name or type..."
              value={carSearch}
              onChange={(e) => setCarSearch(e.target.value)}
            />
          </div>
          <div className="field">
            <label htmlFor="testCar">Select Car ({filteredCars.length})</label>
            <select
              id="testCar"
              value={selectedCarId}
              onChange={(e) => setSelectedCarId(e.target.value)}
            >
              <option value="">Choose a car…</option>
              {filteredCars.map((c) => (
                <option key={c.car_id} value={c.car_id}>
                  [{c.effective_owned ? 'Owned' : 'Not Owned'}] {c.car_name} · {c.car_type || c.discipline}
                  {c.has_baseline ? ` (Baseline ${Number(c.baseline_rating).toFixed(1)})` : ''}
                </option>
              ))}
            </select>
            {selectedCar && (
              <span className="mono text-xs text-[var(--muted)]">
                {selectedCar.effective_owned ? 'Owned' : 'Not Owned'} ·{' '}
                {selectedCar.is_rain_enabled
                  ? 'Rain-enabled'
                  : 'Dry-only (rain presets locked to dry)'}
              </span>
            )}
          </div>
        </div>

        {/* Track searchable dropdown with Owned/Not Owned filter */}
        <div className="panel space-y-3">
          <h2 className="text-2xl font-bold">2 · Track</h2>
          <div className="field">
            <label htmlFor="trackOwnership">Ownership</label>
            <select
              id="trackOwnership"
              value={trackOwnership}
              onChange={(e) => setTrackOwnership(e.target.value)}
            >
              <option value="all">All Tracks</option>
              <option value="owned">Owned Only</option>
              <option value="not_owned">Not Owned</option>
            </select>
          </div>
          <div className="field">
            <label htmlFor="trackSearch">Search Tracks</label>
            <input
              id="trackSearch"
              type="text"
              placeholder="Filter by circuit or country..."
              value={trackSearch}
              onChange={(e) => setTrackSearch(e.target.value)}
            />
          </div>
          <TrackConfigPicker
            tracks={filteredTracks}
            value={selectedTrackId}
            onChange={(tid) => setSelectedTrackId(tid)}
          />
        </div>
      </div>

      {/* Official iRacing Car & Track Info Cards (fetched on-demand & cached locally) */}
      {(selectedCar || selectedTrack) && (
        <div className="space-y-4 mt-4">
          {selectedCar && <CarInfoCard carId={selectedCar.car_id} />}
          {selectedTrack && (
            <TrackInfoCard
              trackId={selectedTrack.track_id}
              svgPath={selectedTrack.svg_path}
              title={selectedTrack.display_name}
            />
          )}
        </div>
      )}

      {/* Weather & Time of Day Controls */}
      <div className="panel mt-4 space-y-3">
        <h2 className="text-2xl font-bold">3 · Weather &amp; Time of Day</h2>
        <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
          <div className="field">
            <label htmlFor="testWeather">Weather Condition</label>
            <select
              id="testWeather"
              value={weatherEventType}
              onChange={(e) => setWeatherEventType(Number(e.target.value))}
            >
              {WEATHER_PRESETS.map((w) => {
                const disabled = w.wet && selectedCar && !rainAllowed
                return (
                  <option key={w.code} value={w.code} disabled={disabled}>
                    {w.label}{disabled ? ' — Dry car only' : ''}
                  </option>
                )
              })}
            </select>
          </div>
          <div className="field">
            <label htmlFor="testTod">Time of Day</label>
            <select
              id="testTod"
              value={timeOfDay}
              onChange={(e) => setTimeOfDay(e.target.value)}
            >
              {TOD_OPTIONS.map((t) => (
                <option key={t.value} value={t.value}>
                  {t.label}
                </option>
              ))}
            </select>
          </div>
        </div>
      </div>

      <div className="panel mt-4">
        <h3>Test Session</h3>
        <div className="session-meta">
          <div>
            <span>Practice</span>
            <b>120 min · Practice · AI Pace: Calibrating</b>
          </div>
          <div>
            <span>Conditions</span>
            <b>
              {activeWeatherLabel} · {activeTodLabel}
            </b>
          </div>
          <div>
            <span>Car · Track</span>
            <b>
              {selectedCar && selectedTrack
                ? `${selectedCar.car_name} @ ${selectedTrack.display_name}`
                : 'Choose a car and track above'}
            </b>
          </div>
        </div>

        <div className="flex items-center gap-3 flex-wrap">
          <button
            type="button"
            className="btn"
            disabled={!selectedCar || !selectedTrack || busy}
            onClick={handleStartTest}
          >
            Start test session →
          </button>

          {activeSession && !syncResult && (
            <button
              type="button"
              className="btn ghost"
              disabled={busy}
              onClick={handleSync}
            >
              Sync AI Pace Rating
            </button>
          )}
        </div>

        {error && (
          <div className="mt-3 p-3 rounded-lg border border-[var(--red)] bg-red-500/10 text-sm text-[var(--red)]">
            {error}
          </div>
        )}

        {syncResult && (
          <div className="mt-4 p-3 rounded-lg bg-[var(--panel2)] border border-[var(--green)] text-sm">
            <b className="text-[var(--green)]">Baseline synced!</b>{' '}
            __all: <b>{syncResult.baseline_all ?? '—'}</b> · _road_course:{' '}
            <b>{syncResult.baseline_road ?? '—'}</b> · Fixed AI spread:{' '}
            <b>
              {syncResult.derived_spread.min_skill}–{syncResult.derived_spread.max_skill}%
            </b>
          </div>
        )}

        {logLines.length > 0 && (
          <div className="launch-log">{logLines.join('\n')}</div>
        )}
      </div>
    </section>
  )
}
