import React, { useEffect, useState } from 'react'
import { api } from '../api.js'
import TrackMapSvg from './TrackMapSvg.jsx'
import CarGraphic from './CarGraphic.jsx'

export default function MarqueeView({ onOpenWeekendDirect, onOpenChampionship }) {
  const [catalog, setCatalog] = useState([])
  const [activeEvents, setActiveEvents] = useState([])
  const [completedEvents, setCompletedEvents] = useState([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')

  // Selected Event Page state
  const [selectedKey, setSelectedKey] = useState(null)
  const [selectedYear, setSelectedYear] = useState(2024)
  const [selectedClassKey, setSelectedClassKey] = useState('')
  const [selectedCarId, setSelectedCarId] = useState('')
  const [selectedRaceVal, setSelectedRaceVal] = useState(120)
  const [showUnownedCars, setShowUnownedCars] = useState(false)
  const [preview, setPreview] = useState(null)
  const [previewLoading, setPreviewLoading] = useState(false)
  const [starting, setStarting] = useState(false)

  const loadCatalog = async () => {
    setLoading(true)
    setError('')
    try {
      const res = await api.listMarqueeEvents()
      setCatalog(res.events || [])
      setActiveEvents(res.active_events || [])
      setCompletedEvents(res.completed_events || [])
    } catch (err) {
      setError(err.message)
    } finally {
      setLoading(false)
    }
  }

  useEffect(() => {
    loadCatalog()
  }, [])

  const openEventPage = (ev) => {
    setSelectedKey(ev.key)
    setSelectedYear(ev.default_year || 2024)
    setSelectedClassKey(ev.classes?.[0]?.key || '')
    setSelectedRaceVal(ev.default_race_value || 120)
    setSelectedCarId('')
    setPreview(null)
    setError('')
  }

  useEffect(() => {
    if (!selectedKey) return
    let cancelled = false
    const run = async () => {
      setPreviewLoading(true)
      setError('')
      try {
        const res = await api.previewMarqueeEvent(selectedKey, {
          year: selectedYear,
          class_key: selectedClassKey || '',
        })
        if (cancelled) return
        setPreview(res)
        const clsList = res.classes || []
        const activeCls = clsList.find((c) => c.key === selectedClassKey) || clsList[0]
        if (activeCls) {
          if (activeCls.key !== selectedClassKey) setSelectedClassKey(activeCls.key)
          const ownedCars = (activeCls.cars || []).filter((c) => c.effective_owned)
          const pool = ownedCars.length > 0 ? ownedCars : activeCls.cars || []
          if (pool.length > 0 && !pool.some((c) => String(c.car_id) === String(selectedCarId))) {
            setSelectedCarId(String(pool[0].car_id))
          }
        }
      } catch (err) {
        if (!cancelled) setError(err.message)
      } finally {
        if (!cancelled) setPreviewLoading(false)
      }
    }
    run()
    return () => {
      cancelled = true
    }
  }, [selectedKey, selectedYear, selectedClassKey])

  const handleStartEvent = async () => {
    if (!selectedKey || !selectedCarId) return
    setStarting(true)
    setError('')
    try {
      const res = await api.startMarqueeEvent(selectedKey, {
        year: Number(selectedYear),
        class_key: selectedClassKey,
        car_id: Number(selectedCarId),
        race_value: Number(selectedRaceVal),
      })
      if (onOpenWeekendDirect && res.championship_id && res.round_id) {
        onOpenWeekendDirect(res.championship_id, res.round_id)
      } else if (onOpenChampionship && res.championship_id) {
        onOpenChampionship(res.championship_id)
      }
    } catch (err) {
      setError(err.message)
    } finally {
      setStarting(false)
    }
  }

  // --- DEDICATED THEMED EVENT PAGE ---
  if (selectedKey) {
    const baseEv = catalog.find((e) => e.key === selectedKey) || preview?.event
    const accent = baseEv?.accent_hex || '#e8521a'
    const classesList = preview?.classes || []
    const activeCls = classesList.find((c) => c.key === selectedClassKey) || classesList[0]
    const allClassCars = activeCls?.cars || []
    const visibleCars = showUnownedCars
      ? allClassCars
      : allClassCars.filter((c) => c.effective_owned)
    const pickedCar =
      allClassCars.find((c) => String(c.car_id) === String(selectedCarId)) ||
      visibleCars[0] ||
      allClassCars[0] ||
      null

    return (
      <section className="flex flex-col gap-gutter-lg">
        <div>
          <button
            type="button"
            onClick={() => setSelectedKey(null)}
            className="inline-flex items-center gap-1 font-mono text-mono-sm uppercase text-on-surface-variant hover:text-on-surface bg-transparent border-0 p-0 cursor-pointer"
          >
            <span className="material-symbols-outlined text-[16px]" aria-hidden="true">arrow_back</span>
            <span>All Marquee Events</span>
          </button>
        </div>

        {/* Themed Dark Carbon Event Hero Banner */}
        <header
          className="rounded overflow-hidden border border-outline-variant bg-[#0f141c] text-white"
          style={{ borderTop: `4px solid ${accent}` }}
        >
          <div className="p-gutter-xl grid grid-cols-1 lg:grid-cols-12 gap-gutter-lg items-center">
            <div className="lg:col-span-8 flex flex-col gap-gutter-sm">
              <div className="flex items-center gap-gutter-sm flex-wrap">
                <span
                  className="inline-flex items-center gap-1.5 px-2.5 py-0.5 rounded-xs font-mono text-[10px] uppercase font-bold text-white"
                  style={{ backgroundColor: accent }}
                >
                  <span className="material-symbols-outlined text-[14px]" aria-hidden="true">
                    {baseEv?.icon || 'emoji_events'}
                  </span>
                  Marquee Event
                </span>
                <span className="font-mono text-mono-sm text-slate-300">
                  {baseEv?.location} · {baseEv?.track_length_miles ? `${baseEv.track_length_miles.toFixed(2)} mi` : ''}
                </span>
                {preview?.race_date && (
                  <span className="px-2 py-0.5 rounded-xs bg-white/10 font-mono text-[11px] text-white tabular-nums">
                    {preview.race_date}
                  </span>
                )}
              </div>

              <h1 className="font-headline text-3xl md:text-5xl uppercase tracking-tight m-0 leading-none text-white">
                {baseEv?.name}
              </h1>
              <p className="text-body-md text-slate-300 m-0 max-w-2xl">
                {baseEv?.era_history}
              </p>
            </div>

            <div className="lg:col-span-4 flex items-center justify-center bg-black/30 rounded p-4 border border-white/10 min-h-[150px]">
              {baseEv?.track_id && (
                <TrackMapSvg
                  trackId={baseEv.track_id}
                  trackName={baseEv.track_name}
                  className="w-full h-32 object-contain"
                />
              )}
            </div>
          </div>
        </header>

        {error && (
          <div className="p-gutter-md rounded-sm border border-error bg-error-container text-on-error-container text-body-sm">
            {error}
          </div>
        )}

        {/* 2-Column Configurator & Real-World Preview */}
        <div className="grid grid-cols-1 xl:grid-cols-12 gap-gutter-lg items-start">
          {/* Left 7 Cols: Year, Class, Car, Race Length & Launch */}
          <div className="xl:col-span-7 flex flex-col gap-gutter-lg">
            <section className="bg-surface-container border border-outline-variant rounded p-gutter-xl flex flex-col gap-gutter-lg">
              <div className="flex items-center justify-between gap-2 flex-wrap">
                <div className="flex items-center gap-gutter-sm">
                  <span className="w-1 h-4 rounded-xs" style={{ backgroundColor: accent }} aria-hidden="true" />
                  <h2 className="font-headline text-headline-md uppercase text-on-surface m-0">
                    Event Setup
                  </h2>
                </div>
                {previewLoading && (
                  <span className="font-mono text-mono-sm text-on-surface-muted">Loading era grid...</span>
                )}
              </div>

              {/* Season Year & Race Length */}
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-gutter-md">
                <div className="flex flex-col gap-1">
                  <label className="font-mono text-[10px] uppercase text-on-surface-muted">
                    Season Year / Era
                  </label>
                  <select
                    value={selectedYear}
                    onChange={(e) => setSelectedYear(Number(e.target.value))}
                    className="px-gutter-md py-2 rounded-sm border border-outline bg-surface text-on-surface font-body text-body-sm cursor-pointer"
                  >
                    {(baseEv?.years || []).slice().reverse().map((yr) => (
                      <option key={yr} value={yr}>
                        {baseEv?.year_labels?.[String(yr)] || `${yr} Season`}
                      </option>
                    ))}
                  </select>
                </div>

                <div className="flex flex-col gap-1">
                  <label className="font-mono text-[10px] uppercase text-on-surface-muted">
                    Race Length
                  </label>
                  <select
                    value={selectedRaceVal}
                    onChange={(e) => setSelectedRaceVal(Number(e.target.value))}
                    className="px-gutter-md py-2 rounded-sm border border-outline bg-surface text-on-surface font-body text-body-sm cursor-pointer"
                  >
                    {(baseEv?.race_length_options || []).map((opt) => (
                      <option key={opt.value} value={opt.value}>
                        {opt.label}
                      </option>
                    ))}
                  </select>
                </div>
              </div>

              {/* Class Selector */}
              {classesList.length > 1 && (
                <div className="flex flex-col gap-1.5">
                  <div className="font-mono text-[10px] uppercase text-on-surface-muted">
                    Choose Your Class
                  </div>
                  <div className="flex items-center gap-gutter-sm flex-wrap">
                    {classesList.map((cls) => (
                      <button
                        key={cls.key}
                        type="button"
                        onClick={() => setSelectedClassKey(cls.key)}
                        className={`px-gutter-md py-1.5 rounded-sm border font-headline text-label-sm uppercase cursor-pointer transition-colors ${
                          selectedClassKey === cls.key
                            ? 'text-white border-transparent'
                            : 'bg-surface text-on-surface-variant border-outline-variant hover:text-on-surface'
                        }`}
                        style={selectedClassKey === cls.key ? { backgroundColor: accent } : undefined}
                      >
                        {cls.label}
                      </button>
                    ))}
                  </div>
                </div>
              )}

              {/* Car Selector */}
              <div className="flex flex-col gap-2">
                <div className="flex items-center justify-between gap-2 flex-wrap">
                  <span className="font-mono text-[10px] uppercase text-on-surface-muted">
                    Choose Your Car ({visibleCars.length} {showUnownedCars ? 'total' : 'owned in iRacing'})
                  </span>
                  <label className="inline-flex items-center gap-1.5 font-mono text-[11px] text-on-surface-muted cursor-pointer select-none">
                    <input
                      type="checkbox"
                      checked={showUnownedCars}
                      onChange={(e) => setShowUnownedCars(e.target.checked)}
                    />
                    <span>Show all eligible cars</span>
                  </label>
                </div>

                {visibleCars.length === 0 ? (
                  <div className="p-gutter-md rounded-sm border border-dashed border-outline text-body-sm text-on-surface-variant">
                    No owned iRacing cars detected for this class. Toggle &ldquo;Show all eligible cars&rdquo; or pick another class.
                  </div>
                ) : (
                  <div className="grid grid-cols-1 sm:grid-cols-2 gap-gutter-sm max-h-[240px] overflow-y-auto telemetry-scroll">
                    {visibleCars.map((car) => {
                      const active = String(car.car_id) === String(pickedCar?.car_id)
                      return (
                        <button
                          key={car.car_id}
                          type="button"
                          onClick={() => setSelectedCarId(String(car.car_id))}
                          className={`p-gutter-sm rounded-sm border text-left cursor-pointer transition-colors flex items-center justify-between gap-2 ${
                            active
                              ? 'bg-surface-container-high border-primary'
                              : 'bg-surface border-outline-variant hover:border-outline'
                          }`}
                        >
                          <div className="min-w-0">
                            <div className="text-body-sm font-semibold text-on-surface truncate">
                              {car.car_name}
                            </div>
                            <div className="font-mono text-[10px] text-on-surface-muted">
                              Class {car.license_tier} · {car.effective_owned ? 'Owned' : 'Not Owned'}
                            </div>
                          </div>
                          {active && (
                            <span className="material-symbols-outlined text-[18px] text-primary shrink-0">
                              check_circle
                            </span>
                          )}
                        </button>
                      )
                    })}
                  </div>
                )}
              </div>

              {/* Start Marquee Event CTA */}
              <div className="pt-gutter-sm border-t border-outline-variant flex items-center justify-between gap-gutter-md flex-wrap">
                <div className="font-mono text-mono-sm text-on-surface-variant">
                  {preview
                    ? `${preview.grid_total} real-world AI entries · ${preview.distinct_cars} manufacturer chassis`
                    : 'Preparing entry list...'}
                </div>
                <button
                  type="button"
                  disabled={starting || !pickedCar}
                  onClick={handleStartEvent}
                  className="inline-flex items-center gap-gutter-sm px-gutter-xl py-2.5 rounded-sm text-white font-headline font-bold text-label-lg uppercase cursor-pointer disabled:opacity-40"
                  style={{ backgroundColor: accent }}
                >
                  <span>{starting ? 'Building Grid...' : 'Start Marquee Event'}</span>
                  <span className="material-symbols-outlined text-[18px]" aria-hidden="true">
                    arrow_forward
                  </span>
                </button>
              </div>
            </section>

            {/* Authentic Weekend Schedule & Historical Weather */}
            <section className="bg-surface-container border border-outline-variant rounded overflow-hidden">
              <div className="px-gutter-xl py-gutter-md bg-surface-container-high border-b border-outline-variant flex items-center justify-between">
                <h3 className="font-headline text-headline-md uppercase text-on-surface m-0">
                  Authentic Weekend Format &amp; {selectedYear} Weather
                </h3>
              </div>
              <ul className="divide-y divide-outline-variant m-0 p-0 list-none">
                {(preview?.schedule_preview || []).map((s) => (
                  <li key={s.key} className="px-gutter-xl py-gutter-sm flex items-center justify-between gap-gutter-md flex-wrap">
                    <div className="flex items-center gap-gutter-sm">
                      <span className="px-2 py-0.5 rounded-xs bg-surface border border-outline-variant font-mono text-[10px] uppercase text-on-surface-muted tabular-nums">
                        {s.date}
                      </span>
                      <div>
                        <div className="text-body-md font-semibold text-on-surface">{s.label}</div>
                        <div className="font-mono text-[11px] text-on-surface-muted">
                          {s.tod}
                          {s.length_min ? ` · ${s.length_min} min` : ''}
                        </div>
                      </div>
                    </div>
                    <span className="font-mono text-mono-sm text-on-surface-variant">
                      {s.weather_summary || 'Historical Weather'}
                    </span>
                  </li>
                ))}
              </ul>
            </section>
          </div>

          {/* Right 5 Cols: Manufacturer-Accurate Entry List Preview */}
          <div className="xl:col-span-5">
            <section className="bg-surface-container border border-outline-variant rounded overflow-hidden">
              <div className="px-gutter-xl py-gutter-md bg-surface-container-high border-b border-outline-variant flex items-center justify-between gap-2">
                <h3 className="font-headline text-headline-md uppercase text-on-surface m-0">
                  {selectedYear} Entry List Preview
                </h3>
                <span className="font-mono text-[11px] text-on-surface-muted">
                  {preview?.grid_total || 0} Cars
                </span>
              </div>
              <ul className="divide-y divide-outline-variant m-0 p-0 list-none max-h-[520px] overflow-y-auto telemetry-scroll">
                {(preview?.grid_preview || []).map((d, idx) => (
                  <li key={idx} className="px-gutter-xl py-2 flex items-center justify-between gap-gutter-sm">
                    <div className="flex items-center gap-2.5 min-w-0">
                      <span className="font-mono text-mono-sm font-bold text-on-surface-muted w-8 shrink-0 tabular-nums">
                        #{d.car_number}
                      </span>
                      <div className="min-w-0">
                        <div className="text-body-sm font-semibold text-on-surface truncate">
                          {d.driver_name}
                        </div>
                        <div className="font-mono text-[10px] text-on-surface-muted truncate">
                          {d.car_name}
                        </div>
                      </div>
                    </div>
                    <span className="px-1.5 py-0.5 rounded-xs bg-surface border border-outline-variant font-mono text-[10px] uppercase text-on-surface-variant shrink-0">
                      {d.class_label}
                    </span>
                  </li>
                ))}
              </ul>
            </section>
          </div>
        </div>
      </section>
    )
  }

  // --- MARQUEE EVENTS GALLERY VIEW ---
  return (
    <section className="flex flex-col gap-gutter-lg">
      <header className="bg-surface-container border border-outline-variant rounded p-gutter-xl flex flex-col md:flex-row md:items-center justify-between gap-gutter-md">
        <div>
          <div className="font-mono text-[10px] uppercase tracking-wider text-primary font-bold">
            Standalone Iconic One-Off Races
          </div>
          <h1 className="font-headline text-3xl md:text-4xl uppercase text-on-surface m-0 mt-1 leading-none">
            Marquee Events
          </h1>
          <p className="text-body-md text-on-surface-variant m-0 mt-1.5 max-w-2xl">
            Jump straight into motorsport&apos;s greatest events with era-matched real-world grids, manufacturer-accurate chassis, authentic weekend formats, and real historical weather.
          </p>
        </div>
      </header>

      {error && (
        <div className="p-gutter-md rounded-sm border border-error bg-error-container text-on-error-container text-body-sm">
          {error}
        </div>
      )}

      {/* Active & Completed Standalone Marquee Events (Resume Across Sittings) */}
      {(activeEvents.length > 0 || completedEvents.length > 0) && (
        <section className="bg-surface-container border border-outline-variant rounded p-gutter-xl flex flex-col gap-gutter-md">
          <div className="flex items-center gap-gutter-sm">
            <span className="w-1 h-4 bg-primary rounded-xs" aria-hidden="true" />
            <h2 className="font-headline text-headline-md uppercase text-on-surface m-0">
              Your Marquee Weekends ({activeEvents.length} Active · {completedEvents.length} Completed)
            </h2>
          </div>

          <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-gutter-md">
            {[...activeEvents, ...completedEvents].map((ev) => (
              <div
                key={ev.championship_id}
                onClick={() =>
                  onOpenWeekendDirect && ev.round_id
                    ? onOpenWeekendDirect(ev.championship_id, ev.round_id)
                    : onOpenChampionship && onOpenChampionship(ev.championship_id)
                }
                className="p-gutter-md rounded-sm bg-surface-container-high border border-outline-variant hover:border-primary transition-colors cursor-pointer flex items-center justify-between gap-gutter-md"
                style={{ borderLeft: `4px solid ${ev.accent_hex || '#e8521a'}` }}
              >
                <div className="min-w-0">
                  <div className="flex items-center gap-1.5 mb-0.5">
                    <span
                      className={`px-1.5 py-0.2 rounded-xs font-mono text-[9px] uppercase font-bold border ${
                        ev.status === 'completed'
                          ? 'bg-success-container text-on-success-container border-success'
                          : 'bg-primary/15 text-primary border-primary/40'
                      }`}
                    >
                      {ev.status === 'completed' ? `Finished ${ev.user_position}` : 'In Progress'}
                    </span>
                    <span className="font-mono text-[10px] text-on-surface-muted tabular-nums">
                      {ev.round_date || ev.season_year}
                    </span>
                  </div>
                  <div className="font-headline text-label-lg uppercase text-on-surface truncate">
                    {ev.name}
                  </div>
                  <div className="font-mono text-[11px] text-on-surface-muted truncate">
                    {ev.car_name}
                  </div>
                </div>
                <span className="font-mono text-mono-sm text-primary font-bold shrink-0">
                  {ev.status === 'completed' ? 'Results →' : 'Resume →'}
                </span>
              </div>
            ))}
          </div>
        </section>
      )}

      {/* 7 Iconic Marquee Event Cards */}
      {loading ? (
        <div className="p-gutter-xl text-body-md text-on-surface-variant">Loading Marquee Events...</div>
      ) : (
        <div className="grid grid-cols-1 md:grid-cols-2 xl:grid-cols-3 gap-gutter-lg">
          {catalog.map((ev) => (
            <article
              key={ev.key}
              onClick={() => openEventPage(ev)}
              className="bg-surface-container border border-outline-variant hover:border-primary rounded overflow-hidden cursor-pointer transition-all flex flex-col group"
            >
              <div
                className="p-gutter-lg bg-[#0f141c] text-white flex flex-col gap-gutter-sm border-b border-outline-variant"
                style={{ borderTop: `4px solid ${ev.accent_hex}` }}
              >
                <div className="flex items-center justify-between gap-2">
                  <span
                    className="inline-flex items-center gap-1 px-2 py-0.5 rounded-xs font-mono text-[10px] uppercase font-bold text-white"
                    style={{ backgroundColor: ev.accent_hex }}
                  >
                    <span className="material-symbols-outlined text-[14px]" aria-hidden="true">
                      {ev.icon}
                    </span>
                    {ev.short_name}
                  </span>
                  <span className="font-mono text-[11px] text-slate-300">
                    {ev.location}
                  </span>
                </div>
                <h2 className="font-headline text-2xl uppercase text-white m-0 leading-tight group-hover:text-primary transition-colors">
                  {ev.name}
                </h2>
                <p className="text-body-sm text-slate-300 m-0 line-clamp-2">
                  {ev.tagline}
                </p>
              </div>

              <div className="p-gutter-lg flex flex-col gap-gutter-md flex-1">
                <div className="flex items-center gap-1.5 flex-wrap">
                  {(ev.classes || []).map((cls) => (
                    <span
                      key={cls.key}
                      className="px-2 py-0.5 rounded-xs bg-surface border border-outline-variant font-mono text-[10px] uppercase text-on-surface-variant"
                    >
                      {cls.label}
                    </span>
                  ))}
                </div>

                <div className="mt-auto pt-gutter-sm border-t border-outline-variant flex items-center justify-between font-mono text-mono-sm">
                  <span className="text-on-surface-muted">
                    {ev.years[0]}–{ev.years[ev.years.length - 1]} · {ev.weekend_schedule?.length || 4} Sessions
                  </span>
                  <span className="text-primary font-bold uppercase">Configure →</span>
                </div>
              </div>
            </article>
          ))}
        </div>
      )}
    </section>
  )
}
