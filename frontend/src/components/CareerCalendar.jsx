import React, { useEffect, useMemo, useState } from 'react'
import { api } from '../api.js'

const MONTH_NAMES = [
  'January',
  'February',
  'March',
  'April',
  'May',
  'June',
  'July',
  'August',
  'September',
  'October',
  'November',
  'December',
]

const WEEKDAYS = ['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun']

const TRACK_DAY_CLUB_IDS = new Set([217, 218, 67, 160, 162, 195, 216, 27, 44, 30])

function isClubTrackDayCar(c) {
  if (!c) return false
  if (typeof c.is_track_day_car === 'boolean') return c.is_track_day_car
  return TRACK_DAY_CLUB_IDS.has(Number(c.car_id))
}

function fmtMoney(val) {
  const n = Number(val || 0)
  return `$${Math.round(n).toLocaleString()}`
}

function parseIso(str) {
  if (!str) return null
  const [y, m, d] = str.slice(0, 10).split('-').map(Number)
  if (!y || !m || !d) return null
  return { y, m, d }
}

function buildMonthGrid(year, month) {
  // Returns array of { dateStr, dayNum, inMonth } aligned Monday..Sunday (35 or 42 cells)
  const firstDow = new Date(Date.UTC(year, month - 1, 1)).getUTCDay() // 0=Sun..6=Sat
  const leadDays = (firstDow + 6) % 7 // Mon=0..Sun=6
  const daysInMonth = new Date(Date.UTC(year, month, 0)).getUTCDate()
  const totalCells = leadDays + daysInMonth > 35 ? 42 : 35
  const cells = []
  for (let i = 0; i < totalCells; i++) {
    const dt = new Date(Date.UTC(year, month - 1, 1 - leadDays + i))
    const y = dt.getUTCFullYear()
    const m = dt.getUTCMonth() + 1
    const d = dt.getUTCDate()
    const dateStr = `${y}-${String(m).padStart(2, '0')}-${String(d).padStart(2, '0')}`
    cells.push({
      dateStr,
      dayNum: d,
      inMonth: m === month && y === year,
    })
  }
  return cells
}

export default function CareerCalendar({
  careerId,
  currentDate,
  refreshToken = 0,
  onOpenWeekendDirect,
  onOpenChampionship,
  onOpenTestEvent,
  onOpenInbox,
  onOpenShowroomCar,
  onCalendarMutated,
}) {
  const initParsed = parseIso(currentDate) || { y: new Date().getFullYear(), m: 3, d: 1 }
  const [viewYear, setViewYear] = useState(initParsed.y)
  const [viewMonth, setViewMonth] = useState(initParsed.m)
  const [availability, setAvailability] = useState('my_schedule') // my_schedule | owned | affordable | all
  const [licenseClass, setLicenseClass] = useState('ALL') // ALL | R | D | C | B | A | S
  const [region, setRegion] = useState('ALL') // ALL | uk_europe | north_america | asia_pacific | global
  const [showTrackDays, setShowTrackDays] = useState(false)
  const [calData, setCalData] = useState(null)
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState('')
  const [selectedGhost, setSelectedGhost] = useState(null)
  const [selectedTrackDay, setSelectedTrackDay] = useState(null)
  const [tdCarMode, setTdCarMode] = useState('garage') // garage | rental
  const [tdCarId, setTdCarId] = useState('')
  const [tdTod, setTdTod] = useState('Afternoon — 14:00')
  const [actionBusy, setActionBusy] = useState(false)
  const [actionMsg, setActionMsg] = useState('')

  // Sync month/year when currentDate changes (e.g. after Advance to Next Event or switching career profile)
  useEffect(() => {
    const p = parseIso(currentDate)
    if (p) {
      setViewYear(p.y)
      setViewMonth(p.m)
    }
  }, [currentDate, careerId])

  const loadCalendar = async () => {
    if (!careerId) return
    setLoading(true)
    setError('')
    try {
      const res = await api.getCareerCalendar(careerId, {
        year: viewYear,
        month: viewMonth,
        availability,
        license_class: licenseClass,
        region,
        show_track_days: showTrackDays ? 'true' : 'false',
      })
      setCalData(res)
    } catch (err) {
      setError(err.message)
    } finally {
      setLoading(false)
    }
  }

  useEffect(() => {
    loadCalendar()
  }, [careerId, viewYear, viewMonth, availability, licenseClass, region, showTrackDays, refreshToken])

  const cells = useMemo(() => buildMonthGrid(viewYear, viewMonth), [viewYear, viewMonth])

  const eventsByDate = useMemo(() => {
    const map = {}
    for (const ev of calData?.events || []) {
      if (!map[ev.date]) map[ev.date] = []
      map[ev.date].push(ev)
    }
    return map
  }, [calData])

  const shiftMonth = (delta) => {
    let m = viewMonth + delta
    let y = viewYear
    if (m < 1) {
      m = 12
      y -= 1
    } else if (m > 12) {
      m = 1
      y += 1
    }
    setViewYear(y)
    setViewMonth(m)
  }

  const jumpToCurrentDate = () => {
    const p = parseIso(calData?.current_date || currentDate)
    if (p) {
      setViewYear(p.y)
      setViewMonth(p.m)
    }
  }

  const handleScheduleEval = async (ev) => {
    if (!ev?.required_car) return
    setActionBusy(true)
    setActionMsg('')
    setError('')
    try {
      const res = await api.scheduleEvalTest(careerId, {
        car_id: ev.required_car.car_id,
        track_id: ev.track_id,
        before_date: ev.date,
      })
      setSelectedGhost(null)
      setActionMsg(
        `Scheduled mid-week Eval Test for ${ev.required_car.car_name} on ${res.scheduled_date}.`
      )
      await loadCalendar()
      if (onCalendarMutated) onCalendarMutated()
    } catch (err) {
      setError(err.message)
    } finally {
      setActionBusy(false)
    }
  }

  const handleEnterWildcard = async (ev) => {
    setActionBusy(true)
    setActionMsg('')
    setError('')
    try {
      const res = await api.enterWildcardRace(careerId, {
        series_id: ev.series_id,
        round_number: ev.round_number,
        car_id: ev.required_car?.car_id,
      })
      setSelectedGhost(null)
      const evDate = (res.round_date || ev.date || '').slice(0, 10)
      const isFuture = Boolean(evDate && activeDateStr && evDate > activeDateStr)
      const msg = isFuture
        ? `Entered ${res.series_name} @ ${res.track_name} (${evDate}) — added to your schedule (${fmtMoney(res.entry_fee)} fee).`
        : `Entered Wildcard: ${res.series_name} @ ${res.track_name} (${fmtMoney(res.entry_fee)} fee).`
      setActionMsg(msg)
      await loadCalendar()
      if (onCalendarMutated) onCalendarMutated(msg)
      if (!isFuture && res.round_id && onOpenWeekendDirect) {
        onOpenWeekendDirect(res.championship_id, res.round_id)
      }
    } catch (err) {
      setError(err.message)
    } finally {
      setActionBusy(false)
    }
  }

  const handleJoinMidseason = async (ev) => {
    setActionBusy(true)
    setActionMsg('')
    setError('')
    try {
      const res = await api.joinSeriesMidseason(careerId, {
        series_id: ev.series_id,
        car_id: ev.required_car?.car_id,
      })
      setSelectedGhost(null)
      const msg = `Joined ${res.series_name} from Round ${res.joined_midseason_round} (${res.rounds_remaining} rounds remaining · ${fmtMoney(res.entry_fee)} fee) — added to your schedule.`
      setActionMsg(msg)
      await loadCalendar()
      if (onCalendarMutated) onCalendarMutated(msg)
    } catch (err) {
      setError(err.message)
    } finally {
      setActionBusy(false)
    }
  }

  const openTrackDayBooking = (slot) => {
    setSelectedTrackDay(slot)
    setTdTod(slot.default_tod || 'Afternoon — 14:00')
    const wantTrackDayCar = slot.slot_kind === 'track_day'
    const garageCars = (calData?.track_day_cars?.garage || []).filter(
      (c) => isClubTrackDayCar(c) === wantTrackDayCar
    )
    const rentalCars = (calData?.track_day_cars?.rentals || []).filter(
      (c) => isClubTrackDayCar(c) === wantTrackDayCar
    )
    if (garageCars.length > 0) {
      setTdCarMode('garage')
      setTdCarId(String(garageCars[0].car_id))
    } else if (rentalCars.length > 0) {
      setTdCarMode('rental')
      setTdCarId(String(rentalCars[0].car_id))
    } else {
      setTdCarMode('garage')
      setTdCarId('')
    }
  }

  const handleBookTrackDay = async () => {
    if (!selectedTrackDay || !tdCarId) return
    setActionBusy(true)
    setActionMsg('')
    setError('')
    try {
      const res = await api.bookTrackDay(careerId, {
        track_id: selectedTrackDay.track_id,
        scheduled_date: selectedTrackDay.date,
        car_id: Number(tdCarId),
        session_tod: tdTod,
        slot_kind: selectedTrackDay.slot_kind,
      })
      setSelectedTrackDay(null)
      const msg = `Booked ${res.team_name}: ${res.car_name} @ ${res.track_name} (${res.scheduled_date}) — ${fmtMoney(res.total_fee_usd)} deducted, added to your schedule.`
      setActionMsg(msg)
      await loadCalendar()
      if (onCalendarMutated) onCalendarMutated(msg)
    } catch (err) {
      setError(err.message)
    } finally {
      setActionBusy(false)
    }
  }

  const activeDateStr = calData?.current_date || currentDate

  return (
    <div className="flex flex-col gap-gutter-md">
      {/* Calendar Controls Bar */}
      <div className="bg-surface-container border border-outline-variant rounded p-gutter-lg flex flex-col lg:flex-row lg:items-center justify-between gap-gutter-md">
        {/* Month Navigation */}
        <div className="flex items-center gap-gutter-sm flex-wrap">
          <div className="inline-flex items-center rounded-sm border border-outline-variant bg-surface overflow-hidden">
            <button
              type="button"
              onClick={() => shiftMonth(-1)}
              aria-label="Previous month"
              className="px-2.5 py-1.5 text-on-surface-variant hover:text-on-surface hover:bg-surface-container-high cursor-pointer border-0 bg-transparent"
            >
              <span className="material-symbols-outlined text-[18px]">chevron_left</span>
            </button>
            <span className="px-gutter-lg py-1.5 font-headline text-headline-md uppercase text-on-surface min-w-[168px] text-center">
              {MONTH_NAMES[viewMonth - 1]} {viewYear}
            </span>
            <button
              type="button"
              onClick={() => shiftMonth(1)}
              aria-label="Next month"
              className="px-2.5 py-1.5 text-on-surface-variant hover:text-on-surface hover:bg-surface-container-high cursor-pointer border-0 bg-transparent"
            >
              <span className="material-symbols-outlined text-[18px]">chevron_right</span>
            </button>
          </div>

          <button
            type="button"
            onClick={jumpToCurrentDate}
            className="px-gutter-md py-1.5 rounded-sm bg-surface-container-high text-on-surface-variant border border-outline-variant hover:text-on-surface hover:bg-surface-hover cursor-pointer font-mono text-mono-sm uppercase"
          >
            Today ({activeDateStr})
          </button>
        </div>

        {/* Overlay & License Class Filters */}
        <div className="flex items-center gap-gutter-sm flex-wrap">
          <div className="flex items-center gap-1.5">
            <span className="font-mono text-mono-sm uppercase text-on-surface-muted">Overlay:</span>
            <select
              value={availability}
              onChange={(e) => setAvailability(e.target.value)}
              className="px-gutter-md py-1.5 rounded-sm border border-outline bg-surface text-on-surface font-body text-body-sm cursor-pointer"
            >
              <option value="my_schedule">My Schedule Only</option>
              <option value="owned">Cars I Own</option>
              <option value="affordable">Cars I Can Afford</option>
              <option value="all">All Series</option>
            </select>
          </div>

          <div className="flex items-center gap-1.5">
            <span className="font-mono text-mono-sm uppercase text-on-surface-muted">Class:</span>
            <select
              value={licenseClass}
              onChange={(e) => setLicenseClass(e.target.value)}
              disabled={availability === 'my_schedule'}
              className="px-gutter-md py-1.5 rounded-sm border border-outline bg-surface text-on-surface font-body text-body-sm cursor-pointer disabled:opacity-45"
            >
              <option value="ALL">All Classes</option>
              <option value="R">Class R</option>
              <option value="D">Class D</option>
              <option value="C">Class C</option>
              <option value="B">Class B</option>
              <option value="A">Class A</option>
              <option value="S">Class S</option>
            </select>
          </div>

          <div className="flex items-center gap-1.5">
            <span className="font-mono text-mono-sm uppercase text-on-surface-muted">Region:</span>
            <select
              value={region}
              onChange={(e) => setRegion(e.target.value)}
              disabled={availability === 'my_schedule' && !showTrackDays}
              className="px-gutter-md py-1.5 rounded-sm border border-outline bg-surface text-on-surface font-body text-body-sm cursor-pointer disabled:opacity-45"
            >
              <option value="ALL">All Regions</option>
              <option value="uk_europe">UK &amp; Europe</option>
              <option value="north_america">North America</option>
              <option value="asia_pacific">Asia-Pacific</option>
              <option value="global">Global</option>
            </select>
          </div>

          <label className="inline-flex items-center gap-2 px-gutter-md py-1.5 rounded-sm border border-outline bg-surface text-on-surface font-body text-body-sm cursor-pointer select-none">
            <input
              type="checkbox"
              checked={showTrackDays}
              onChange={(e) => setShowTrackDays(e.target.checked)}
              className="accent-emerald-500 cursor-pointer"
            />
            <span>Show Track / Test Days</span>
          </label>
        </div>
      </div>

      {/* Legend Strip */}
      <div className="flex items-center justify-between gap-gutter-md flex-wrap px-1">
        <div className="flex items-center gap-gutter-lg flex-wrap font-mono text-[11px] text-on-surface-variant">
          <span className="inline-flex items-center gap-1.5">
            <span className="w-2.5 h-2.5 rounded-xs bg-primary inline-block" /> Enrolled Race
          </span>
          <span className="inline-flex items-center gap-1.5">
            <span className="w-2.5 h-2.5 rounded-xs bg-amber-400 inline-block" /> Crown Jewel
          </span>
          <span className="inline-flex items-center gap-1.5">
            <span className="w-2.5 h-2.5 rounded-xs bg-violet-600 inline-block" /> Wildcard
          </span>
          <span className="inline-flex items-center gap-1.5">
            <span className="w-2.5 h-2.5 rounded-xs bg-emerald-500 inline-block" /> Track Day
          </span>
          <span className="inline-flex items-center gap-1.5">
            <span className="w-2.5 h-2.5 rounded-xs bg-indigo-500 inline-block" /> Private Test
          </span>
          <span className="inline-flex items-center gap-1.5">
            <span className="w-2.5 h-2.5 rounded-xs bg-sky-500 inline-block" /> Team / Eval Test
          </span>
          <span className="inline-flex items-center gap-1.5">
            <span className="w-2.5 h-2.5 rounded-xs bg-warning inline-block" /> Offer Deadline
          </span>
          <span className="inline-flex items-center gap-1.5">
            <span className="w-2.5 h-2.5 rounded-xs border border-dashed border-outline inline-block" /> Ghost Series (Click to Enter)
          </span>
        </div>
        {loading && (
          <span className="font-mono text-mono-sm text-on-surface-muted">Loading calendar...</span>
        )}
      </div>

      {error && (
        <div className="p-gutter-md rounded-sm border border-error bg-error-container text-on-error-container text-body-sm">
          {error}
        </div>
      )}
      {actionMsg && (
        <div className="p-gutter-md rounded-sm border border-success bg-success-container text-on-success-container text-body-sm">
          {actionMsg}
        </div>
      )}

      {/* Google Calendar-Style 7-Column Monthly Grid */}
      <div className="bg-surface-container border border-outline-variant rounded overflow-hidden">
        {/* Weekday Headers */}
        <div className="grid grid-cols-7 bg-surface-container-high border-b border-outline-variant">
          {WEEKDAYS.map((wd, idx) => (
            <div
              key={wd}
              className={`py-gutter-sm px-gutter-md font-mono text-mono-sm uppercase tracking-wider border-r last:border-r-0 border-outline-variant ${
                idx >= 5 ? 'text-on-surface font-semibold' : 'text-on-surface-variant'
              }`}
            >
              {wd}
            </div>
          ))}
        </div>

        {/* Day Cells */}
        <div className="grid grid-cols-7">
          {cells.map((cell) => {
            const dayEvents = eventsByDate[cell.dateStr] || []
            const isToday = cell.dateStr === activeDateStr
            const isPast = activeDateStr && cell.dateStr < activeDateStr

            return (
              <div
                key={cell.dateStr}
                className={`min-h-[118px] p-1.5 border-r border-b border-outline-variant flex flex-col gap-1 transition-colors ${
                  !cell.inMonth
                    ? 'bg-surface/40 opacity-50'
                    : isToday
                      ? 'bg-primary/10 ring-2 ring-inset ring-primary shadow-inner'
                      : 'bg-surface-container'
                }`}
              >
                <div className="flex items-center justify-between px-1">
                  <span
                    className={`font-mono text-[11px] tabular-nums ${
                      isToday
                        ? 'px-1.5 py-0.5 rounded-xs bg-primary text-on-primary font-bold'
                        : isPast
                          ? 'text-on-surface-muted'
                          : 'text-on-surface-variant'
                    }`}
                  >
                    {cell.dayNum}
                  </span>
                  {isToday && (
                    <span className="px-1.5 py-0.5 rounded-xs bg-primary text-on-primary font-mono text-[9px] uppercase tracking-wider font-bold">
                      TODAY
                    </span>
                  )}
                </div>

                <div className="flex flex-col gap-1 overflow-y-auto max-h-[92px] telemetry-scroll">
                  {dayEvents.map((ev) => {
                    if (ev.kind === 'enrolled_race') {
                      return (
                        <button
                          key={ev.id}
                          type="button"
                          onClick={() =>
                            onOpenWeekendDirect
                              ? onOpenWeekendDirect(ev.championship_id, ev.round_id)
                              : onOpenChampionship(ev.championship_id)
                          }
                          title={`${ev.subtitle} — ${ev.track_name}`}
                          className={`w-full text-left px-1.5 py-1 rounded-xs border text-[11px] leading-tight cursor-pointer transition-opacity hover:opacity-90 ${
                            ev.is_completed
                              ? 'bg-success-container text-on-success-container border-success'
                              : 'bg-primary text-on-primary border-primary font-semibold'
                          }`}
                        >
                          <div className="truncate">{ev.title}</div>
                          <div className="font-mono text-[9px] opacity-85 truncate">
                            {ev.subtitle}
                          </div>
                        </button>
                      )
                    }

                    if (ev.kind === 'crown_jewel_race') {
                      return (
                        <button
                          key={ev.id}
                          type="button"
                          onClick={() =>
                            onOpenWeekendDirect
                              ? onOpenWeekendDirect(ev.championship_id, ev.round_id)
                              : onOpenChampionship(ev.championship_id)
                          }
                          title={`Crown Jewel: ${ev.title} — ${ev.subtitle}`}
                          className={`w-full text-left px-1.5 py-1 rounded-xs border text-[11px] leading-tight cursor-pointer transition-opacity hover:opacity-90 ${
                            ev.is_completed
                              ? 'bg-success-container text-on-success-container border-success'
                              : 'bg-amber-500/20 text-amber-300 border-amber-400 font-semibold'
                          }`}
                        >
                          <div className="truncate">👑 {ev.title}</div>
                          <div className="font-mono text-[9px] opacity-85 truncate">
                            Crown Jewel
                          </div>
                        </button>
                      )
                    }

                    if (ev.kind === 'wildcard_race') {
                      return (
                        <button
                          key={ev.id}
                          type="button"
                          onClick={() =>
                            onOpenWeekendDirect
                              ? onOpenWeekendDirect(ev.championship_id, ev.round_id)
                              : onOpenChampionship(ev.championship_id)
                          }
                          title={`Wildcard: ${ev.subtitle} — ${ev.track_name}`}
                          className={`w-full text-left px-1.5 py-1 rounded-xs border text-[11px] leading-tight cursor-pointer transition-opacity hover:opacity-90 ${
                            ev.is_completed
                              ? 'bg-success-container text-on-success-container border-success'
                              : 'bg-violet-600 text-white border-violet-500 font-semibold'
                          }`}
                        >
                          <div className="truncate">★ {ev.title}</div>
                          <div className="font-mono text-[9px] opacity-85 truncate">
                            Wildcard
                          </div>
                        </button>
                      )
                    }

                    if (ev.kind === 'track_day' || ev.kind === 'private_test') {
                      const isPrivate = ev.kind === 'private_test'
                      return (
                        <button
                          key={ev.id}
                          type="button"
                          onClick={() => onOpenTestEvent && onOpenTestEvent(ev)}
                          title={`${ev.title} — ${ev.subtitle}`}
                          className={`w-full text-left px-1.5 py-1 rounded-xs border text-[11px] leading-tight cursor-pointer transition-colors ${
                            ev.is_completed
                              ? 'bg-success-container text-on-success-container border-success'
                              : isPrivate
                                ? 'bg-indigo-500/20 text-indigo-300 border-indigo-400/70 hover:bg-indigo-500/30'
                                : 'bg-emerald-500/20 text-emerald-300 border-emerald-400/70 hover:bg-emerald-500/30'
                          }`}
                        >
                          <div className="truncate font-semibold">{ev.title}</div>
                          <div className="font-mono text-[9px] opacity-85 truncate">
                            {ev.is_rental ? 'Arrive & Drive · ' : ''}
                            {ev.car_name}
                          </div>
                        </button>
                      )
                    }

                    if (ev.kind === 'track_day_slot') {
                      const isPrivate = ev.slot_kind === 'private_test'
                      return (
                        <button
                          key={ev.id}
                          type="button"
                          onClick={() => openTrackDayBooking(ev)}
                          title={`${ev.slot_label} at ${ev.track_name} (${fmtMoney(ev.track_fee_usd)} track fee)`}
                          className={`w-full text-left px-1.5 py-1 rounded-xs border border-dashed text-[11px] leading-tight cursor-pointer transition-colors ${
                            ev.is_past_date
                              ? 'opacity-45 border-outline-variant text-on-surface-muted bg-surface'
                              : isPrivate
                                ? 'border-indigo-400/60 text-indigo-300 bg-indigo-500/5 hover:bg-indigo-500/15'
                                : 'border-emerald-400/60 text-emerald-300 bg-emerald-500/5 hover:bg-emerald-500/15'
                          }`}
                        >
                          <div className="truncate font-semibold">
                            {isPrivate ? 'Private Test' : 'Track Day'} · {ev.track_name.split('—')[0].trim()}
                          </div>
                          <div className="font-mono text-[9px] opacity-80 truncate">
                            {fmtMoney(ev.track_fee_usd)} · {isPrivate ? 'Race Cars' : 'Club Cars'}
                          </div>
                        </button>
                      )
                    }

                    if (ev.kind === 'eval_test' || ev.kind === 'test_invite') {
                      return (
                        <button
                          key={ev.id}
                          type="button"
                          onClick={() => onOpenTestEvent && onOpenTestEvent(ev)}
                          title={`${ev.title} — ${ev.subtitle}`}
                          className={`w-full text-left px-1.5 py-1 rounded-xs border text-[11px] leading-tight cursor-pointer transition-colors ${
                            ev.is_completed
                              ? 'bg-success-container text-on-success-container border-success'
                              : 'bg-sky-500/15 text-sky-400 border-sky-500/50 hover:bg-sky-500/25'
                          }`}
                        >
                          <div className="truncate font-semibold">{ev.title}</div>
                          <div className="font-mono text-[9px] opacity-80 truncate">
                            {ev.track_name?.split('—')[0]?.trim()}
                          </div>
                        </button>
                      )
                    }

                    if (ev.kind === 'offer_deadline') {
                      return (
                        <button
                          key={ev.id}
                          type="button"
                          onClick={() => onOpenInbox && onOpenInbox()}
                          title={`${ev.title} — ${ev.subtitle}`}
                          className="w-full text-left px-1.5 py-1 rounded-xs border bg-warning-container text-on-warning-container border-warning text-[11px] leading-tight cursor-pointer hover:opacity-90"
                        >
                          <div className="truncate font-semibold">{ev.title}</div>
                          <div className="font-mono text-[9px] opacity-80 truncate">
                            Offer Deadline
                          </div>
                        </button>
                      )
                    }

                    // Ghost series pill
                    return (
                      <button
                        key={ev.id}
                        type="button"
                        onClick={() => {
                          setError('')
                          setSelectedGhost(ev)
                        }}
                        title={`${ev.series_name} (${ev.subtitle})${ev.has_clash ? ` · ${ev.clash_reason}` : ''}`}
                        className={`w-full text-left px-1.5 py-1 rounded-xs border border-dashed text-[11px] leading-tight cursor-pointer transition-colors ${
                          ev.has_clash
                            ? 'bg-surface/60 border-warning/60 text-on-surface-muted hover:border-warning'
                            : 'bg-surface border-outline text-on-surface-variant hover:border-primary hover:text-on-surface'
                        }`}
                      >
                        <div className="flex items-center justify-between gap-1">
                          <span className="truncate">{ev.series_name}</span>
                          <span className="font-mono text-[9px] shrink-0 opacity-80">
                            {ev.has_clash ? '!' : ev.license_tier}
                          </span>
                        </div>
                        <div className="font-mono text-[9px] opacity-75 truncate">
                          R{ev.round_number} · {ev.track_name?.split('—')[0]?.trim()}
                        </div>
                      </button>
                    )
                  })}
                </div>
              </div>
            )
          })}
        </div>
      </div>

      {/* Click-to-Enter Popover Modal for Ghost Series Pills */}
      {selectedGhost && (
        <div
          className="fixed inset-0 z-50 bg-black/70 flex items-center justify-center p-4"
          onClick={(e) => {
            if (e.target === e.currentTarget && !actionBusy) setSelectedGhost(null)
          }}
        >
          <div className="bg-surface-container border border-outline rounded max-w-lg w-full overflow-hidden flex flex-col">
            <div className="px-gutter-xl py-gutter-md bg-surface-container-high border-b border-outline-variant flex items-start justify-between gap-gutter-md">
              <div>
                <div className="flex items-center gap-gutter-sm mb-1">
                  <span className="px-gutter-xs py-0.5 rounded-xs bg-surface border border-outline font-mono text-mono-sm uppercase text-on-surface">
                    CLASS {selectedGhost.license_tier}
                  </span>
                  <span className="font-mono text-mono-sm text-on-surface-variant tabular-nums">
                    ROUND {selectedGhost.round_number} OF {selectedGhost.total_rounds} · {selectedGhost.date}
                  </span>
                </div>
                <h3 className="font-headline text-headline-lg uppercase text-on-surface m-0">
                  {selectedGhost.series_name}
                </h3>
                <p className="text-body-sm text-on-surface-variant m-0 mt-0.5">
                  {selectedGhost.track_name}
                </p>
              </div>
              <button
                type="button"
                disabled={actionBusy}
                onClick={() => setSelectedGhost(null)}
                className="px-gutter-sm py-gutter-xs rounded-xs bg-surface text-on-surface-variant border border-outline-variant hover:text-on-surface cursor-pointer font-body text-body-sm"
              >
                Close
              </button>
            </div>

            <div className="p-gutter-xl flex flex-col gap-gutter-md">
              {/* Required Car Status */}
              {selectedGhost.required_car && (
                <div className="p-gutter-md rounded-sm bg-surface-container-high border border-outline-variant flex items-center justify-between gap-gutter-md">
                  <div className="min-w-0">
                    <div className="font-mono text-[10px] uppercase text-on-surface-muted">
                      Required Car
                    </div>
                    <div className="font-body text-body-md text-on-surface font-semibold truncate">
                      {selectedGhost.required_car.car_name}
                    </div>
                  </div>
                  <span
                    className={`px-gutter-sm py-0.5 rounded-xs font-mono text-mono-sm uppercase border shrink-0 ${
                      selectedGhost.required_car.ownership_status === 'owned' &&
                      selectedGhost.required_car.is_evaluated
                        ? 'bg-success-container text-on-success-container border-success'
                        : selectedGhost.required_car.ownership_status === 'owned'
                          ? 'bg-warning-container text-on-warning-container border-warning'
                          : selectedGhost.required_car.ownership_status === 'affordable'
                            ? 'bg-sky-500/15 text-sky-400 border-sky-500/50'
                            : 'bg-surface text-on-surface-muted border-outline-variant'
                    }`}
                  >
                    {selectedGhost.required_car.ownership_status === 'owned' &&
                    selectedGhost.required_car.is_evaluated
                      ? 'Owned · Evaluated'
                      : selectedGhost.required_car.ownership_status === 'owned'
                        ? 'Owned · Needs Eval'
                        : selectedGhost.required_car.ownership_status === 'affordable'
                          ? `Can Afford (${fmtMoney(selectedGhost.required_car.buy_price)})`
                          : selectedGhost.required_car.ownership_status === 'contract_only'
                            ? 'Contract Only'
                            : `Locked (${fmtMoney(selectedGhost.required_car.buy_price)})`}
                  </span>
                </div>
              )}

              {/* Clash Warning */}
              {selectedGhost.has_clash && (
                <div className="p-gutter-md rounded-sm bg-warning-container/40 border border-warning text-on-warning-container text-body-sm">
                  <b>Schedule Clash:</b> {selectedGhost.clash_reason}. You cannot enter a Wildcard on a weekend you are already booked.
                </div>
              )}

              {/* Entry Fees Summary */}
              <div className="grid grid-cols-2 gap-gutter-sm">
                <div className="p-gutter-md rounded-sm bg-surface border border-outline-variant">
                  <div className="font-mono text-[10px] uppercase text-on-surface-muted">
                    One-Off Wildcard Fee
                  </div>
                  <div className="font-headline text-headline-md text-on-surface tabular-nums mt-0.5">
                    {fmtMoney(selectedGhost.wildcard_entry_fee)}
                  </div>
                  <div className="text-[11px] text-on-surface-variant">
                    Single round · Live era grid
                  </div>
                </div>
                <div className="p-gutter-md rounded-sm bg-surface border border-outline-variant">
                  <div className="font-mono text-[10px] uppercase text-on-surface-muted">
                    Mid-Season Entry Fee
                  </div>
                  <div className="font-headline text-headline-md text-on-surface tabular-nums mt-0.5">
                    {fmtMoney(selectedGhost.midseason_entry_fee)}
                  </div>
                  <div className="text-[11px] text-on-surface-variant">
                    {selectedGhost.remaining_rounds_from_date} round
                    {selectedGhost.remaining_rounds_from_date === 1 ? '' : 's'} remaining
                  </div>
                </div>
              </div>

              {/* Action Buttons */}
              <div className="flex flex-col gap-gutter-sm pt-gutter-xs">
                {selectedGhost.required_car?.ownership_status === 'owned' &&
                selectedGhost.required_car?.is_evaluated ? (
                  <>
                    <button
                      type="button"
                      disabled={actionBusy || selectedGhost.has_clash || selectedGhost.is_past_date}
                      onClick={() => handleEnterWildcard(selectedGhost)}
                      className="w-full py-gutter-md px-gutter-lg rounded-sm bg-primary text-on-primary hover:bg-primary-hover font-headline text-label-lg uppercase cursor-pointer disabled:opacity-40"
                    >
                      {selectedGhost.is_past_date
                        ? 'Round Date Has Passed'
                        : selectedGhost.has_clash
                          ? 'Weekend Clash — Cannot Enter Wildcard'
                          : `Enter as One-Off Wildcard (${fmtMoney(selectedGhost.wildcard_entry_fee)})`}
                    </button>
                    <button
                      type="button"
                      disabled={actionBusy || selectedGhost.remaining_rounds_from_date <= 0}
                      onClick={() => handleJoinMidseason(selectedGhost)}
                      className="w-full py-gutter-sm px-gutter-lg rounded-sm bg-surface-container-high text-on-surface border border-outline hover:bg-surface-hover font-headline text-label-lg uppercase cursor-pointer disabled:opacity-40"
                    >
                      Join Series Mid-Season ({selectedGhost.remaining_rounds_from_date} Rounds ·{' '}
                      {fmtMoney(selectedGhost.midseason_entry_fee)})
                    </button>
                  </>
                ) : selectedGhost.required_car?.ownership_status === 'owned' ? (
                  <>
                    <div className="p-gutter-sm rounded-sm bg-surface-container-high border border-outline-variant text-body-sm text-on-surface-variant">
                      Both <b>Wildcard</b> and <b>Mid-Season</b> entries require passing your car&apos;s <b>50% Evaluation Test</b> first. Schedule a mid-week test session right onto your calendar:
                    </div>
                    <button
                      type="button"
                      disabled={actionBusy}
                      onClick={() => handleScheduleEval(selectedGhost)}
                      className="w-full py-gutter-md px-gutter-lg rounded-sm bg-primary text-on-primary hover:bg-primary-hover font-headline text-label-lg uppercase cursor-pointer disabled:opacity-40"
                    >
                      Schedule Mid-Week Eval Test
                    </button>
                  </>
                ) : (
                  <>
                    <div className="p-gutter-sm rounded-sm bg-surface-container-high border border-outline-variant text-body-sm text-on-surface-variant">
                      {selectedGhost.required_car?.ownership_status === 'affordable'
                        ? 'You can afford this car! Buy it in the Showroom, pass a scheduled mid-week Eval Test, then enter as a Wildcard or Mid-Season.'
                        : selectedGhost.required_car?.ownership_status === 'contract_only'
                          ? 'This series requires a Factory Works / Contract seat.'
                          : 'You do not own this car yet. Earn prize money or sponsor payouts to buy it in the Showroom.'}
                    </div>
                    {selectedGhost.required_car?.ownership_status === 'affordable' &&
                      onOpenShowroomCar && (
                        <button
                          type="button"
                          onClick={() => {
                            const car = selectedGhost.required_car
                            setSelectedGhost(null)
                            onOpenShowroomCar(car)
                          }}
                          className="w-full py-gutter-md px-gutter-lg rounded-sm bg-primary text-on-primary hover:bg-primary-hover font-headline text-label-lg uppercase cursor-pointer"
                        >
                          Open in Showroom ({fmtMoney(selectedGhost.required_car.buy_price)})
                        </button>
                      )}
                  </>
                )}
              </div>
            </div>
          </div>
        </div>
      )}

      {/* Book Track Day / Private Test Modal */}
      {selectedTrackDay && (() => {
        const wantTrackDayCar = selectedTrackDay.slot_kind === 'track_day'
        const isPrivateSlot = !wantTrackDayCar
        const garageCars = (calData?.track_day_cars?.garage || []).filter(
          (c) => isClubTrackDayCar(c) === wantTrackDayCar
        )
        const rentalCars = (calData?.track_day_cars?.rentals || []).filter(
          (c) => isClubTrackDayCar(c) === wantTrackDayCar
        )
        const activeList = tdCarMode === 'rental' ? rentalCars : garageCars
        const pickedCar = activeList.find((c) => String(c.car_id) === String(tdCarId)) || activeList[0] || null
        const pickedTier = pickedCar?.license_tier || 'R'
        const trackFee = Number(selectedTrackDay.track_fee_usd || 0)
        const rentalFee = tdCarMode === 'rental' && pickedCar ? Number(pickedCar.rental_fee_usd || 0) : 0
        const totalFee = trackFee + rentalFee
        const curBal = Number(calData?.balance ?? 0)
        const canAfford = curBal >= totalFee

        return (
          <div
            className="fixed inset-0 z-50 bg-black/60 flex items-center justify-center p-4"
            onClick={() => setSelectedTrackDay(null)}
          >
            <div
              className="w-full max-w-lg bg-surface-container border border-outline rounded shadow-xl overflow-hidden"
              onClick={(e) => e.stopPropagation()}
            >
              <div className="px-gutter-xl py-gutter-lg bg-surface-container-high border-b border-outline-variant flex items-start justify-between gap-gutter-md">
                <div>
                  <div className="flex items-center gap-gutter-sm mb-1">
                    <span
                      className={`px-1.5 py-0.5 rounded-xs font-mono text-[10px] uppercase font-bold border ${
                        isPrivateSlot
                          ? 'bg-indigo-500/20 text-indigo-300 border-indigo-400/60'
                          : 'bg-emerald-500/20 text-emerald-300 border-emerald-400/60'
                      }`}
                    >
                      {isPrivateSlot ? 'Private Test' : 'Track Day'}
                    </span>
                    <span className="font-mono text-mono-sm text-on-surface-muted">
                      {selectedTrackDay.date} · 120 min · {isPrivateSlot ? 'Private Test' : 'Track Day'}
                    </span>
                  </div>
                  <h3 className="font-headline text-headline-md uppercase text-on-surface m-0">
                    {selectedTrackDay.track_name}
                  </h3>
                  <div className="font-mono text-[11px] text-on-surface-variant mt-0.5">
                    {isPrivateSlot
                      ? 'Purpose-built race cars · Real historical weekday weather'
                      : 'Road-derived club cars · Real historical weekday weather'}
                  </div>
                </div>
                <button
                  type="button"
                  onClick={() => setSelectedTrackDay(null)}
                  className="text-on-surface-muted hover:text-on-surface bg-transparent border-0 cursor-pointer p-1"
                  aria-label="Close"
                >
                  <span className="material-symbols-outlined">close</span>
                </button>
              </div>

              <div className="p-gutter-xl flex flex-col gap-gutter-md">
                {/* Car Mode Switch */}
                <div className="grid grid-cols-2 gap-gutter-sm">
                  <button
                    type="button"
                    onClick={() => {
                      setTdCarMode('garage')
                      setTdCarId(garageCars[0] ? String(garageCars[0].car_id) : '')
                    }}
                    className={`py-2 px-gutter-md rounded-sm border font-headline text-label-sm uppercase cursor-pointer ${
                      tdCarMode === 'garage'
                        ? 'bg-primary text-on-primary border-primary'
                        : 'bg-surface text-on-surface-variant border-outline-variant hover:text-on-surface'
                    }`}
                  >
                    My Career Garage ({garageCars.length})
                  </button>
                  <button
                    type="button"
                    onClick={() => {
                      setTdCarMode('rental')
                      setTdCarId(rentalCars[0] ? String(rentalCars[0].car_id) : '')
                    }}
                    className={`py-2 px-gutter-md rounded-sm border font-headline text-label-sm uppercase cursor-pointer ${
                      tdCarMode === 'rental'
                        ? 'bg-primary text-on-primary border-primary'
                        : 'bg-surface text-on-surface-variant border-outline-variant hover:text-on-surface'
                    }`}
                  >
                    Arrive &amp; Drive Rental ({rentalCars.length})
                  </button>
                </div>

                {/* Car Picker */}
                <div className="flex flex-col gap-1">
                  <label className="font-mono text-[10px] uppercase text-on-surface-muted">
                    {tdCarMode === 'rental'
                      ? isPrivateSlot
                        ? 'Select Eligible Race Car to Rent (Not Added to Garage)'
                        : 'Select Eligible Club Car to Rent (Not Added to Garage)'
                      : isPrivateSlot
                        ? 'Select Eligible Race Car from Your Garage'
                        : 'Select Eligible Club Car from Your Garage'}
                  </label>
                  {activeList.length === 0 ? (
                    <div className="p-gutter-sm rounded-sm border border-dashed border-outline text-body-sm text-on-surface-muted">
                      {tdCarMode === 'rental'
                        ? isPrivateSlot
                          ? 'No additional eligible race cars available for Arrive & Drive rental.'
                          : 'No additional eligible road-derived club cars available for Arrive & Drive rental.'
                        : isPrivateSlot
                          ? 'No purpose-built race cars in your Career Garage yet. Switch to Arrive & Drive Rental to test one.'
                          : 'No road-derived club cars in your Career Garage yet. Switch to Arrive & Drive Rental to test one.'}
                    </div>
                  ) : (
                    <select
                      value={pickedCar ? String(pickedCar.car_id) : ''}
                      onChange={(e) => setTdCarId(e.target.value)}
                      className="px-gutter-md py-2 rounded-sm border border-outline bg-surface text-on-surface font-body text-body-sm cursor-pointer"
                    >
                      {activeList.map((c) => (
                        <option key={c.car_id} value={String(c.car_id)}>
                          [Class {c.license_tier}] {c.car_name}
                          {tdCarMode === 'rental' ? ` (+${fmtMoney(c.rental_fee_usd)} rental)` : ''}
                        </option>
                      ))}
                    </select>
                  )}
                </div>

                {/* Time of Day */}
                <div className="flex items-center justify-between gap-gutter-md">
                  <span className="font-mono text-[10px] uppercase text-on-surface-muted">Session Time of Day</span>
                  <select
                    value={tdTod}
                    onChange={(e) => setTdTod(e.target.value)}
                    className="px-gutter-md py-1.5 rounded-sm border border-outline bg-surface text-on-surface font-body text-body-sm cursor-pointer"
                  >
                    <option value="Morning — 09:00">Morning — 09:00</option>
                    <option value="Afternoon — 14:00">Afternoon — 14:00</option>
                  </select>
                </div>

                {/* Pricing & Format Breakdown */}
                <div className="p-gutter-md rounded-sm bg-surface border border-outline-variant flex flex-col gap-1.5 font-mono text-mono-sm">
                  <div className="flex justify-between">
                    <span className="text-on-surface-muted">Session Type</span>
                    <span className="text-on-surface font-semibold">
                      {isPrivateSlot ? '120 min · Private Test' : '120 min · Track Day'}
                    </span>
                  </div>
                  <div className="flex justify-between">
                    <span className="text-on-surface-muted">
                      Track Fee ({selectedTrackDay.track_tier === 'gp' ? 'GP Circuit' : 'Club Circuit'})
                    </span>
                    <span className="text-on-surface tabular-nums">{fmtMoney(trackFee)}</span>
                  </div>
                  {tdCarMode === 'rental' && (
                    <div className="flex justify-between">
                      <span className="text-on-surface-muted">Arrive &amp; Drive Rental (Class {pickedTier})</span>
                      <span className="text-on-surface tabular-nums">+{fmtMoney(rentalFee)}</span>
                    </div>
                  )}
                  <div className="flex justify-between pt-1.5 border-t border-outline-variant font-bold">
                    <span className="text-on-surface">Total Paid Up Front</span>
                    <span className={canAfford ? 'text-primary tabular-nums' : 'text-error tabular-nums'}>
                      {fmtMoney(totalFee)}
                    </span>
                  </div>
                </div>

                {tdCarMode === 'rental' && (
                  <div className="p-gutter-sm rounded-sm bg-surface-container-high border border-outline-variant text-body-sm text-on-surface-variant">
                    Posting a strong pace rating in an Arrive &amp; Drive test calibrates your Driver Pace and boosts your chance of unlocking a Junior Academy or team contract offer in that car on offer refresh.
                  </div>
                )}

                {selectedTrackDay.is_past_date ? (
                  <div className="p-gutter-sm rounded-sm bg-surface-container-high border border-outline-variant text-body-sm text-on-surface-muted">
                    This date has already passed ({selectedTrackDay.date}).
                  </div>
                ) : (
                  <button
                    type="button"
                    disabled={actionBusy || !pickedCar || !canAfford}
                    onClick={handleBookTrackDay}
                    className="w-full py-gutter-md px-gutter-lg rounded-sm bg-primary text-on-primary hover:bg-primary-hover font-headline text-label-lg uppercase cursor-pointer disabled:opacity-40"
                  >
                    {canAfford
                      ? `Book ${isPrivateSlot ? 'Private Test' : 'Track Day'} (Pay ${fmtMoney(totalFee)})`
                      : `Insufficient Funds (Balance ${fmtMoney(curBal)})`}
                  </button>
                )}
              </div>
            </div>
          </div>
        )
      })()}
    </div>
  )
}
