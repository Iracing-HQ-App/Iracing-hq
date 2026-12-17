import React, { useEffect, useRef, useState } from 'react'
import { api } from '../api.js'
import TrackConfigPicker from './TrackConfigPicker.jsx'
import CarGraphic from './CarGraphic.jsx'
import CarInfoCard from './CarInfoCard.jsx'
import TrackInfoCard from './TrackInfoCard.jsx'
import DriverCarIcon from './DriverCarIcon.jsx'

const DISCIPLINES = ['Road', 'Oval', 'Dirt Road', 'Dirt Oval']
const CAR_TYPE_FILTERS = [
  'All Types',
  'Formula / Single Seater',
  'Sports Car / GT',
  'Prototype',
  'Oval',
  'Dirt Road',
  'Dirt Oval',
]
const TOD_OPTIONS = [
  'Morning — 09:00',
  'Late morning — 11:00',
  'Afternoon — 14:00',
  'Late afternoon — 16:30',
  'Sunset — 18:30',
  'Night — 21:00',
]

function calcFloorLaps(targetMiles, trackLen) {
  if (!trackLen || trackLen <= 0) return 1
  return Math.max(1, Math.floor((Number(targetMiles) || 0) / trackLen))
}

function estimateMinutes(laps, trackLen) {
  // Informational estimate (~95 mph avg road pace)
  const totalMi = laps * (trackLen || 2.5)
  return Math.max(5, Math.round((totalMi / 95) * 60))
}

const MULTICLASS_SERIES_PRESETS = {
  imsa_weathertech: { label: 'GTP + LMP2 + GT3', carIds: [174, 128, 169] },
  fia_wec: { label: 'Hypercar + LMGT3', carIds: [196, 169, 173] },
  european_le_mans_series: { label: 'LMP2 + LMP3 + GT3', carIds: [128, 165, 173] },
  imsa_michelin_pilot: { label: 'GT4 + TCR', carIds: [189, 146] },
}

function racesPerWeekendForFormat(fmt) {
  const low = (fmt || '').toLowerCase()
  if (low.includes('tripleheader')) return 3
  if (low.includes('doubleheader')) return 2
  return 1
}

function expandSeriesRounds(seriesObj, racesPerWeekend, baseDefaults, useAuthenticFormat = true) {
  const out = []
  const count = Math.max(1, Math.min(3, Number(racesPerWeekend) || 1))
  const tods = [baseDefaults.tod || 'Afternoon — 14:00', 'Late morning — 11:00', 'Late afternoon — 16:30']
  const seriesSpecs = Array.isArray(seriesObj.weekend_races) && seriesObj.weekend_races.length > 0
    ? seriesObj.weekend_races
    : null
  for (const r of seriesObj.rounds || []) {
    const roundSpecs = useAuthenticFormat
      ? (Array.isArray(r.weekend_races) && r.weekend_races.length > 0 ? r.weekend_races : seriesSpecs)
      : null
    if (roundSpecs) {
      roundSpecs.forEach((spec, k) => {
        const dayOffset = k === 0 ? 0 : 1
        out.push({
          track_id: r.track_id,
          month: r.month,
          day: Math.min(28, Number(r.day || 15) + dayOffset),
          is_substitute: Boolean(r.is_substitute),
          substitute_for: r.substitute_for || null,
          weekend_race_label: spec.label || (roundSpecs.length > 1 ? `Race ${k + 1}` : null),
          ...baseDefaults,
          race_type: spec.race_type || baseDefaults.race_type,
          race_value: Number(spec.race_value || baseDefaults.race_value),
          practice_min: k === 0 ? baseDefaults.practice_min : 0,
          tod: k === 0 ? baseDefaults.tod : tods[k] || baseDefaults.tod,
        })
      })
    } else {
      for (let k = 0; k < count; k++) {
        const dayOffset = k === 0 ? 0 : 1
        out.push({
          track_id: r.track_id,
          month: r.month,
          day: Math.min(28, Number(r.day || 15) + dayOffset),
          is_substitute: Boolean(r.is_substitute),
          substitute_for: r.substitute_for || null,
          weekend_race_label: count > 1 ? `Race ${k + 1}` : null,
          ...baseDefaults,
          practice_min: k === 0 ? baseDefaults.practice_min : 0,
          tod: k === 0 ? baseDefaults.tod : tods[k] || baseDefaults.tod,
        })
      }
    }
  }
  return out
}

function PaintPreviewCell({ driver }) {
  const [imgFailed, setImgFailed] = useState(false)
  const previewUrl = driver.paint_preview_url

  if (previewUrl && !imgFailed) {
    return (
      <div className="inline-flex items-center gap-2.5">
        <div className="w-44 h-[90px] rounded-md overflow-hidden shrink-0 flex items-center justify-center">
          <img
            src={previewUrl}
            alt={`${driver.driverName} car paint`}
            loading="lazy"
            onError={() => setImgFailed(true)}
            className="max-w-full max-h-full w-auto h-auto object-contain rounded-md block"
          />
        </div>
        {!driver.tga_exists && driver.carTgaName && (
          <span className="mono text-[11px] text-[var(--amber)]">
            Missing local .tga
          </span>
        )}
      </div>
    )
  }

  if (driver.carTgaName && !driver.tga_exists) {
    return (
      <span className="mono text-xs text-[var(--amber)]">
        Missing: {driver.carTgaName}
      </span>
    )
  }

  return (
    <span className="mono text-xs text-[var(--muted)]">
      {driver.carTgaName ? `No showroom photo (${driver.carTgaName})` : 'iRacing Paint Scheme'}
    </span>
  )
}

export default function BuilderView({ onCancel, onCreated, onGoTesting, careerContext = null }) {
  const [step, setStep] = useState(careerContext ? 3 : 1)
  const [discipline, setDiscipline] = useState('')
  const [carOwnership, setCarOwnership] = useState('owned') // all | owned | not_owned
  const [carTypeFilter, setCarTypeFilter] = useState('All Types')
  const [carSearch, setCarSearch] = useState('')
  const [trackOwnership, setTrackOwnership] = useState('all') // all | owned | not_owned
  const [cars, setCars] = useState([])
  const [tracks, setTracks] = useState([])
  const [templates, setTemplates] = useState([])
  const [matchedSeries, setMatchedSeries] = useState([])
  const [otherSeries, setOtherSeries] = useState([])
  const [showAllSeries, setShowAllSeries] = useState(false)
  const [selectedSeries, setSelectedSeries] = useState(null)
  const autoAppliedCarIdRef = useRef(null)
  const [racesPerWeekend, setRacesPerWeekend] = useState(1) // 1 | 2 | 3
  const [selectedSeriesEntryFee, setSelectedSeriesEntryFee] = useState(null)
  const [pointsSystems, setPointsSystems] = useState({})
  const [vaultRosters, setVaultRosters] = useState([])
  const [availableRosters, setAvailableRosters] = useState([])
  const [showAllRosters, setShowAllRosters] = useState(false)

  const [selectedCar, setSelectedCar] = useState(null)
  const [isMulticlass, setIsMulticlass] = useState(false)
  const [opponentCarIds, setOpponentCarIds] = useState([])
  const [showUntestedPrompt, setShowUntestedPrompt] = useState(false)

  // Step 3: Calendar, Defaults, Points, Year
  const [seasonYear, setSeasonYear] = useState(
    careerContext?.seasonYear || new Date().getFullYear()
  )
  const [pointsSystemKey, setPointsSystemKey] = useState('modern_f1')
  const [customPointsStr, setCustomPointsStr] = useState('25,18,15,12,10,8,6,4,2,1')
  const [fastestLapBonus, setFastestLapBonus] = useState(false)
  const [poleBonus, setPoleBonus] = useState(false)
  const [defaults, setDefaults] = useState({
    practice_min: 45,
    quali_min: 15,
    quali_laps: 3,
    race_type: 'distance',
    race_value: 60,
    tod: 'Afternoon — 14:00',
  })
  const [rounds, setRounds] = useState([])

  // Step 4: Roster & Name
  const [previewTrackId, setPreviewTrackId] = useState(null)
  const [champName, setChampName] = useState('')
  const [selectedRosterKey, setSelectedRosterKey] = useState(
    careerContext ? '__career_world__' : ''
  )
  const [paintSetVaultId, setPaintSetVaultId] = useState('')
  const [rosterPreview, setRosterPreview] = useState(null)
  const [creating, setCreating] = useState(false)
  const [error, setError] = useState('')

  useEffect(() => {
    Promise.all([
      api.getTemplates(),
      api.getPointsSystems(),
      api.getVaultRosters(),
    ]).then(([tpl, pts, v]) => {
      setTemplates(tpl.templates || [])
      setPointsSystems(pts.points_systems || {})
      setVaultRosters(v.rosters || [])
    })
  }, [])

  // Pre-load locked car & discipline when launched from Career Garage
  useEffect(() => {
    if (!careerContext?.carId) return
    api.getCars({ ownership: 'all' }).then((res) => {
      const found = (res.cars || []).find(
        (c) => Number(c.car_id) === Number(careerContext.carId)
      )
      if (found) {
        setDiscipline(found.discipline || 'Road')
        setSelectedCar(found)
        setShowUntestedPrompt(false)
        setStep(3)
      }
    })
  }, [careerContext?.carId])

  useEffect(() => {
    if (!discipline) return
    const carParams = { ownership: carOwnership }
    if (carTypeFilter !== 'All Types') {
      carParams.car_type = carTypeFilter
    } else if (discipline !== 'Road') {
      carParams.discipline = discipline
    }
    const trackParams = { discipline, ownership: trackOwnership }
    Promise.all([api.getCars(carParams), api.getTracks(trackParams)]).then(([c, t]) => {
      setCars(c.cars || [])
      setTracks(t.tracks || [])
    })
  }, [discipline, carOwnership, carTypeFilter, trackOwnership])

  useEffect(() => {
    if (!selectedCar) return
    const params = {
      car_path: selectedCar.car_path || '',
      car_id: String(selectedCar.car_id || ''),
      show_all: showAllRosters ? 'true' : 'false',
    }
    api
      .getAvailableRosters(params)
      .then((res) => setAvailableRosters(res.rosters || []))
      .catch(() => setAvailableRosters([]))
    api
      .getSeries({ car_id: String(selectedCar.car_id), year: String(seasonYear) })
      .then((res) => {
        setMatchedSeries(res.matched_series || [])
        setOtherSeries(res.other_series || [])
      })
      .catch(() => {
        setMatchedSeries([])
        setOtherSeries([])
      })
  }, [selectedCar, showAllRosters, seasonYear])

  useEffect(() => {
    if (!selectedRosterKey) {
      setRosterPreview(null)
      return
    }
    let params = null
    if (selectedRosterKey.startsWith('vault:')) {
      params = { source: 'vault', vault_id: selectedRosterKey.slice('vault:'.length) }
    } else if (selectedRosterKey.startsWith('airosters:')) {
      params = { source: 'airosters', folder_name: selectedRosterKey.slice('airosters:'.length) }
    }
    if (!params) {
      setRosterPreview(null)
      return
    }
    api
      .getRosterPreview(params)
      .then((d) => setRosterPreview(d))
      .catch(() => setRosterPreview(null))
  }, [selectedRosterKey])

  const applyTemplate = (tpl) => {
    const mapped = tpl.rounds.map((r) => ({
      track_id: r.track_id,
      month: r.month,
      day: r.day,
      is_substitute: false,
      substitute_for: null,
      ...defaults,
    }))
    setRounds(mapped)
    setSelectedSeries(null)
    setRacesPerWeekend(1)
    setSelectedSeriesEntryFee(null)
    if (!champName) setChampName(`${tpl.name} ${seasonYear}`)
  }

  const applyRealSeries = (s, overrideRacesPerWknd = null, { preserveName = false } = {}) => {
    const nextDefaults = {
      ...defaults,
      race_type: s.race_type || 'time',
      race_value: Number(s.race_value || 30),
    }
    const rpw =
      overrideRacesPerWknd != null
        ? overrideRacesPerWknd
        : racesPerWeekendForFormat(s.race_format)
    setDefaults(nextDefaults)
    setSelectedSeries(s)
    setRacesPerWeekend(rpw)
    if (s.points_system_key && pointsSystems[s.points_system_key]) {
      setPointsSystemKey(s.points_system_key)
    }
    setRounds(expandSeriesRounds(s, rpw, nextDefaults, overrideRacesPerWknd == null))
    setSelectedSeriesEntryFee(s.season_entry_fee_usd ?? null)
    if (!preserveName || !champName.trim()) {
      setChampName(`${s.display_name || s.series_name} ${seasonYear}`)
    }
  }

  // Auto-load the matched real-world series calendar when entering Step 4 with no rounds yet
  useEffect(() => {
    if (step !== 4 || !selectedCar) return
    if (rounds.length > 0 || selectedSeries) return
    if (autoAppliedCarIdRef.current === selectedCar.car_id) return
    if (matchedSeries.length === 1 || (careerContext && matchedSeries.length > 0)) {
      autoAppliedCarIdRef.current = selectedCar.car_id
      applyRealSeries(matchedSeries[0], null, { preserveName: true })
    }
  }, [step, selectedCar, matchedSeries, rounds.length, selectedSeries, careerContext])

  const handleToggleWeekendFormat = (nextRpw) => {
    setRacesPerWeekend(nextRpw)
    if (selectedSeries) {
      setRounds(expandSeriesRounds(selectedSeries, nextRpw, defaults, false))
    }
  }

  const addRound = () => {
    const firstTrack = tracks[0]
    const nextMonth = Math.min(12, 3 + rounds.length)
    setRounds((prev) => [
      ...prev,
      {
        track_id: firstTrack ? firstTrack.track_id : 145,
        month: nextMonth,
        day: 15,
        ...defaults,
      },
    ])
  }

  const applyDefaultsToAll = () => {
    setRounds((prev) => prev.map((r) => ({ ...r, ...defaults })))
  }

  const updateRound = (idx, patch) => {
    setRounds((prev) => prev.map((r, i) => (i === idx ? { ...r, ...patch } : r)))
  }

  const moveRound = (idx, delta) => {
    const target = idx + delta
    if (target < 0 || target >= rounds.length) return
    setRounds((prev) => {
      const next = [...prev]
      const tmp = next[idx]
      next[idx] = next[target]
      next[target] = tmp
      return next
    })
  }

  const removeRound = (idx) => {
    setRounds((prev) => prev.filter((_, i) => i !== idx))
  }

  const handleSelectCar = (car) => {
    setSelectedCar(car)
    setOpponentCarIds((prev) => prev.filter((id) => id !== car.car_id))
    setShowUntestedPrompt(!car.has_baseline)
  }

  const toggleOpponentCar = (carId) => {
    if (selectedCar && carId === selectedCar.car_id) return
    setOpponentCarIds((prev) => {
      if (prev.includes(carId)) return prev.filter((id) => id !== carId)
      if (prev.length >= 3) return prev
      return [...prev, carId]
    })
  }

  const handleCreate = async () => {
    setCreating(true)
    setError('')
    try {
      const customPts =
        pointsSystemKey === 'custom'
          ? customPointsStr
              .split(',')
              .map((x) => Number(x.trim()))
              .filter((x) => !Number.isNaN(x))
          : null

      let rosterVaultId = null
      let rosterSourceFolder = null
      if (selectedRosterKey === '__career_world__') {
        rosterSourceFolder = '__career_world__'
      } else if (selectedRosterKey.startsWith('vault:')) {
        rosterVaultId = Number(selectedRosterKey.slice('vault:'.length))
      } else if (selectedRosterKey.startsWith('airosters:')) {
        rosterSourceFolder = selectedRosterKey.slice('airosters:'.length)
      }

      const res = await api.createChampionship({
        name: champName.trim() || `${selectedCar.car_name} Championship ${seasonYear}`,
        discipline,
        car_id: selectedCar.car_id,
        roster_vault_id: rosterVaultId,
        roster_source_folder: rosterSourceFolder,
        paint_set_vault_id: paintSetVaultId ? Number(paintSetVaultId) : null,
        points_system_key: pointsSystemKey,
        custom_points: customPts,
        fastest_lap_bonus: fastestLapBonus,
        pole_bonus: poleBonus,
        default_practice_min: Number(defaults.practice_min),
        default_quali_min: Number(defaults.quali_min),
        default_quali_laps: Number(defaults.quali_laps),
        default_race_type: defaults.race_type,
        default_race_value: Number(defaults.race_value),
        default_tod: defaults.tod,
        season_year: Number(seasonYear),
        is_multiclass: isMulticlass,
        opponent_car_ids: isMulticlass ? opponentCarIds : [],
        allow_untested: true,
        career_id: careerContext?.careerId || null,
        entry_fee: careerContext && selectedSeriesEntryFee != null ? Number(selectedSeriesEntryFee) : null,
        series_id: selectedSeries?.series_id || null,
        champion_prize_usd: selectedSeries?.champion_prize_usd ?? null,
        rounds: rounds.map((r) => ({
          track_id: Number(r.track_id),
          month: Number(r.month),
          day: Number(r.day),
          practice_min: Number(r.practice_min),
          quali_min: Number(r.quali_min),
          quali_laps: Number(r.quali_laps),
          race_type: r.race_type,
          race_value: Number(r.race_value),
          tod: r.tod,
        })),
      })
      const firstR = rounds[0]
      const firstRoundDate = firstR
        ? `${Number(seasonYear)}-${String(Number(firstR.month)).padStart(2, '0')}-${String(Number(firstR.day)).padStart(2, '0')}`
        : null
      onCreated(res.championship_id, {
        name: name || selectedSeries?.series_name || 'Championship',
        firstRoundDate,
        isCareer: Boolean(careerContext?.careerId),
      })
    } catch (err) {
      setError(err.message)
    } finally {
      setCreating(false)
    }
  }

  const canNext =
    (step === 1 && Boolean(discipline)) ||
    (step === 2 && Boolean(selectedCar)) ||
    step === 3

  return (
    <section>
      <button type="button" className="back-link" onClick={onCancel}>
        ← Cancel — back to championships
      </button>
      <h1 className="text-4xl md:text-5xl font-bold leading-none">New championship</h1>

      <div className="flex gap-2 flex-wrap my-4">
        {[
          [1, '1 · Discipline'],
          [2, '2 · Car'],
          [3, '3 · AI Roster & Name'],
          [4, '4 · Tracks & Points'],
        ].map(([num, label]) => (
          <span
            key={num}
            className={`mono text-xs px-3 py-1.5 rounded-full border ${
              step === num
                ? 'bg-[var(--red)] border-[var(--red-dark)] text-white'
                : step > num
                ? 'border-[var(--green)] text-[var(--green)] bg-[var(--panel)]'
                : 'border-[var(--line)] text-[var(--muted)] bg-[var(--panel)]'
            }`}
          >
            {label}
          </span>
        ))}
      </div>

      {/* STEP 1: Discipline */}
      {step === 1 && (
        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3">
          {DISCIPLINES.map((d) => (
            <button
              key={d}
              type="button"
              className={`pick ${discipline === d ? 'sel' : ''}`}
              onClick={() => {
                setDiscipline(d)
                setSelectedCar(null)
              }}
            >
              <h4>{d}</h4>
              <span className="meta">Discipline</span>
            </button>
          ))}
        </div>
      )}

      {/* STEP 2: Car & Single/Multiclass Mode */}
      {step === 2 && (() => {
        const q = carSearch.trim().toLowerCase()
        const visibleCars = q
          ? cars.filter(
              (c) =>
                c.car_name.toLowerCase().includes(q) ||
                c.car_path.toLowerCase().includes(q) ||
                (c.car_type || '').toLowerCase().includes(q)
            )
          : cars
        return (
        <div className="space-y-4">
          <div className="flex items-center justify-between gap-3 flex-wrap">
            <div className="flex items-center gap-2">
              <button
                type="button"
                className={`btn small ${!isMulticlass ? '' : 'ghost'}`}
                onClick={() => {
                  setIsMulticlass(false)
                  setOpponentCarIds([])
                }}
              >
                Single-Class (Default)
              </button>
              <button
                type="button"
                className={`btn small ${isMulticlass ? '' : 'ghost'}`}
                onClick={() => setIsMulticlass(true)}
              >
                Multiclass
              </button>
            </div>
            <div className="flex items-center gap-2 flex-wrap">
              <select
                className="px-2.5 py-1.5 rounded-lg border border-[var(--line)] bg-[var(--panel)] text-sm text-[var(--ink)]"
                value={carTypeFilter}
                onChange={(e) => setCarTypeFilter(e.target.value)}
                aria-label="Filter by car type"
              >
                {CAR_TYPE_FILTERS.map((t) => (
                  <option key={t} value={t}>
                    {t}
                  </option>
                ))}
              </select>
              <select
                className="px-2.5 py-1.5 rounded-lg border border-[var(--line)] bg-[var(--panel)] text-sm text-[var(--ink)]"
                value={carOwnership}
                onChange={(e) => setCarOwnership(e.target.value)}
                aria-label="Filter by ownership"
              >
                <option value="all">All Cars</option>
                <option value="owned">Owned Only</option>
                <option value="not_owned">Not Owned</option>
              </select>
              <input
                type="text"
                placeholder="Search cars..."
                value={carSearch}
                onChange={(e) => setCarSearch(e.target.value)}
                className="px-2.5 py-1.5 rounded-lg border border-[var(--line)] bg-[var(--panel)] text-sm text-[var(--ink)] w-44"
              />
            </div>
          </div>

          <div className="text-sm text-[var(--muted)]">
            Showing <b>{visibleCars.length}</b> car{visibleCars.length === 1 ? '' : 's'}.{' '}
            {isMulticlass
              ? 'Select your car first, then optionally pick 1 to 3 additional opponent car classes.'
              : 'Select the car for your championship.'}
          </div>

          {visibleCars.length === 0 ? (
            <div className="panel text-sm text-[var(--muted)]">
              No cars match the current filters. Try switching Ownership to <b>All Cars</b> or clearing the search box.
            </div>
          ) : (
            <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3 max-h-[520px] overflow-y-auto pr-1">
              {visibleCars.map((car) => (
                <button
                  key={car.car_id}
                  type="button"
                  className={`pick flex flex-col gap-2 ${selectedCar?.car_id === car.car_id ? 'sel' : ''}`}
                  onClick={() => handleSelectCar(car)}
                >
                  <CarGraphic
                    carId={car.car_id}
                    carName={car.car_name}
                    discipline={car.discipline}
                    fullWidth
                  />
                  <div className="flex items-start justify-between gap-2 w-full">
                    <h4 className="leading-tight">{car.car_name}</h4>
                    <span className={`tag shrink-0 ${car.effective_owned ? 'done' : 'todo'}`}>
                      {car.effective_owned ? 'Owned' : 'Not Owned'}
                    </span>
                  </div>
                  <span className="meta mt-auto">
                    {car.car_type || car.discipline} · {car.is_rain_enabled ? 'Rain' : 'Dry'} ·{' '}
                    {car.has_baseline
                      ? `Baseline ${Number(car.baseline_rating).toFixed(1)}`
                      : 'Untested'}
                  </span>
                </button>
              ))}
            </div>
          )}

          {selectedCar && <CarInfoCard carId={selectedCar.car_id} />}

          {isMulticlass && selectedCar && (
            <div className="panel bg-[var(--panel2)] space-y-2.5">
              <div className="flex items-center justify-between flex-wrap gap-2">
                <h4 className="cond text-lg font-bold">
                  Opponent Car Classes ({opponentCarIds.length} / 3 selected)
                </h4>
                <span className="mono text-xs text-[var(--muted)]">
                  Your class: {selectedCar.car_name}
                </span>
              </div>
              <div className="flex gap-2 flex-wrap max-h-40 overflow-y-auto">
                {visibleCars
                  .filter((c) => c.car_id !== selectedCar.car_id)
                  .map((c) => {
                    const active = opponentCarIds.includes(c.car_id)
                    return (
                      <button
                        key={c.car_id}
                        type="button"
                        className={`btn small ${active ? '' : 'ghost'}`}
                        onClick={() => toggleOpponentCar(c.car_id)}
                      >
                        {active ? '✓ ' : '+ '}
                        {c.car_name}
                      </button>
                    )
                  })}
              </div>
            </div>
          )}

          {selectedCar && showUntestedPrompt && (
            <div className="panel border-[var(--amber)] flex items-center justify-between gap-4 flex-wrap">
              <div>
                <h4 className="cond text-lg font-bold text-[var(--amber)]">
                  No AI Pace Rating recorded for {selectedCar.car_name}
                </h4>
                <p className="text-sm text-[var(--muted)] m-0">
                  Run a quick Testing session first to calibrate your Driver Pace, or skip and create as uncalibrated.
                </p>
              </div>
              <div className="flex gap-2">
                <button type="button" className="btn small" onClick={onGoTesting}>
                  Go to Testing
                </button>
                <button
                  type="button"
                  className="btn ghost small"
                  onClick={() => setShowUntestedPrompt(false)}
                >
                  Skip as untested
                </button>
              </div>
            </div>
          )}
        </div>
        )
      })()}

      {/* STEP 3: AI Roster, Paint Vault & Name */}
      {step === 3 && (
        <div className="space-y-4">
          <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
            <div className="field">
              <label>Championship Name</label>
              <input
                value={champName}
                placeholder={`${selectedCar?.car_name || 'Career'} Championship ${seasonYear}`}
                onChange={(e) => setChampName(e.target.value)}
              />
            </div>
            <div className="field">
              <label>Driver Roster (Paint Vault + Documents\iRacing\airosters)</label>
              <select
                value={selectedRosterKey}
                onChange={(e) => setSelectedRosterKey(e.target.value)}
              >
                {careerContext && (
                  <option value="__career_world__">
                    Career Driver World Pool (Living Series Grid)
                  </option>
                )}
                <option value="">Default 20-Driver Club Grid (Auto-generated)</option>
                {availableRosters.map((r) => (
                  <option key={r.key} value={r.key}>
                    {r.name} ({r.driver_count} AI · {r.tga_count} paints ·{' '}
                    {r.source === 'vault' ? 'Vault' : 'airosters — auto-import'})
                  </option>
                ))}
              </select>
              <label className="flex items-center gap-2 mt-1.5 text-xs font-sans normal-case tracking-normal text-[var(--muted)] cursor-pointer">
                <input
                  type="checkbox"
                  checked={showAllRosters}
                  onChange={(e) => setShowAllRosters(e.target.checked)}
                />
                Show all rosters ({availableRosters.length} available)
              </label>
            </div>
          </div>

          {vaultRosters.length > 0 && (
            <div className="field max-w-md">
              <label>Optional Paint Set Swap (from Vault)</label>
              <select
                value={paintSetVaultId}
                onChange={(e) => setPaintSetVaultId(e.target.value)}
              >
                <option value="">Use selected roster&apos;s own paints</option>
                {vaultRosters.map((v) => (
                  <option key={v.id} value={v.id}>
                    {v.name} ({v.tga_count} .tga files)
                  </option>
                ))}
              </select>
            </div>
          )}

          {rosterPreview && (
            <div className="panel bg-[var(--panel2)]">
              <div className="flex items-center justify-between gap-2 flex-wrap mb-2">
                <h4 className="cond text-lg font-bold m-0">
                  All Competing Drivers ({rosterPreview.total_drivers} AI)
                </h4>
                <span className="mono text-xs text-[var(--muted)]">
                  {rosterPreview.folder_name}
                </span>
              </div>
              {rosterPreview.missing_tgas?.length > 0 && (
                <div className="mb-2 text-xs text-[var(--amber)]">
                  Warning: {rosterPreview.missing_tgas.length} missing .tga paint files (e.g.{' '}
                  {rosterPreview.missing_tgas[0].driverName}: {rosterPreview.missing_tgas[0].carTgaName})
                </div>
              )}
              <div className="max-h-[460px] overflow-y-auto overflow-x-auto">
                <table className="results">
                  <thead>
                    <tr>
                      <th>#</th>
                      <th>Driver &amp; Livery</th>
                      <th className="num">Skill</th>
                      <th className="num">Aggr.</th>
                      <th>Paint Job</th>
                    </tr>
                  </thead>
                  <tbody>
                    {(rosterPreview.drivers || []).map((d, i) => (
                      <tr key={i}>
                        <td className="mono">#{d.carNumber || '—'}</td>
                        <td>
                          <span className="inline-flex items-center gap-2">
                            <DriverCarIcon
                              colors={d.livery_colors}
                              carName={selectedCar?.car_name || d.carPath}
                              discipline={discipline}
                            />
                            <b>{d.driverName}</b>
                          </span>
                        </td>
                        <td className="num">{d.driverSkill ?? '—'}</td>
                        <td className="num">{d.driverAggression ?? '—'}</td>
                        <td>
                          <PaintPreviewCell driver={d} />
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>
          )}
        </div>
      )}

      {/* STEP 4: Tracks, Calendar, Points, Season Year & Defaults */}
      {step === 4 && (
        <div className="space-y-5">
          {/* Real-World Series Matched to Selected Car */}
          {(matchedSeries.length > 0 || otherSeries.length > 0) && (
            <div className="space-y-2.5">
              <div className="flex items-center justify-between gap-2 flex-wrap">
                <div>
                  <h3 className="text-xl font-bold m-0">
                    Real-World Series{selectedCar ? ` for ${selectedCar.car_name}` : ''}
                  </h3>
                  <p className="text-xs text-[var(--muted)] m-0">
                    Authentic calendars mapped to all iRacing tracks (you can edit or remove any round you don&apos;t own).
                  </p>
                </div>
                {otherSeries.length > 0 && (
                  <button
                    type="button"
                    className="btn ghost small"
                    onClick={() => setShowAllSeries((v) => !v)}
                  >
                    {showAllSeries
                      ? `Show ${selectedCar?.car_name || 'Car'} Series Only`
                      : `Browse All ${matchedSeries.length + otherSeries.length} Real-World Series`}
                  </button>
                )}
              </div>
              <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-3 max-h-[300px] overflow-y-auto pr-1">
                {(showAllSeries ? [...matchedSeries, ...otherSeries] : matchedSeries).map((s) => {
                  const isSelected = selectedSeries?.series_id === s.series_id
                  return (
                  <button
                    key={s.series_id}
                    type="button"
                    className={`pick text-left ${isSelected ? 'sel' : ''}`}
                    onClick={() => applyRealSeries(s)}
                  >
                    <div className="flex items-start justify-between gap-2 w-full">
                      <h4 className="m-0 leading-tight">{s.display_name || s.series_name}</h4>
                      <div className="flex items-center gap-1 shrink-0">
                        {s.is_historic && <span className="tag">Historic</span>}
                        {s.is_proxy && <span className="tag" title={s.proxy_note || 'Proxy chassis'}>Proxy</span>}
                        <span className="tag todo">Class {s.license_tier}</span>
                      </div>
                    </div>
                    <p className="m-0 mt-1 text-xs">
                      {s.race_format} · {s.race_length_label}
                      {careerContext && s.season_entry_fee_usd > 0
                        ? ` · Entry $${Number(s.season_entry_fee_usd).toLocaleString()}`
                        : ''}
                      {careerContext && s.champion_prize_usd > 0
                        ? ` · P1 Prize $${Number(s.champion_prize_usd).toLocaleString()}`
                        : ''}
                    </p>
                    {s.is_proxy && s.proxy_note && (
                      <div className="text-[11px] text-[var(--muted)] mt-0.5">{s.proxy_note}</div>
                    )}
                    <div className="flex items-center justify-between gap-2 mt-2">
                      <span className="meta !mt-0">
                        {s.total_rounds_count} rounds · {s.owned_rounds_count}/{s.total_rounds_count} tracks owned
                      </span>
                      <span
                        className={`mono text-[11px] font-semibold ${
                          isSelected ? 'text-[var(--green)]' : 'text-[var(--red)]'
                        }`}
                      >
                        {isSelected ? '✓ Selected' : 'Click to load →'}
                      </span>
                    </div>
                  </button>
                  )
                })}
              </div>
            </div>
          )}

          {selectedSeries &&
            !selectedSeries.has_owned_era_car &&
            selectedSeries.substitute_owned_car &&
            Number(selectedCar?.car_id) !== Number(selectedSeries.substitute_owned_car.car_id) && (
              <div className="panel bg-[var(--panel2)] border-[var(--amber)] flex items-center justify-between gap-3 flex-wrap">
                <div className="text-sm">
                  You don&apos;t own the {seasonYear} era chassis for{' '}
                  <b>{selectedSeries.display_name || selectedSeries.series_name}</b>. You can substitute your closest owned car (
                  <b>{selectedSeries.substitute_owned_car.car_name}</b>).
                </div>
                <button
                  type="button"
                  className="btn small"
                  onClick={() => {
                    const sub = cars.find(
                      (c) => Number(c.car_id) === Number(selectedSeries.substitute_owned_car.car_id)
                    )
                    if (sub) setSelectedCar(sub)
                  }}
                >
                  Substitute Closest Owned Era Car
                </button>
              </div>
            )}

          {selectedSeries &&
            MULTICLASS_SERIES_PRESETS[selectedSeries.series_id] &&
            !isMulticlass && (
              <div className="panel bg-[var(--panel2)] border-[var(--amber)] flex items-center justify-between gap-3 flex-wrap">
                <div className="text-sm">
                  <b>{selectedSeries.series_name}</b> is a real-world multiclass series (
                  {MULTICLASS_SERIES_PRESETS[selectedSeries.series_id].label}).
                </div>
                <button
                  type="button"
                  className="btn small"
                  onClick={() => {
                    const preset = MULTICLASS_SERIES_PRESETS[selectedSeries.series_id]
                    const opps = preset.carIds
                      .filter((id) => Number(id) !== Number(selectedCar?.car_id))
                      .slice(0, 3)
                    setIsMulticlass(true)
                    setOpponentCarIds(opps)
                  }}
                >
                  Enable Authentic Multiclass Grid
                </button>
              </div>
            )}

          {/* Oval fallback template only when no road real-world series match */}
          {matchedSeries.length === 0 &&
            templates.filter((t) => discipline && t.discipline === discipline).length > 0 && (
              <div>
                <h3 className="text-xl font-bold mb-2">Suggested {discipline} Schedules</h3>
                <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-3">
                  {templates
                    .filter((t) => t.discipline === discipline)
                    .map((tpl) => (
                      <button
                        key={tpl.key}
                        type="button"
                        className="pick"
                        onClick={() => applyTemplate(tpl)}
                      >
                        <h4>{tpl.name}</h4>
                        <p>{tpl.description}</p>
                        <span className="meta">{tpl.rounds.length} rounds</span>
                      </button>
                    ))}
                </div>
              </div>
            )}

          {/* Season Year & Points System */}
          <div className="panel bg-[var(--panel2)] space-y-3">
            <h4 className="cond text-lg font-bold">Season Year &amp; Points System</h4>
            <div className="grid grid-cols-1 md:grid-cols-4 gap-3">
              <div className="field">
                <label>Season Year (1940+)</label>
                <input
                  type="number"
                  min={1940}
                  max={2100}
                  value={seasonYear}
                  onChange={(e) => setSeasonYear(Number(e.target.value))}
                />
              </div>
              <div className="field md:col-span-2">
                <label>Points System</label>
                <select
                  value={pointsSystemKey}
                  onChange={(e) => setPointsSystemKey(e.target.value)}
                >
                  {Object.entries(pointsSystems).map(([k, v]) => (
                    <option key={k} value={k}>
                      {v.name} — {v.description}
                    </option>
                  ))}
                </select>
              </div>
              <div className="field justify-end">
                <label>Bonus Points</label>
                <div className="flex gap-4 items-center pt-1 text-sm">
                  <label className="flex items-center gap-1.5 cursor-pointer font-sans normal-case tracking-normal text-[var(--ink)]">
                    <input
                      type="checkbox"
                      checked={fastestLapBonus}
                      onChange={(e) => setFastestLapBonus(e.target.checked)}
                    />
                    Fastest Lap (+1)
                  </label>
                  <label className="flex items-center gap-1.5 cursor-pointer font-sans normal-case tracking-normal text-[var(--ink)]">
                    <input
                      type="checkbox"
                      checked={poleBonus}
                      onChange={(e) => setPoleBonus(e.target.checked)}
                    />
                    Pole (+1)
                  </label>
                </div>
              </div>
            </div>
            {pointsSystemKey === 'custom' && (
              <div className="field">
                <label>Custom Points (comma-separated P1, P2, ...)</label>
                <input
                  value={customPointsStr}
                  onChange={(e) => setCustomPointsStr(e.target.value)}
                />
              </div>
            )}
          </div>

          {/* Defaults Bar */}
          <div className="panel bg-[var(--panel2)] space-y-3">
            <h4 className="cond text-lg font-bold">Default Session Settings</h4>
            <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-5 gap-3">
              <div className="field">
                <label>Practice (min)</label>
                <select
                  value={defaults.practice_min}
                  onChange={(e) =>
                    setDefaults({ ...defaults, practice_min: Number(e.target.value) })
                  }
                >
                  {[0, 20, 30, 45, 60, 90].map((m) => (
                    <option key={m} value={m}>
                      {m === 0 ? 'None (Skip Practice)' : `${m} min`}
                    </option>
                  ))}
                </select>
              </div>
              <div className="field">
                <label>Qualifying (min)</label>
                <select
                  value={defaults.quali_min}
                  onChange={(e) =>
                    setDefaults({ ...defaults, quali_min: Number(e.target.value) })
                  }
                >
                  {[10, 15, 20, 30].map((m) => (
                    <option key={m} value={m}>
                      {m} min
                    </option>
                  ))}
                </select>
              </div>
              <div className="field">
                <label>Race Type</label>
                <select
                  value={defaults.race_type}
                  onChange={(e) =>
                    setDefaults({ ...defaults, race_type: e.target.value })
                  }
                >
                  <option value="distance">Distance (miles)</option>
                  <option value="time">Time (minutes)</option>
                </select>
              </div>
              <div className="field">
                <label>
                  {defaults.race_type === 'distance' ? 'Target Miles' : 'Duration (min)'}
                </label>
                <input
                  type="number"
                  min={1}
                  max={1440}
                  value={defaults.race_value}
                  onChange={(e) =>
                    setDefaults({ ...defaults, race_value: Number(e.target.value) })
                  }
                />
              </div>
              <div className="field">
                <label>Time of Day</label>
                <select
                  value={defaults.tod}
                  onChange={(e) => setDefaults({ ...defaults, tod: e.target.value })}
                >
                  {TOD_OPTIONS.map((t) => (
                    <option key={t} value={t}>
                      {t}
                    </option>
                  ))}
                </select>
              </div>
            </div>
            <button
              type="button"
              className="btn ghost small"
              onClick={applyDefaultsToAll}
              disabled={rounds.length === 0}
            >
              Apply defaults to all rounds
            </button>
          </div>

          {/* Rounds List */}
          <div>
            <div className="flex items-center justify-between mb-3 gap-2 flex-wrap">
              <h3 className="text-2xl font-bold">
                Calendar <span className="mono text-sm text-[var(--muted)]">· {rounds.length} rounds</span>
              </h3>
              <div className="flex items-center gap-2 flex-wrap">
                <div className="flex items-center gap-1 border border-[var(--line)] rounded-lg p-0.5 bg-[var(--panel2)]">
                  {[
                    [1, 'Single (1/wknd)'],
                    [2, 'Doubleheader (2/wknd)'],
                    [3, 'Tripleheader (3/wknd)'],
                  ].map(([n, lbl]) => (
                    <button
                      key={n}
                      type="button"
                      className={`btn small ${racesPerWeekend === n ? '' : 'ghost'}`}
                      onClick={() => handleToggleWeekendFormat(n)}
                    >
                      {lbl}
                    </button>
                  ))}
                </div>
                <select
                  className="px-2.5 py-1.5 rounded-lg border border-[var(--line)] bg-[var(--panel)] text-sm text-[var(--ink)]"
                  value={trackOwnership}
                  onChange={(e) => setTrackOwnership(e.target.value)}
                  aria-label="Filter tracks by ownership"
                >
                  <option value="all">All Tracks ({tracks.length})</option>
                  <option value="owned">Owned Tracks Only</option>
                  <option value="not_owned">Not Owned Tracks</option>
                </select>
                {rounds.some((r) => r.is_substitute) && (
                  <button
                    type="button"
                    className="btn ghost small"
                    onClick={() => setRounds((prev) => prev.filter((r) => !r.is_substitute))}
                  >
                    Drop stand-ins
                  </button>
                )}
                <button type="button" className="btn small" onClick={addRound}>
                  + Add round
                </button>
              </div>
            </div>

            {rounds.length === 0 ? (
              <div className="panel border-dashed text-center text-sm text-[var(--muted)]">
                No rounds yet. Click a Real-World Series card above to load its calendar, or click + Add round.
              </div>
            ) : (
              <div className="space-y-3">
                {rounds.map((r, idx) => {
                  const trk = tracks.find((t) => Number(t.track_id) === Number(r.track_id))
                  const tLen = trk ? trk.track_length_miles : 2.5
                  const laps = calcFloorLaps(r.race_value, tLen)
                  const actualMi = (laps * tLen).toFixed(1)
                  const estMin = estimateMinutes(laps, tLen)
                  return (
                    <div key={idx} className="panel space-y-3">
                      <div className="flex items-center gap-2 flex-wrap">
                        <span className="mono text-xs font-bold bg-[var(--red)] text-white px-2 py-1 rounded">
                          R{idx + 1}
                        </span>
                        {r.weekend_race_label && (
                          <span className="tag todo shrink-0">{r.weekend_race_label}</span>
                        )}
                        <TrackConfigPicker
                          compact
                          tracks={tracks}
                          value={r.track_id}
                          onChange={(tid) => {
                            const num = Number(tid)
                            updateRound(idx, { track_id: num, is_substitute: false, substitute_for: null })
                            setPreviewTrackId(num)
                          }}
                        />
                        {trk && (
                          <span className={`tag shrink-0 ${trk.effective_owned ? 'done' : 'next'}`}>
                            {trk.effective_owned ? 'Owned' : 'Not Owned'}
                          </span>
                        )}
                        {r.is_substitute && r.substitute_for && (
                          <span className="tag next shrink-0">
                            Stand-in for {r.substitute_for}
                          </span>
                        )}
                        <button
                          type="button"
                          className="btn ghost small"
                          onClick={() =>
                            setPreviewTrackId(
                              previewTrackId === r.track_id ? null : r.track_id
                            )
                          }
                        >
                          {previewTrackId === r.track_id ? 'Hide Map' : 'Track Map'}
                        </button>
                        <div className="flex gap-1">
                          <button
                            type="button"
                            className="btn ghost small"
                            onClick={() => moveRound(idx, -1)}
                          >
                            ↑
                          </button>
                          <button
                            type="button"
                            className="btn ghost small"
                            onClick={() => moveRound(idx, 1)}
                          >
                            ↓
                          </button>
                          <button
                            type="button"
                            className="btn ghost small"
                            onClick={() => removeRound(idx)}
                          >
                            ×
                          </button>
                        </div>
                      </div>

                      <div className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-6 gap-2.5">
                        <div className="field">
                          <label>Month</label>
                          <input
                            type="number"
                            min={1}
                            max={12}
                            value={r.month}
                            onChange={(e) =>
                              updateRound(idx, { month: Number(e.target.value) })
                            }
                          />
                        </div>
                        <div className="field">
                          <label>Day</label>
                          <input
                            type="number"
                            min={1}
                            max={31}
                            value={r.day}
                            onChange={(e) =>
                              updateRound(idx, { day: Number(e.target.value) })
                            }
                          />
                        </div>
                        <div className="field">
                          <label>Practice (min)</label>
                          <input
                            type="number"
                            min={0}
                            max={240}
                            value={r.practice_min}
                            onChange={(e) =>
                              updateRound(idx, { practice_min: Number(e.target.value) })
                            }
                          />
                        </div>
                        <div className="field">
                          <label>Quali (min)</label>
                          <input
                            type="number"
                            min={1}
                            max={120}
                            value={r.quali_min}
                            onChange={(e) =>
                              updateRound(idx, { quali_min: Number(e.target.value) })
                            }
                          />
                        </div>
                        <div className="field">
                          <label>Race ({r.race_type === 'distance' ? 'mi' : 'min'})</label>
                          <input
                            type="number"
                            min={1}
                            max={1440}
                            value={r.race_value}
                            onChange={(e) =>
                              updateRound(idx, { race_value: Number(e.target.value) })
                            }
                          />
                        </div>
                        <div className="field">
                          <label>Time of Day</label>
                          <select
                            value={r.tod}
                            onChange={(e) => updateRound(idx, { tod: e.target.value })}
                          >
                            {TOD_OPTIONS.map((t) => (
                              <option key={t} value={t}>
                                {t}
                              </option>
                            ))}
                          </select>
                        </div>
                      </div>

                      <div className="mono text-xs text-[var(--muted)]">
                        {r.race_type === 'distance'
                          ? `= ${laps} laps · ${actualMi} mi total (rounded down) · ~${estMin} min est · Historical weather for ${seasonYear}-${String(r.month).padStart(2, '0')}-${String(r.day).padStart(2, '0')}`
                          : `Timed race: ${r.race_value} min · Historical weather for ${seasonYear}-${String(r.month).padStart(2, '0')}-${String(r.day).padStart(2, '0')}`}
                      </div>
                      {previewTrackId === r.track_id && (
                        <div className="pt-2">
                          <TrackInfoCard trackId={r.track_id} />
                        </div>
                      )}
                    </div>
                  )
                })}
              </div>
            )}
          </div>
          <div className="panel bg-[var(--panel2)] grid grid-cols-2 md:grid-cols-5 gap-3 text-sm">
            <div>
              <div className="mono text-[11px] uppercase text-[var(--faint)]">Car</div>
              <b>{selectedCar?.car_name}</b>
            </div>
            <div>
              <div className="mono text-[11px] uppercase text-[var(--faint)]">AI Roster</div>
              <b>
                {selectedRosterKey === '__career_world__'
                  ? 'Career World Pool'
                  : rosterPreview
                  ? `${rosterPreview.total_drivers} AI`
                  : '20-Driver Club Grid'}
              </b>
            </div>
            <div>
              <div className="mono text-[11px] uppercase text-[var(--faint)]">Season Year</div>
              <b>{seasonYear}</b>
            </div>
            <div>
              <div className="mono text-[11px] uppercase text-[var(--faint)]">Calendar</div>
              <b>{rounds.length} rounds</b>
            </div>
            <div>
              <div className="mono text-[11px] uppercase text-[var(--faint)]">Points</div>
              <b>{pointsSystems[pointsSystemKey]?.name || pointsSystemKey}</b>
            </div>
          </div>
        </div>
      )}

      {error && (
        <div className="mt-4 p-3 rounded-lg border border-[var(--red)] bg-red-950/30 text-sm text-red-200">
          {error}
        </div>
      )}

      <div className="flex items-center gap-3 mt-6">
        <button
          type="button"
          className="btn ghost"
          disabled={step === 1 || creating}
          onClick={() => setStep((s) => Math.max(1, s - 1))}
        >
          ← Back
        </button>
        {step < 4 ? (
          <button
            type="button"
            className="btn"
            disabled={!canNext}
            onClick={() => setStep((s) => Math.min(4, s + 1))}
          >
            Next →
          </button>
        ) : (
          <button
            type="button"
            className="btn"
            disabled={creating || rounds.length === 0}
            onClick={handleCreate}
          >
            {creating ? 'Fetching weather & creating...' : 'Create championship'}
          </button>
        )}
      </div>
    </section>
  )
}
