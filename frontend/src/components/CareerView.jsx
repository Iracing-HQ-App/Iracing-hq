import React, { useEffect, useState } from 'react'
import { api } from '../api.js'
import CarGraphic from './CarGraphic.jsx'
import CareerCalendar from './CareerCalendar.jsx'

const DISCIPLINE_OPTS = [
  { key: 'sports_car', label: 'Sports Car / GT' },
  { key: 'formula', label: 'Formula / Single Seater' },
  { key: 'oval', label: 'Oval' },
  { key: 'dirt_road', label: 'Dirt Road' },
  { key: 'dirt_oval', label: 'Dirt Oval' },
]

const TIER_COLORS = {
  R: 'bg-red-600 text-white',
  D: 'bg-orange-500 text-white',
  C: 'bg-amber-500 text-slate-950',
  B: 'bg-emerald-600 text-white',
  A: 'bg-blue-600 text-white',
}

function fmtMoney(val) {
  const n = Number(val || 0)
  return `$${Math.round(n).toLocaleString()}`
}

function fmtLapMs(ms) {
  if (!ms || ms <= 0) return '—'
  const totalSec = ms / 1000
  const mins = Math.floor(totalSec / 60)
  const secs = (totalSec % 60).toFixed(3).padStart(6, '0')
  return mins > 0 ? `${mins}:${secs}` : `${secs}s`
}

const EVENT_BADGE_STYLES = {
  enrolled_race: { label: 'Championship', cls: 'bg-primary/15 text-primary border-primary/40' },
  wildcard_race: { label: 'Wildcard', cls: 'bg-violet-500/15 text-violet-400 border-violet-500/40' },
  crown_jewel_race: { label: 'Crown Jewel', cls: 'bg-amber-500/15 text-amber-400 border-amber-500/40' },
  track_day: { label: 'Track Day', cls: 'bg-emerald-500/15 text-emerald-400 border-emerald-500/40' },
  private_test: { label: 'Private Test', cls: 'bg-indigo-500/15 text-indigo-400 border-indigo-500/40' },
  test_invite: { label: 'Test Invite', cls: 'bg-sky-500/15 text-sky-400 border-sky-500/40' },
  eval_test: { label: 'Eval Test', cls: 'bg-sky-500/15 text-sky-400 border-sky-500/40' },
}

export default function CareerView({
  activeCareerId,
  onSelectCareerId,
  externalNotice = '',
  onClearExternalNotice,
  onOpenWorldRacing,
  onOpenChampionship,
  onOpenWeekendDirect,
  onOpenDriverStats,
  onStartCareerTesting,
  onStartCareerChampionship,
}) {
  const [profiles, setProfiles] = useState([])
  const [hub, setHub] = useState(null)
  const [tab, setTab] = useState('overview') // overview | calendar | offers | garage | seasons | sponsors | bio
  const [selectedRecordCarId, setSelectedRecordCarId] = useState('')
  const [calendarRefreshToken, setCalendarRefreshToken] = useState(0)
  const [pausedEvent, setPausedEvent] = useState(null)
  const [showCreate, setShowCreate] = useState(false)
  const [showDeleteModal, setShowDeleteModal] = useState(false)
  const [digestModal, setDigestModal] = useState(null)
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')
  const [busy, setBusy] = useState(false)

  // Create Profile form
  const [driverName, setDriverName] = useState('')
  const [startYear, setStartYear] = useState(new Date().getFullYear())
  const [startDiscipline, setStartDiscipline] = useState('sports_car')
  const [driverWorldMode, setDriverWorldMode] = useState('real') // real | fictional
  const [starterOwnership, setStarterOwnership] = useState('owned')
  const [starterCars, setStarterCars] = useState([])
  const [selectedStarterId, setSelectedStarterId] = useState(null)

  // Dealership filters
  const [dealerDisc, setDealerDisc] = useState('all')
  const [dealerTier, setDealerTier] = useState('all')
  const [dealerOwned, setDealerOwned] = useState('owned')
  const [dealerCars, setDealerCars] = useState([])

  // Accept Contract Offer modal (with Trading Paints AI Roster picker)
  const [acceptingOffer, setAcceptingOffer] = useState(null)
  const [offerRosters, setOfferRosters] = useState([])
  const [offerRosterKey, setOfferRosterKey] = useState('')

  const loadProfiles = async (preferId = null) => {
    try {
      const res = await api.listCareerProfiles()
      const list = res.profiles || []
      setProfiles(list)
      const target = preferId || activeCareerId || (list[0] ? list[0].id : null)
      if (target && list.some((p) => p.id === target)) {
        onSelectCareerId(target)
        setShowCreate(false)
      } else if (list.length === 0) {
        onSelectCareerId(null)
        setHub(null)
        setShowCreate(true)
      }
    } catch (err) {
      setError(err.message)
    }
  }

  const loadHub = async (cid) => {
    if (!cid) {
      setHub(null)
      return
    }
    try {
      const data = await api.getCareerHub(cid)
      setHub(data)
    } catch (err) {
      setError(err.message)
    }
  }

  useEffect(() => {
    loadProfiles()
  }, [])

  useEffect(() => {
    if (activeCareerId) {
      loadHub(activeCareerId)
    }
  }, [activeCareerId])

  useEffect(() => {
    if (!showCreate) return
    api
      .getCareerDealership({
        career_discipline: startDiscipline,
        starter_only: 'true',
        ownership: starterOwnership,
      })
      .then((res) => {
        const list = res.cars || []
        setStarterCars(list)
        if (list.length > 0 && !list.some((c) => c.car_id === selectedStarterId)) {
          setSelectedStarterId(list[0].car_id)
        }
      })
      .catch(() => setStarterCars([]))
  }, [showCreate, startDiscipline, starterOwnership])

  useEffect(() => {
    if (tab !== 'garage' || !hub) return
    api
      .getCareerDealership({
        career_discipline: dealerDisc,
        license_tier: dealerTier,
        ownership: dealerOwned,
      })
      .then((res) => setDealerCars(res.cars || []))
      .catch(() => setDealerCars([]))
  }, [tab, hub?.profile?.id, dealerDisc, dealerTier, dealerOwned])

  const handleCreateProfile = async (e) => {
    e.preventDefault()
    if (!selectedStarterId) return
    setBusy(true)
    setError('')
    try {
      const res = await api.createCareerProfile({
        driver_name: driverName.trim() || 'Driver',
        discipline: startDiscipline,
        starter_car_id: Number(selectedStarterId),
        start_year: Number(startYear),
        driver_world_mode: driverWorldMode,
      })
      setDriverName('')
      setShowCreate(false)
      await loadProfiles(res.profile.id)
      await loadHub(res.profile.id)
    } catch (err) {
      setError(err.message)
    } finally {
      setBusy(false)
    }
  }

  const handleDeleteProfile = async () => {
    if (!hub?.profile?.id) return
    setBusy(true)
    setError('')
    try {
      await api.deleteCareerProfile(hub.profile.id)
      setShowDeleteModal(false)
      onSelectCareerId(null)
      await loadProfiles()
    } catch (err) {
      setError(err.message)
    } finally {
      setBusy(false)
    }
  }

  const handleBuyCar = async (car) => {
    if (!hub?.profile?.id) return
    setBusy(true)
    setError('')
    setNotice('')
    try {
      const res = await api.buyCareerCar(hub.profile.id, car.car_id)
      setNotice(
        `Purchased ${res.car_name} for ${fmtMoney(res.price_paid)}. Run a 50% Evaluation Test to clear it for racing.`
      )
      await loadHub(hub.profile.id)
      await loadProfiles(hub.profile.id)
    } catch (err) {
      setError(err.message)
    } finally {
      setBusy(false)
    }
  }

  const handleSellCar = async (g) => {
    if (!hub?.profile?.id) return
    setBusy(true)
    setError('')
    setNotice('')
    try {
      const res = await api.sellCareerCar(hub.profile.id, g.car_id)
      setNotice(`Sold ${g.car_name} for ${fmtMoney(res.sale_value)} (70% resale value).`)
      await loadHub(hub.profile.id)
      await loadProfiles(hub.profile.id)
    } catch (err) {
      setError(err.message)
    } finally {
      setBusy(false)
    }
  }

  const handleSignSponsor = async (sp) => {
    if (!hub?.profile?.id) return
    setBusy(true)
    setError('')
    setNotice('')
    try {
      const res = await api.signCareerSponsor(hub.profile.id, sp.id)
      setNotice(
        `Signed ${res.sponsor_name}! Signing bonus ${fmtMoney(res.signing_bonus)} deposited.`
      )
      await loadHub(hub.profile.id)
      await loadProfiles(hub.profile.id)
    } catch (err) {
      setError(err.message)
    } finally {
      setBusy(false)
    }
  }

  const handleDeclineSponsor = async (sponsorId) => {
    if (!hub?.profile?.id) return
    setBusy(true)
    try {
      await api.declineCareerSponsor(hub.profile.id, sponsorId)
      await loadHub(hub.profile.id)
    } catch (err) {
      setError(err.message)
    } finally {
      setBusy(false)
    }
  }

  const handleAdvanceYear = async () => {
    if (!hub?.profile?.id) return
    setBusy(true)
    setError('')
    setNotice('')
    try {
      const res = await api.advanceCareerYear(hub.profile.id)
      if (res.silly_season_digest) {
        setDigestModal(res.silly_season_digest)
      }
      setNotice(
        `Advanced to ${res.current_year} Season!${
          res.new_offers_generated > 0
            ? ` ${res.new_offers_generated} new contract offer(s) arrived in your Inbox.`
            : ''
        }`
      )
      await loadHub(hub.profile.id)
      await loadProfiles(hub.profile.id)
    } catch (err) {
      setError(err.message)
    } finally {
      setBusy(false)
    }
  }

  const handleLaunchTestInvite = async (inv) => {
    setBusy(true)
    setError('')
    setNotice('')
    try {
      const res = await api.launchTestInvite(inv.id)
      setNotice(
        `Test session ready (${res.ai_car_count} cars · 120 min Practice). Run the session in iRacing, then click Sync Test Result.`
      )
      await loadHub(hub.profile.id)
    } catch (err) {
      setError(err.message)
    } finally {
      setBusy(false)
    }
  }

  const handleSyncTestInvite = async (inv) => {
    setBusy(true)
    setError('')
    setNotice('')
    try {
      const res = await api.syncTestInvite(inv.id)
      setNotice(
        res.passed
          ? `Test Drive PASSED (${Number(res.achieved_rating).toFixed(1)}% vs ${res.target_rating}% target)! A formal Contract Offer has arrived from ${inv.team_name}.`
          : `Test Drive logged (${Number(res.achieved_rating).toFixed(1)}% vs ${res.target_rating}% target). Keep building pace for the next invitation.`
      )
      await loadHub(hub.profile.id)
    } catch (err) {
      setError(err.message)
    } finally {
      setBusy(false)
    }
  }

  const openAcceptModal = async (offer) => {
    setAcceptingOffer(offer)
    setOfferRosterKey('')
    try {
      const res = await api.getAvailableRosters({
        car_path: offer.car_path || '',
        car_id: String(offer.car_id || ''),
        show_all: 'false',
      })
      setOfferRosters(res.rosters || [])
    } catch {
      setOfferRosters([])
    }
  }

  const confirmAcceptOffer = async () => {
    if (!acceptingOffer || !hub?.profile?.id) return
    setBusy(true)
    setError('')
    try {
      let roster_vault_id = null
      let roster_source_folder = null
      if (offerRosterKey.startsWith('vault:')) {
        roster_vault_id = Number(offerRosterKey.slice('vault:'.length))
      } else if (offerRosterKey.startsWith('airosters:')) {
        roster_source_folder = offerRosterKey.slice('airosters:'.length)
      }
      const res = await api.acceptCareerOffer(hub.profile.id, acceptingOffer.id, {
        roster_vault_id,
        roster_source_folder,
      })
      const acceptedTeam = acceptingOffer.team_name
      const acceptedCar = acceptingOffer.car_name
      setAcceptingOffer(null)
      setNotice(`Accepted ${acceptedTeam} (${acceptedCar}) — added to your schedule.`)
      await loadHub(hub.profile.id)
      setCalendarRefreshToken((n) => n + 1)
    } catch (err) {
      setError(err.message)
    } finally {
      setBusy(false)
    }
  }

  const handleDeclineOffer = async (offerId) => {
    if (!hub?.profile?.id) return
    setBusy(true)
    try {
      await api.declineCareerOffer(hub.profile.id, offerId)
      await loadHub(hub.profile.id)
    } catch (err) {
      setError(err.message)
    } finally {
      setBusy(false)
    }
  }

  // --- CREATE NEW CAREER SCREEN ---
  if (showCreate) {
    return (
      <section className="space-y-5">
        <div className="flex items-center justify-between flex-wrap gap-3">
          <div>
            {profiles.length > 0 && (
              <button
                type="button"
                className="back-link"
                onClick={() => setShowCreate(false)}
              >
                ← Back to Career Hub
              </button>
            )}
            <h1 className="text-4xl md:text-5xl font-bold leading-none">
              Start a Career
            </h1>
            <p className="text-sm text-[var(--muted)] mt-1.5">
              Choose your driver name, starting year, and 1 free Rookie or Class D starter car. You can buy cars across any discipline later.
            </p>
          </div>
        </div>

        {error && (
          <div className="p-3 rounded-lg border border-[var(--red)] bg-red-500/10 text-sm text-[var(--red)]">
            {error}
          </div>
        )}

        <form onSubmit={handleCreateProfile} className="space-y-5">
          {/* Era Quick-Start Presets */}
          <div className="panel space-y-2">
            <div className="mono text-xs uppercase text-[var(--muted)]">
              Era Quick-Start Presets (Optional)
            </div>
            <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-2.5">
              {[
                { yr: 2006, label: '2006 · V8 Era', desc: 'Vettel, Hamilton, Kubica, GP2 & ALMS' },
                { yr: 2014, label: '2014 · Junior Boom', desc: 'Verstappen, Leclerc, Norris, F4 launch' },
                { yr: 2018, label: '2018 · Modern Ladder', desc: 'Piastri, Russell, Palou, IR18/F2 era' },
                { yr: 2026, label: '2026 · Current Season', desc: 'Freddie Slater, Alex Dunne, GTP & Hypercar' },
              ].map((p) => (
                <button
                  key={p.yr}
                  type="button"
                  onClick={() => setStartYear(p.yr)}
                  className={`text-left p-2.5 rounded-lg border transition ${
                    Number(startYear) === p.yr
                      ? 'border-[var(--red)] bg-[var(--panel2)]'
                      : 'border-[var(--line)] bg-[var(--panel)] hover:border-[var(--muted)]'
                  }`}
                >
                  <div className="cond text-sm font-bold">{p.label}</div>
                  <div className="text-[11px] text-[var(--muted)] mt-0.5">{p.desc}</div>
                </button>
              ))}
            </div>
          </div>

          <div className="panel grid grid-cols-1 md:grid-cols-4 gap-4">
            <div className="field">
              <label>Driver Name</label>
              <input
                value={driverName}
                onChange={(e) => setDriverName(e.target.value)}
                placeholder="e.g. Alex Morgan"
                required
              />
            </div>
            <div className="field">
              <label>Starting Year</label>
              <input
                type="number"
                min={1940}
                max={2100}
                value={startYear}
                onChange={(e) => setStartYear(Number(e.target.value))}
              />
            </div>
            <div className="field">
              <label>Starting Discipline</label>
              <select
                value={startDiscipline}
                onChange={(e) => {
                  setStartDiscipline(e.target.value)
                  setSelectedStarterId(null)
                }}
              >
                {DISCIPLINE_OPTS.map((d) => (
                  <option key={d.key} value={d.key}>
                    {d.label}
                  </option>
                ))}
              </select>
            </div>
            <div className="field">
              <label>Driver World Pool</label>
              <select
                value={driverWorldMode}
                onChange={(e) => setDriverWorldMode(e.target.value)}
              >
                <option value="real">Real-World Drivers + Regens (689 real)</option>
                <option value="fictional">Fictional Drivers Only</option>
              </select>
            </div>
          </div>

          <div className="panel space-y-3">
            <div className="flex items-center justify-between flex-wrap gap-2">
              <div>
                <h3 className="text-xl font-bold m-0">
                  Pick Your Free Starter Car (Rookie / Class D)
                </h3>
                <p className="text-xs text-[var(--muted)] m-0">
                  You&apos;ll complete a 50% Evaluation Test in this car before entering your first Career Championship.
                </p>
              </div>
              <select
                className="px-2.5 py-1.5 rounded-lg border border-[var(--line)] bg-[var(--panel)] text-sm text-[var(--ink)]"
                value={starterOwnership}
                onChange={(e) => setStarterOwnership(e.target.value)}
              >
                <option value="owned">Owned Cars Only</option>
                <option value="all">All Cars</option>
              </select>
            </div>

            {starterCars.length === 0 ? (
              <div className="text-sm text-[var(--muted)] py-4">
                No owned Rookie/Class D cars found for this discipline. Switch to <b>All Cars</b> or try another discipline.
              </div>
            ) : (
              <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3 max-h-[420px] overflow-y-auto pr-1">
                {starterCars.map((car) => (
                  <button
                    key={car.car_id}
                    type="button"
                    className={`pick flex flex-col gap-2 ${
                      selectedStarterId === car.car_id ? 'sel' : ''
                    }`}
                    onClick={() => setSelectedStarterId(car.car_id)}
                  >
                    <CarGraphic
                      carId={car.car_id}
                      carName={car.car_name}
                      discipline={car.discipline}
                      fullWidth
                    />
                    <div className="flex items-start justify-between gap-2 w-full">
                      <h4 className="leading-tight text-left">{car.car_name}</h4>
                      <span
                        className={`mono text-[11px] font-bold px-1.5 py-0.5 rounded shrink-0 ${
                          TIER_COLORS[car.license_tier] || 'bg-slate-600 text-white'
                        }`}
                      >
                        {car.license_tier}
                      </span>
                    </div>
                    <span className="meta mt-auto">
                      Free Starter · {car.is_rain_enabled ? 'Rain' : 'Dry'}
                    </span>
                  </button>
                ))}
              </div>
            )}
          </div>

          <div className="flex items-center gap-3">
            <button
              type="submit"
              className="btn"
              disabled={busy || !selectedStarterId}
            >
              {busy ? 'Creating Career...' : 'Launch Career →'}
            </button>
            {profiles.length > 0 && (
              <button
                type="button"
                className="btn ghost"
                onClick={() => setShowCreate(false)}
              >
                Cancel
              </button>
            )}
          </div>
        </form>
      </section>
    )
  }

  if (!hub) {
    return <div className="text-sm text-[var(--muted)]">Loading Career Hub...</div>
  }

  const prof = hub.profile
  const scouting = hub.scouting
  const nextTarget = scouting?.next_target_tier || 'C'
  const nextScout = scouting?.tiers?.[nextTarget]
  const garageIds = new Set((hub.garage || []).map((g) => g.car_id))
  const pendingOffers = (hub.offers || []).filter((o) => o.status === 'pending')
  const pendingCrownJewels = pendingOffers.filter((o) => o.offer_type === 'crown_jewel')
  const pendingContracts = pendingOffers.filter(
    (o) => o.offer_type !== 'historic_invite' && o.offer_type !== 'crown_jewel'
  )
  const pendingHistoricInvites = pendingOffers.filter((o) => o.offer_type === 'historic_invite')
  const activeSponsors = (hub.sponsors || []).filter((s) => s.status === 'active')
  const sponsorOffers = (hub.sponsors || []).filter((s) => s.status === 'offer')
  const pendingTests = (hub.test_invites || []).filter(
    (t) => t.status === 'pending' || t.status === 'launched'
  )
  const unreadInboxCount = pendingOffers.length + pendingTests.length + sponsorOffers.length

  const handleAdvanceDate = async () => {
    setBusy(true)
    setError('')
    setNotice('')
    try {
      const res = await api.advanceCareerDate(prof.id)
      setPausedEvent(res.paused_for || null)
      setNotice(res.message || `Advanced to ${res.current_date}`)
      await loadHub(prof.id)
      setCalendarRefreshToken((n) => n + 1)
    } catch (err) {
      setError(err.message)
    } finally {
      setBusy(false)
    }
  }

  const handleOpenTestEvent = (ev) => {
    if (ev.kind === 'eval_test') {
      if (onStartCareerTesting) {
        onStartCareerTesting(prof.id, ev.car_id)
      }
      return
    }
    setTab('offers')
  }

  const handleOpenShowroomCar = (car) => {
    if (car?.discipline) setDealerDisc(car.discipline)
    if (car?.license_tier) setDealerTier(car.license_tier)
    setDealerOwned('all')
    setTab('garage')
    setNotice(`Showing ${car?.car_name || 'car'} in the Showroom — buy it, then schedule its mid-week Eval Test!`)
  }

  return (
    <section className="flex flex-col gap-gutter-md">
      {/* Compact Calendar-First Career Top Bar */}
      <header className="bg-surface-container border border-outline-variant rounded p-gutter-lg flex flex-col gap-gutter-md">
        <div className="flex flex-col xl:flex-row xl:items-center justify-between gap-gutter-md">
          {/* Left: Driver Identity + Profile Switcher */}
          <div className="flex items-center gap-gutter-md flex-wrap">
            <span
              className={`px-gutter-sm py-0.5 rounded-xs font-mono text-mono-sm uppercase font-bold ${
                TIER_COLORS[prof.career_tier] || 'bg-slate-600 text-white'
              }`}
            >
              CLASS {prof.career_tier}
            </span>
            <h1 className="font-headline text-headline-lg uppercase text-on-surface m-0">
              {prof.driver_name}
            </h1>
            <span className="font-mono text-mono-sm text-on-surface-variant">
              {prof.discipline_label}
            </span>

            {profiles.length > 1 && (
              <select
                className="px-gutter-sm py-1 rounded-xs border border-outline bg-surface text-on-surface font-mono text-mono-sm"
                value={prof.id}
                onChange={(e) => {
                  setPausedEvent(null)
                  onSelectCareerId(Number(e.target.value))
                }}
              >
                {profiles.map((p) => (
                  <option key={p.id} value={p.id}>
                    {p.driver_name} ({p.current_year})
                  </option>
                ))}
              </select>
            )}
            <button
              type="button"
              onClick={() => setShowCreate(true)}
              className="px-gutter-sm py-1 rounded-xs bg-surface-container-high text-on-surface-variant border border-outline-variant hover:text-on-surface cursor-pointer font-mono text-[11px] uppercase"
            >
              + New
            </button>
            <button
              type="button"
              onClick={() => setShowDeleteModal(true)}
              title="Delete Career Profile"
              className="px-gutter-sm py-1 rounded-xs bg-surface-container-high text-on-surface-muted border border-outline-variant hover:text-primary hover:border-primary cursor-pointer font-mono text-[11px] uppercase"
            >
              Delete
            </button>
          </div>

          {/* Right: Current Date + Bank Balance + Advance to Next Event CTA */}
          <div className="flex items-center gap-gutter-md flex-wrap">
            <div className="px-gutter-md py-1.5 rounded-sm bg-surface border border-outline-variant flex items-center gap-gutter-sm">
              <span className="material-symbols-outlined text-[16px] text-primary" aria-hidden="true">
                calendar_today
              </span>
              <div>
                <div className="font-mono text-[9px] uppercase text-on-surface-muted leading-none">
                  Career Date
                </div>
                <div className="font-mono text-mono-md text-on-surface font-semibold tabular-nums leading-tight">
                  {prof.current_date || `${prof.current_year}-03-01`}
                </div>
              </div>
            </div>

            <div className="px-gutter-md py-1.5 rounded-sm bg-surface border border-outline-variant">
              <div className="font-mono text-[9px] uppercase text-on-surface-muted leading-none">
                Bank Balance
              </div>
              <div className="font-mono text-mono-md text-success font-bold tabular-nums leading-tight">
                {fmtMoney(prof.money_balance)}
              </div>
            </div>

            {hub.can_advance_year ? (
              <button
                type="button"
                disabled={busy}
                onClick={handleAdvanceYear}
                className="inline-flex items-center justify-center gap-gutter-sm px-gutter-xl py-2.5 rounded-sm bg-primary text-on-primary hover:bg-primary-hover transition-colors cursor-pointer uppercase font-headline font-bold text-label-lg disabled:opacity-40"
              >
                <span>Advance to {prof.current_year + 1} Season</span>
                <span className="material-symbols-outlined text-[18px]" aria-hidden="true">
                  arrow_forward
                </span>
              </button>
            ) : (
              <button
                type="button"
                disabled={busy}
                onClick={handleAdvanceDate}
                className="inline-flex items-center justify-center gap-gutter-sm px-gutter-xl py-2.5 rounded-sm bg-primary text-on-primary hover:bg-primary-hover transition-colors cursor-pointer uppercase font-headline font-bold text-label-lg disabled:opacity-40"
              >
                <span>Advance to Next Event</span>
                <span className="material-symbols-outlined text-[18px]" aria-hidden="true">
                  fast_forward
                </span>
              </button>
            )}
          </div>
        </div>

        {/* Hub Navigation Buttons */}
        <nav aria-label="Career Hub sections" className="flex items-center gap-gutter-xs flex-wrap pt-gutter-sm border-t border-outline-variant">
          {[
            ['overview', 'Overview', 'dashboard', 0],
            ['calendar', 'Calendar', 'calendar_month', 0],
            ['offers', 'Inbox / Offers', 'mail', unreadInboxCount],
            ['garage', `Garage & Showroom (${hub.garage.length})`, 'directions_car', 0],
            ['seasons', `Active Seasons (${hub.year_championships_count})`, 'leaderboard', 0],
            ['sponsors', 'Sponsors & Ledger', 'account_balance_wallet', 0],
            ['bio', 'Bio & Rivals', 'person', 0],
          ].map(([id, label, icon, badge]) => (
            <button
              key={id}
              type="button"
              onClick={() => setTab(id)}
              className={`inline-flex items-center gap-1.5 px-gutter-md py-1.5 rounded-sm font-body text-body-sm transition-colors cursor-pointer ${
                tab === id
                  ? 'bg-surface-container-high text-on-surface border border-outline font-semibold'
                  : 'text-on-surface-variant hover:text-on-surface hover:bg-surface-container-high border border-transparent'
              }`}
            >
              <span className="material-symbols-outlined text-[16px]" aria-hidden="true">
                {icon}
              </span>
              <span>{label}</span>
              {badge > 0 && (
                <span className="px-1.5 py-0.2 rounded-full bg-primary text-on-primary font-mono text-[10px] font-bold">
                  {badge}
                </span>
              )}
            </button>
          ))}
          {onOpenWorldRacing && (
            <button
              type="button"
              onClick={() => onOpenWorldRacing(prof.id)}
              className="ml-auto inline-flex items-center gap-1.5 px-gutter-md py-1.5 rounded-sm bg-surface text-on-surface-variant border border-outline-variant hover:text-on-surface hover:border-outline transition-colors cursor-pointer font-body text-body-sm"
            >
              <span className="material-symbols-outlined text-[16px]" aria-hidden="true">
                public
              </span>
              <span>World Racing →</span>
            </button>
          )}
        </nav>
      </header>

      {/* Auto-Pause Action Strip after Advance to Next Event */}
      {pausedEvent && (
        <div className="bg-surface-container-high border border-primary rounded p-gutter-md flex items-center justify-between gap-gutter-md flex-wrap">
          <div className="flex items-center gap-gutter-sm">
            <span className="px-gutter-sm py-0.5 rounded-xs bg-primary text-on-primary font-mono text-mono-sm uppercase font-bold">
              {pausedEvent.date}
            </span>
            <div>
              <div className="font-headline text-label-lg uppercase text-on-surface">
                {pausedEvent.title}
              </div>
              <div className="text-body-sm text-on-surface-variant">{pausedEvent.subtitle}</div>
            </div>
          </div>
          <div className="flex items-center gap-gutter-sm">
            {(pausedEvent.kind === 'enrolled_race' ||
              pausedEvent.kind === 'wildcard_race' ||
              pausedEvent.kind === 'crown_jewel_race') && (
              <button
                type="button"
                onClick={() =>
                  onOpenWeekendDirect
                    ? onOpenWeekendDirect(pausedEvent.championship_id, pausedEvent.round_id)
                    : onOpenChampionship(pausedEvent.championship_id)
                }
                className="px-gutter-lg py-gutter-xs rounded-sm bg-primary text-on-primary hover:bg-primary-hover font-headline text-label-sm uppercase cursor-pointer"
              >
                Enter Race Weekend →
              </button>
            )}
            {(pausedEvent.kind === 'eval_test' ||
              pausedEvent.kind === 'test_invite' ||
              pausedEvent.kind === 'track_day' ||
              pausedEvent.kind === 'private_test') && (
              <button
                type="button"
                onClick={() => handleOpenTestEvent(pausedEvent)}
                className="px-gutter-lg py-gutter-xs rounded-sm bg-primary text-on-primary hover:bg-primary-hover font-headline text-label-sm uppercase cursor-pointer"
              >
                Open Test Session →
              </button>
            )}
            {pausedEvent.kind === 'offer_deadline' && (
              <button
                type="button"
                onClick={() => setTab('offers')}
                className="px-gutter-lg py-gutter-xs rounded-sm bg-primary text-on-primary hover:bg-primary-hover font-headline text-label-sm uppercase cursor-pointer"
              >
                Review Offer →
              </button>
            )}
            <button
              type="button"
              onClick={() => setPausedEvent(null)}
              className="px-gutter-sm py-gutter-xs rounded-xs bg-surface text-on-surface-variant border border-outline-variant cursor-pointer font-body text-body-sm"
            >
              Dismiss
            </button>
          </div>
        </div>
      )}

      {error && (
        <div className="p-gutter-md rounded-sm border border-error bg-error-container text-on-error-container text-body-sm">
          {error}
        </div>
      )}
      {(notice || externalNotice) && (
        <div className="p-gutter-md rounded-sm border border-success bg-success-container text-on-success-container text-body-sm flex items-center justify-between gap-gutter-md">
          <span>{notice || externalNotice}</span>
          <button
            type="button"
            onClick={() => {
              setNotice('')
              if (onClearExternalNotice) onClearExternalNotice()
            }}
            className="font-mono text-mono-sm uppercase underline bg-transparent border-0 text-inherit cursor-pointer"
          >
            Dismiss
          </button>
        </div>
      )}

      {/* TAB 0 (DEFAULT): CAREER OVERVIEW PIT-WALL */}
      {tab === 'overview' && (() => {
        const upcomingEvents = hub.upcoming_events || []
        const nextEv = hub.next_event || upcomingEvents[0] || null
        const activeChamps = (hub.current_year_championships || []).filter((c) => c.status !== 'completed')
        const garageList = hub.garage || []
        const activeCarId =
          selectedRecordCarId && garageList.some((g) => String(g.car_id) === String(selectedRecordCarId))
            ? String(selectedRecordCarId)
            : garageList[0]
              ? String(garageList[0].car_id)
              : ''
        const carRec = activeCarId ? (hub.garage_records || {})[activeCarId] || null : null
        const nextBadge = nextEv ? EVENT_BADGE_STYLES[nextEv.kind] || EVENT_BADGE_STYLES.enrolled_race : null

        const openOverviewEvent = (ev) => {
          if (!ev) return
          if (
            ev.kind === 'eval_test' ||
            ev.kind === 'test_invite' ||
            ev.kind === 'track_day' ||
            ev.kind === 'private_test'
          ) {
            handleOpenTestEvent(ev)
          } else if (onOpenWeekendDirect && ev.championship_id && ev.round_id) {
            onOpenWeekendDirect(ev.championship_id, ev.round_id)
          } else if (ev.championship_id) {
            onOpenChampionship(ev.championship_id)
          }
        }

        return (
          <div className="flex flex-col gap-gutter-lg">
            {/* NEXT EVENT HERO CARD */}
            <section className="bg-surface-container border border-outline-variant rounded overflow-hidden">
              <div className="p-gutter-xl flex flex-col lg:flex-row lg:items-center justify-between gap-gutter-lg border-l-4 border-primary">
                {nextEv ? (
                  <>
                    <div className="min-w-0 flex-1 space-y-2">
                      <div className="flex items-center gap-gutter-sm flex-wrap">
                        <span className="font-mono text-[10px] uppercase tracking-wider text-on-surface-muted">
                          Next Scheduled Event
                        </span>
                        <span className={`px-2 py-0.5 rounded-xs border font-mono text-[10px] uppercase font-bold ${nextBadge.cls}`}>
                          {nextBadge.label}
                        </span>
                        <span className="px-2 py-0.5 rounded-xs bg-surface border border-outline-variant font-mono text-[11px] font-semibold text-on-surface tabular-nums">
                          {nextEv.date}
                        </span>
                        {nextEv.is_ready ? (
                          <span className="px-2 py-0.5 rounded-xs bg-success-container text-on-success-container border border-success font-mono text-[10px] uppercase font-bold">
                            Ready to Race
                          </span>
                        ) : (
                          <span className="px-2 py-0.5 rounded-xs bg-surface-container-high text-on-surface-muted border border-outline-variant font-mono text-[10px] uppercase">
                            Scheduled Ahead
                          </span>
                        )}
                      </div>

                      <h2 className="font-headline text-headline-lg md:text-2xl uppercase text-on-surface m-0 leading-tight">
                        {nextEv.title}
                      </h2>

                      <div className="flex items-center gap-gutter-md flex-wrap font-mono text-mono-sm text-on-surface-variant">
                        <span className="inline-flex items-center gap-1">
                          <span className="material-symbols-outlined text-[16px]" aria-hidden="true">location_on</span>
                          {nextEv.track_name}
                        </span>
                        <span className="inline-flex items-center gap-1">
                          <span className="material-symbols-outlined text-[16px]" aria-hidden="true">directions_car</span>
                          {nextEv.car_name}
                        </span>
                        {nextEv.weather_preview && (
                          <span className="inline-flex items-center gap-1 text-on-surface">
                            <span className="material-symbols-outlined text-[16px]" aria-hidden="true">partly_cloudy_day</span>
                            {nextEv.weather_preview}
                          </span>
                        )}
                      </div>
                    </div>

                    <div className="flex items-center gap-gutter-sm flex-wrap shrink-0">
                      {nextEv.is_ready ? (
                        <button
                          type="button"
                          onClick={() => openOverviewEvent(nextEv)}
                          className="inline-flex items-center gap-gutter-sm px-gutter-xl py-2.5 rounded-sm bg-primary text-on-primary hover:bg-primary-hover font-headline font-bold text-label-lg uppercase cursor-pointer"
                        >
                          <span>
                            {nextEv.kind === 'eval_test' ||
                            nextEv.kind === 'test_invite' ||
                            nextEv.kind === 'track_day' ||
                            nextEv.kind === 'private_test'
                              ? 'Open Test Session'
                              : 'Enter Race Weekend'}
                          </span>
                          <span className="material-symbols-outlined text-[18px]" aria-hidden="true">arrow_forward</span>
                        </button>
                      ) : (
                        <button
                          type="button"
                          disabled={busy}
                          onClick={handleAdvanceDate}
                          className="inline-flex items-center gap-gutter-sm px-gutter-xl py-2.5 rounded-sm bg-primary text-on-primary hover:bg-primary-hover font-headline font-bold text-label-lg uppercase cursor-pointer disabled:opacity-40"
                        >
                          <span>Advance to Next Event</span>
                          <span className="material-symbols-outlined text-[18px]" aria-hidden="true">fast_forward</span>
                        </button>
                      )}
                      <button
                        type="button"
                        onClick={() => setTab('calendar')}
                        className="px-gutter-md py-2.5 rounded-sm bg-surface text-on-surface-variant border border-outline-variant hover:text-on-surface hover:border-outline font-mono text-mono-sm uppercase cursor-pointer"
                      >
                        Full Calendar
                      </button>
                    </div>
                  </>
                ) : (
                  <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-gutter-md w-full">
                    <div>
                      <div className="font-mono text-[10px] uppercase text-on-surface-muted">
                        Season Schedule
                      </div>
                      <h2 className="font-headline text-headline-lg uppercase text-on-surface m-0 mt-1">
                        {hub.can_advance_year
                          ? `${prof.current_year} Season Complete`
                          : 'No Upcoming Events Scheduled'}
                      </h2>
                      <p className="text-body-sm text-on-surface-variant m-0 mt-1">
                        {hub.can_advance_year
                          ? `All active ${prof.current_year} programs are finished. Advance to ${prof.current_year + 1} for new contracts and calendars.`
                          : 'Open the Calendar to enter a Wildcard or join a series, or start a season from your Garage.'}
                      </p>
                    </div>
                    <div className="flex items-center gap-gutter-sm shrink-0">
                      {hub.can_advance_year ? (
                        <button
                          type="button"
                          disabled={busy}
                          onClick={handleAdvanceYear}
                          className="px-gutter-xl py-2.5 rounded-sm bg-primary text-on-primary hover:bg-primary-hover font-headline font-bold text-label-lg uppercase cursor-pointer"
                        >
                          Advance to {prof.current_year + 1} →
                        </button>
                      ) : (
                        <button
                          type="button"
                          onClick={() => setTab('calendar')}
                          className="px-gutter-lg py-2 rounded-sm bg-primary text-on-primary hover:bg-primary-hover font-headline font-bold text-label-sm uppercase cursor-pointer"
                        >
                          Browse Calendar →
                        </button>
                      )}
                    </div>
                  </div>
                )}
              </div>
            </section>

            {/* MAIN 2-COLUMN OVERVIEW GRID */}
            <div className="grid grid-cols-1 xl:grid-cols-12 gap-gutter-lg items-start">
              {/* LEFT 7 COLS: UPCOMING RACE ENTRIES + ACTIVE CHAMPIONSHIPS */}
              <div className="xl:col-span-7 flex flex-col gap-gutter-lg">
                {/* UPCOMING RACE ENTRIES LIST */}
                <section className="bg-surface-container border border-outline-variant rounded overflow-hidden">
                  <div className="px-gutter-xl py-gutter-md bg-surface-container-high border-b border-outline-variant flex items-center justify-between gap-2">
                    <div className="flex items-center gap-gutter-sm">
                      <span className="w-1 h-4 bg-primary rounded-xs" aria-hidden="true" />
                      <h3 className="font-headline text-headline-md uppercase text-on-surface m-0">
                        Upcoming Race Entries ({upcomingEvents.length})
                      </h3>
                    </div>
                    <button
                      type="button"
                      onClick={() => setTab('calendar')}
                      className="font-mono text-mono-sm text-primary hover:underline bg-transparent border-0 p-0 cursor-pointer uppercase"
                    >
                      Open Calendar →
                    </button>
                  </div>
                  {upcomingEvents.length === 0 ? (
                    <div className="p-gutter-xl text-body-sm text-on-surface-variant">
                      No upcoming events on your schedule. Browse the Calendar to sign up for wildcards or join a series.
                    </div>
                  ) : (
                    <ul className="divide-y divide-outline-variant m-0 p-0 list-none max-h-[380px] overflow-y-auto telemetry-scroll">
                      {upcomingEvents.slice(0, 14).map((ev) => {
                        const badge = EVENT_BADGE_STYLES[ev.kind] || EVENT_BADGE_STYLES.enrolled_race
                        return (
                          <li
                            key={ev.id}
                            className="px-gutter-xl py-gutter-sm flex items-center justify-between gap-gutter-md hover:bg-surface-container-high/60 transition-colors"
                          >
                            <div className="flex items-center gap-gutter-md min-w-0">
                              <span className="font-mono text-mono-sm font-semibold text-on-surface tabular-nums shrink-0 px-2 py-0.5 rounded-xs bg-surface border border-outline-variant">
                                {ev.date}
                              </span>
                              <div className="min-w-0">
                                <div className="flex items-center gap-1.5 flex-wrap">
                                  <span className={`px-1.5 py-0.2 rounded-xs border font-mono text-[9px] uppercase font-bold ${badge.cls}`}>
                                    {badge.label}
                                  </span>
                                  <span className="text-body-md font-semibold text-on-surface truncate">
                                    {ev.title}
                                  </span>
                                </div>
                                <div className="font-mono text-[11px] text-on-surface-muted truncate">
                                  {ev.track_name} · {ev.car_name}
                                </div>
                              </div>
                            </div>
                            <div className="shrink-0">
                              {ev.is_ready ? (
                                <button
                                  type="button"
                                  onClick={() => openOverviewEvent(ev)}
                                  className="px-gutter-md py-1 rounded-xs bg-primary text-on-primary hover:bg-primary-hover font-mono text-[11px] uppercase font-bold cursor-pointer"
                                >
                                  Open →
                                </button>
                              ) : (
                                <span className="font-mono text-[10px] uppercase text-on-surface-muted px-2 py-0.5 rounded-xs bg-surface border border-outline-variant">
                                  Scheduled
                                </span>
                              )}
                            </div>
                          </li>
                        )
                      })}
                    </ul>
                  )}
                </section>

                {/* ACTIVE CHAMPIONSHIPS SUMMARY */}
                <section className="bg-surface-container border border-outline-variant rounded p-gutter-xl flex flex-col gap-gutter-md">
                  <div className="flex items-center justify-between gap-2 flex-wrap">
                    <div className="flex items-center gap-gutter-sm">
                      <span className="w-1 h-4 bg-primary rounded-xs" aria-hidden="true" />
                      <h3 className="font-headline text-headline-md uppercase text-on-surface m-0">
                        Active Championships ({activeChamps.length})
                      </h3>
                    </div>
                    <button
                      type="button"
                      onClick={() => setTab('seasons')}
                      className="font-mono text-mono-sm text-primary hover:underline bg-transparent border-0 p-0 cursor-pointer uppercase"
                    >
                      All {prof.current_year} Programs →
                    </button>
                  </div>

                  {activeChamps.length === 0 ? (
                    <div className="p-gutter-lg rounded-sm border border-dashed border-outline text-body-sm text-on-surface-variant">
                      No active championships running right now. Start a season from your Garage or join a series from the Calendar.
                    </div>
                  ) : (
                    <div className="grid grid-cols-1 md:grid-cols-2 gap-gutter-md">
                      {activeChamps.map((c) => {
                        const pct = c.total_rounds > 0 ? Math.round((c.completed_rounds / c.total_rounds) * 100) : 0
                        return (
                          <div
                            key={c.id}
                            onClick={() => onOpenChampionship(c.id)}
                            className="p-gutter-md rounded-sm bg-surface-container-high border border-outline-variant hover:border-primary transition-colors cursor-pointer flex flex-col gap-gutter-sm"
                          >
                            <div className="flex items-center gap-gutter-sm">
                              <div className="w-24 shrink-0">
                                <CarGraphic carId={c.car_id} carName={c.car_name} discipline={c.discipline} fullWidth />
                              </div>
                              <div className="min-w-0 flex-1">
                                <div className="flex items-center gap-1.5 flex-wrap">
                                  <span className="px-1.5 py-0.2 rounded-xs bg-surface border border-primary/50 text-primary font-mono text-[9px] uppercase font-bold">
                                    {c.is_crown_jewel ? 'Crown Jewel' : c.is_wildcard ? 'Wildcard' : c.is_contract ? 'Contract' : 'Privateer'}
                                  </span>
                                  <span className="font-mono text-[10px] text-on-surface-muted tabular-nums">
                                    {c.completed_rounds}/{c.total_rounds} Rnds
                                  </span>
                                </div>
                                <h4 className="font-headline text-label-lg uppercase text-on-surface truncate m-0 mt-0.5">
                                  {c.name}
                                </h4>
                                <div className="font-mono text-[11px] text-on-surface-muted truncate">
                                  {c.car_name}
                                </div>
                              </div>
                            </div>

                            <div className="grid grid-cols-3 gap-1.5 pt-1 border-t border-outline-variant/60 font-mono text-center">
                              <div className="bg-surface rounded-xs py-1 px-1.5 border border-outline-variant/60">
                                <div className="text-[9px] uppercase text-on-surface-muted">Pos</div>
                                <div className="text-mono-sm font-bold text-on-surface tabular-nums">{c.user_position}</div>
                              </div>
                              <div className="bg-surface rounded-xs py-1 px-1.5 border border-outline-variant/60">
                                <div className="text-[9px] uppercase text-on-surface-muted">Points</div>
                                <div className="text-mono-sm font-bold text-on-surface tabular-nums">
                                  {Math.round(c.player_points || 0)}
                                </div>
                              </div>
                              <div className="bg-surface rounded-xs py-1 px-1.5 border border-outline-variant/60">
                                <div className="text-[9px] uppercase text-on-surface-muted">W / Pod</div>
                                <div className="text-mono-sm font-bold text-on-surface tabular-nums">
                                  {c.player_wins || 0} / {c.player_podiums || 0}
                                </div>
                              </div>
                            </div>

                            <div className="w-full h-1.5 bg-surface rounded-full overflow-hidden">
                              <div className="h-full bg-primary transition-all" style={{ width: `${pct}%` }} />
                            </div>
                          </div>
                        )
                      })}
                    </div>
                  )}
                </section>
              </div>

              {/* RIGHT 5 COLS: GARAGE AI PACE & TRACK RECORDS WIDGET */}
              <div className="xl:col-span-5 flex flex-col gap-gutter-lg">
                <section className="bg-surface-container border border-outline-variant rounded overflow-hidden">
                  <div className="px-gutter-xl py-gutter-md bg-surface-container-high border-b border-outline-variant flex items-center justify-between gap-2">
                    <div className="flex items-center gap-gutter-sm">
                      <span className="w-1 h-4 bg-primary rounded-xs" aria-hidden="true" />
                      <h3 className="font-headline text-headline-md uppercase text-on-surface m-0">
                        Garage AI Pace &amp; Track Records
                      </h3>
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

                  <div className="p-gutter-xl flex flex-col gap-gutter-md">
                    {/* Global AI Pace Ratings across Garage Cars */}
                    <div className="flex flex-col gap-1.5">
                      <div className="font-mono text-[10px] uppercase text-on-surface-muted">
                        AI Pace Rating
                      </div>
                      {garageList.length === 0 ? (
                        <div className="text-body-sm text-on-surface-variant">No cars in your garage yet.</div>
                      ) : (
                        <div className="divide-y divide-outline-variant/60 rounded-sm border border-outline-variant bg-surface">
                          {garageList.map((g) => (
                            <button
                              key={g.car_id}
                              type="button"
                              onClick={() => setSelectedRecordCarId(String(g.car_id))}
                              className={`w-full px-gutter-md py-2 flex items-center justify-between gap-2 text-left cursor-pointer border-0 transition-colors ${
                                String(g.car_id) === activeCarId
                                  ? 'bg-primary/10 text-on-surface'
                                  : 'bg-transparent text-on-surface-variant hover:bg-surface-container-high'
                              }`}
                            >
                              <span className="text-body-sm font-semibold truncate">{g.car_name}</span>
                              <span className="font-mono text-mono-sm font-bold tabular-nums shrink-0 text-on-surface">
                                {g.live_rating != null ? `${Number(g.live_rating).toFixed(1)}%` : 'Untested'}
                              </span>
                            </button>
                          ))}
                        </div>
                      )}
                    </div>

                    {/* Car Dropdown for Track Records & Recent Results */}
                    {garageList.length > 0 && (
                      <>
                        <div className="flex items-center justify-between gap-2 pt-1 border-t border-outline-variant">
                          <label htmlFor="overview-car-records" className="font-mono text-[10px] uppercase text-on-surface-muted">
                            Inspect Car Records:
                          </label>
                          <select
                            id="overview-car-records"
                            value={activeCarId}
                            onChange={(e) => setSelectedRecordCarId(e.target.value)}
                            className="px-gutter-sm py-1 rounded-sm border border-outline bg-surface text-on-surface font-body text-body-sm cursor-pointer max-w-[240px]"
                          >
                            {garageList.map((g) => (
                              <option key={g.car_id} value={String(g.car_id)}>
                                {g.car_name}
                              </option>
                            ))}
                          </select>
                        </div>

                        {/* Personal Track Records */}
                        <div className="flex flex-col gap-1.5">
                          <div className="font-mono text-[10px] uppercase text-on-surface-muted">
                            Personal Track Records ({carRec?.track_records?.length || 0})
                          </div>
                          {carRec?.track_records?.length > 0 ? (
                            <div className="divide-y divide-outline-variant/60 rounded-sm border border-outline-variant bg-surface max-h-[180px] overflow-y-auto telemetry-scroll">
                              {carRec.track_records.map((rec) => (
                                <div key={`${rec.track_id}`} className="px-gutter-md py-1.5 flex items-center justify-between gap-2">
                                  <div className="min-w-0">
                                    <div className="text-body-sm text-on-surface truncate">{rec.track_name}</div>
                                    <div className="font-mono text-[10px] text-on-surface-muted truncate">
                                      {rec.championship_name}
                                    </div>
                                  </div>
                                  <span className="font-mono text-mono-sm font-bold text-primary tabular-nums shrink-0">
                                    {fmtLapMs(rec.best_lap_ms)}
                                  </span>
                                </div>
                              ))}
                            </div>
                          ) : (
                            <div className="p-gutter-md rounded-sm border border-dashed border-outline text-body-sm text-on-surface-muted">
                              No timed laps recorded in this car yet. Complete a Practice, Qualifying, or Race session to set track records.
                            </div>
                          )}
                        </div>

                        {/* Recent Race Results */}
                        <div className="flex flex-col gap-1.5">
                          <div className="font-mono text-[10px] uppercase text-on-surface-muted">
                            Recent Race Results ({carRec?.recent_results?.length || 0})
                          </div>
                          {carRec?.recent_results?.length > 0 ? (
                            <div className="divide-y divide-outline-variant/60 rounded-sm border border-outline-variant bg-surface max-h-[180px] overflow-y-auto telemetry-scroll">
                              {carRec.recent_results.map((rx, idx) => (
                                <div key={idx} className="px-gutter-md py-1.5 flex items-center justify-between gap-2">
                                  <div className="min-w-0">
                                    <div className="text-body-sm text-on-surface truncate">{rx.track_name}</div>
                                    <div className="font-mono text-[10px] text-on-surface-muted truncate">
                                      {rx.round_date} · {rx.championship_name}
                                    </div>
                                  </div>
                                  <div className="flex items-center gap-2 shrink-0 font-mono text-mono-sm tabular-nums">
                                    <span className={`font-bold ${rx.position <= 3 ? 'text-success' : 'text-on-surface'}`}>
                                      {rx.position != null ? `P${rx.position}` : '—'}
                                    </span>
                                    <span className="text-[11px] text-on-surface-muted">{rx.incidents}x</span>
                                  </div>
                                </div>
                              ))}
                            </div>
                          ) : (
                            <div className="p-gutter-md rounded-sm border border-dashed border-outline text-body-sm text-on-surface-muted">
                              No completed races in this car yet.
                            </div>
                          )}
                        </div>
                      </>
                    )}
                  </div>
                </section>
              </div>
            </div>
          </div>
        )
      })()}

      {/* TAB 1: MONTHLY CAREER CALENDAR HUB */}
      {tab === 'calendar' && (
        <CareerCalendar
          careerId={prof.id}
          currentDate={prof.current_date}
          refreshToken={calendarRefreshToken}
          onOpenWeekendDirect={onOpenWeekendDirect}
          onOpenChampionship={onOpenChampionship}
          onOpenTestEvent={handleOpenTestEvent}
          onOpenInbox={() => setTab('offers')}
          onOpenShowroomCar={handleOpenShowroomCar}
          onCalendarMutated={(msg) => {
            if (typeof msg === 'string' && msg) setNotice(msg)
            loadHub(prof.id)
            setCalendarRefreshToken((n) => n + 1)
          }}
        />
      )}

      {/* TAB: ACTIVE SEASONS & STANDINGS */}
      {tab === 'seasons' && (
        <div className="flex flex-col gap-gutter-lg">
          <section className="bg-surface-container border border-outline-variant rounded p-gutter-xl flex flex-col gap-gutter-md">
            <div className="flex items-center justify-between gap-2 flex-wrap">
              <div className="flex items-center gap-gutter-sm">
                <span className="w-1 h-4 bg-primary rounded-xs" aria-hidden="true" />
                <h2 className="font-headline text-headline-md uppercase text-on-surface m-0">
                  {prof.current_year} Active Programs ({hub.year_championships_count})
                </h2>
              </div>
              {hub.can_start_more_this_year && (
                <button
                  type="button"
                  onClick={() => setTab('garage')}
                  className="px-gutter-md py-gutter-xs rounded-sm bg-surface-container-high text-on-surface border border-outline hover:bg-surface-hover cursor-pointer font-body text-body-sm"
                >
                  + Start Season from Garage
                </button>
              )}
            </div>
            {hub.current_year_championships.length === 0 ? (
              <div className="p-gutter-lg rounded-sm border border-dashed border-outline text-body-md text-on-surface-variant">
                No active championships in {prof.current_year} yet. Pass a 50% Evaluation Test on a car in your Garage or click a Ghost Series pill on the Calendar to join mid-season or enter a Wildcard!
              </div>
            ) : (
              <div className="grid grid-cols-1 md:grid-cols-2 gap-gutter-md">
                {hub.current_year_championships.map((c) => (
                  <div
                    key={c.id}
                    onClick={() => onOpenChampionship(c.id)}
                    className="p-gutter-md rounded-sm bg-surface-container-high border border-outline-variant hover:border-primary transition-colors cursor-pointer flex items-center gap-gutter-md"
                  >
                    <div className="w-36 shrink-0">
                      <CarGraphic carId={c.car_id} carName={c.car_name} discipline={c.discipline} fullWidth />
                    </div>
                    <div className="min-w-0 flex-1">
                      <div className="flex items-center gap-1.5 flex-wrap mb-1">
                        <span className={`px-1.5 py-0.5 rounded-xs font-mono text-[10px] uppercase border ${
                          c.status === 'completed'
                            ? 'bg-success-container text-on-success-container border-success'
                            : 'bg-surface text-on-primary-container border-primary'
                        }`}>
                          {c.status === 'completed' ? 'Completed' : c.is_wildcard ? 'Wildcard' : 'Active'}
                        </span>
                        <span className="font-mono text-[10px] text-on-surface-muted uppercase">
                          {c.is_contract ? 'Contract' : 'Privateer'}
                        </span>
                      </div>
                      <h4 className="font-headline text-headline-md uppercase text-on-surface truncate m-0">
                        {c.name}
                      </h4>
                      <div className="font-mono text-mono-sm text-on-surface-variant mt-0.5">
                        {c.car_name} · {c.completed_rounds}/{c.total_rounds} rounds
                      </div>
                      <div className="font-mono text-mono-sm text-on-surface mt-1">
                        {c.user_position} · {c.points_gap}
                      </div>
                    </div>
                  </div>
                ))}
              </div>
            )}
          </section>

          {hub.year_paddock_feed?.length > 0 && (
            <section className="bg-surface-container border border-outline-variant rounded overflow-hidden">
              <div className="px-gutter-xl py-gutter-md bg-surface-container-high border-b border-outline-variant flex items-center justify-between gap-2">
                <h3 className="font-headline text-headline-md uppercase text-on-surface m-0">
                  World Paddock Standings ({prof.current_year})
                </h3>
                {onOpenWorldRacing && (
                  <button
                    type="button"
                    onClick={() => onOpenWorldRacing(prof.id)}
                    className="font-mono text-mono-sm text-primary hover:underline bg-transparent border-0 p-0 cursor-pointer uppercase"
                  >
                    Full World Racing →
                  </button>
                )}
              </div>
              <ul className="divide-y divide-outline-variant m-0 p-0 list-none max-h-[300px] overflow-y-auto telemetry-scroll">
                {hub.year_paddock_feed.map((s) => (
                  <li key={s.series_id} className="px-gutter-xl py-gutter-sm flex items-center justify-between gap-2">
                    <div className="min-w-0">
                      <div className="text-body-md text-on-surface truncate">{s.series_name}</div>
                      <div className="font-mono text-[11px] text-on-surface-muted">
                        Class {s.license_tier} · {s.rounds_completed} rnds
                      </div>
                    </div>
                    <div className="text-right shrink-0">
                      <div className="text-body-sm text-on-surface">{s.leader_name}</div>
                      <div className="font-mono text-[11px] text-on-surface-variant tabular-nums">
                        {s.points} pts · {s.wins}W
                      </div>
                    </div>
                  </li>
                ))}
              </ul>
            </section>
          )}
        </div>
      )}

      {/* TAB: CAREER BIO & TOP RIVALS */}
      {tab === 'bio' && (
        <div className="space-y-4">
          <div className="panel space-y-3">
            <h3 className="text-xl font-bold m-0">Top Career Rivals (Head-to-Head)</h3>
            {!(hub.top_rivals && hub.top_rivals.length > 0) ? (
              <p className="text-sm text-[var(--muted)] m-0">
                Complete races against World Pool drivers to build multi-season rivalries.
              </p>
            ) : (
              <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-3">
                {hub.top_rivals.map((rv) => (
                  <div key={rv.driver_name} className="panel bg-[var(--panel2)] space-y-1.5">
                    <div className="flex items-center justify-between gap-2">
                      <span className="font-bold text-sm">{rv.driver_name}</span>
                      <span className="mono text-xs text-[var(--muted)]">
                        {rv.races_together} race{rv.races_together === 1 ? '' : 's'}
                      </span>
                    </div>
                    <div className="mono text-xs flex items-center justify-between">
                      <span className="text-[var(--green)] font-semibold">
                        You ahead: {rv.player_ahead}
                      </span>
                      <span className="text-[var(--red)] font-semibold">
                        Rival ahead: {rv.rival_ahead}
                      </span>
                    </div>
                  </div>
                ))}
              </div>
            )}
          </div>

          <div className="panel space-y-3">
            <h3 className="text-xl font-bold m-0">Year-by-Year Career Biography</h3>
            {!(hub.career_biography && hub.career_biography.length > 0) ? (
              <p className="text-sm text-[var(--muted)] m-0">
                Your season-by-season career table will populate here as you enter championships.
              </p>
            ) : (
              <div className="overflow-x-auto">
                <table className="standings">
                  <thead>
                    <tr>
                      <th>Year</th>
                      <th>Class</th>
                      <th>Championship</th>
                      <th>Car</th>
                      <th>Team / Drive</th>
                      <th className="num">Finish</th>
                      <th className="num">Wins</th>
                      <th className="num">Podiums</th>
                      <th className="num">Pts</th>
                    </tr>
                  </thead>
                  <tbody>
                    {hub.career_biography.map((row) => (
                      <tr
                        key={row.championship_id}
                        className="cursor-pointer"
                        onClick={() => onOpenChampionship(row.championship_id)}
                      >
                        <td className="mono font-semibold">{row.season_year}</td>
                        <td className="mono">{row.license_tier}</td>
                        <td className="font-semibold">{row.championship_name}</td>
                        <td className="text-xs text-[var(--muted)]">{row.car_name}</td>
                        <td className="text-xs text-[var(--muted)]">
                          {row.drive_label}
                          {row.teammate_name ? ` (TM: ${row.teammate_name})` : ''}
                        </td>
                        <td className="num mono font-bold">
                          {row.position ? `P${row.position}` : '—'}
                          {row.position === 1 && row.status === 'completed' ? ' 🏆' : ''}
                        </td>
                        <td className="num mono">{row.wins}</td>
                        <td className="num mono">{row.podiums}</td>
                        <td className="num mono font-semibold">{row.points}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </div>
        </div>
      )}

      {/* TAB 1: GARAGE & DEALERSHIP */}
      {tab === 'garage' && (
        <div className="space-y-5">
          {/* Player Garage */}
          <div className="panel space-y-3">
            <h3 className="text-xl font-bold m-0">Your Career Garage</h3>
            <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-3">
              {hub.garage.map((g) => (
                <div key={g.id} className="panel bg-[var(--panel2)] flex flex-col gap-2.5">
                  <CarGraphic
                    carId={g.car_id}
                    carName={g.car_name}
                    discipline={g.discipline}
                    fullWidth
                  />
                  <div className="flex items-start justify-between gap-2">
                    <div>
                      <h4 className="cond text-lg font-bold m-0 leading-tight">
                        {g.car_name}
                      </h4>
                      <div className="mono text-xs text-[var(--muted)] mt-0.5">
                        Class {g.license_tier} · {g.acquisition_type} · {g.raced_count} career race
                        {g.raced_count === 1 ? '' : 's'}
                      </div>
                    </div>
                    <span className={`tag shrink-0 ${g.is_evaluated ? 'done' : 'next'}`}>
                      {g.is_evaluated ? 'Cleared' : 'Needs 50% Test'}
                    </span>
                  </div>
                  <div className="mono text-xs text-[var(--muted)]">
                    AI Pace Rating:{' '}
                    <b>
                      {g.live_skill_rating !== null
                        ? `${Number(g.live_skill_rating).toFixed(1)}%`
                        : g.eval_rating !== null
                        ? `${Number(g.eval_rating).toFixed(1)}%`
                        : 'Not tested yet'}
                    </b>
                  </div>
                  <div className="flex gap-2 mt-auto pt-1 flex-wrap">
                    {!g.is_evaluated ? (
                      <>
                        <button
                          type="button"
                          className="btn small flex-1"
                          disabled={busy}
                          onClick={async () => {
                            setBusy(true)
                            setError('')
                            try {
                              const res = await api.scheduleEvalTest(prof.id, { car_id: g.car_id })
                              setNotice(`Scheduled mid-week Eval Test for ${g.car_name} on ${res.scheduled_date}.`)
                              await loadHub(prof.id)
                              setCalendarRefreshToken((n) => n + 1)
                              setTab('calendar')
                            } catch (err) {
                              setError(err.message)
                            } finally {
                              setBusy(false)
                            }
                          }}
                        >
                          Schedule Eval Test
                        </button>
                        <button
                          type="button"
                          className="btn ghost small"
                          onClick={() => onStartCareerTesting(prof.id, g.car_id)}
                        >
                          Run Now →
                        </button>
                      </>
                    ) : (() => {
                      const activeForCar = (hub.current_year_championships || []).find(
                        (c) => Number(c.car_id) === Number(g.car_id) && c.status !== 'completed'
                      )
                      return (
                        <>
                          {activeForCar ? (
                            <button
                              type="button"
                              className="btn small flex-1"
                              onClick={() => onOpenChampionship(activeForCar.id)}
                            >
                              Continue {prof.current_year} Season →
                            </button>
                          ) : (
                            <button
                              type="button"
                              className="btn small flex-1"
                              disabled={!hub.can_start_more_this_year}
                              onClick={() =>
                                onStartCareerChampionship({
                                  careerId: prof.id,
                                  carId: g.car_id,
                                  seasonYear: prof.current_year,
                                  currentDate: prof.current_date,
                                })
                              }
                            >
                              {hub.can_start_more_this_year
                                ? `Start ${prof.current_year} Season`
                                : '2/2 Seasons Full'}
                            </button>
                          )}
                          <button
                            type="button"
                            className="btn ghost small"
                            onClick={() => onStartCareerTesting(prof.id, g.car_id)}
                          >
                            Test
                          </button>
                        </>
                      )
                    })()}
                    {g.resale_value != null && (
                      <button
                        type="button"
                        className="btn ghost small text-[var(--muted)]"
                        disabled={busy}
                        onClick={() => handleSellCar(g)}
                        title="Sell car for 70% resale value"
                      >
                        Sell ({fmtMoney(g.resale_value)})
                      </button>
                    )}
                  </div>
                </div>
              ))}
            </div>
          </div>

          {/* Cross-Discipline Dealership */}
          <div className="panel space-y-3">
            <div className="flex items-center justify-between gap-2 flex-wrap">
              <div>
                <h3 className="text-xl font-bold m-0">Dealership (Real-World USD · Any Discipline)</h3>
                <p className="text-xs text-[var(--muted)] m-0">
                  Buy customer cars across any discipline at real-world USD prices (70% resale value in your Garage). Factory Works &amp; Class B/A cars are Contract Offer Only.
                </p>
              </div>
              <div className="flex items-center gap-2 flex-wrap">
                <select
                  className="px-2.5 py-1.5 rounded-lg border border-[var(--line)] bg-[var(--panel)] text-sm text-[var(--ink)]"
                  value={dealerDisc}
                  onChange={(e) => setDealerDisc(e.target.value)}
                >
                  <option value="all">All Disciplines</option>
                  {DISCIPLINE_OPTS.map((d) => (
                    <option key={d.key} value={d.key}>
                      {d.label}
                    </option>
                  ))}
                </select>
                <select
                  className="px-2.5 py-1.5 rounded-lg border border-[var(--line)] bg-[var(--panel)] text-sm text-[var(--ink)]"
                  value={dealerTier}
                  onChange={(e) => setDealerTier(e.target.value)}
                >
                  <option value="all">All Tiers</option>
                  <option value="R">Rookie ($10,000)</option>
                  <option value="D">Class D ($25,000)</option>
                  <option value="C">Class C ($65,000)</option>
                  <option value="B">Class B (Contract)</option>
                  <option value="A">Class A (Contract)</option>
                </select>
                <select
                  className="px-2.5 py-1.5 rounded-lg border border-[var(--line)] bg-[var(--panel)] text-sm text-[var(--ink)]"
                  value={dealerOwned}
                  onChange={(e) => setDealerOwned(e.target.value)}
                >
                  <option value="owned">Owned iRacing Cars</option>
                  <option value="all">All Catalog Cars</option>
                </select>
              </div>
            </div>

            <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3 max-h-[480px] overflow-y-auto pr-1">
              {dealerCars.map((car) => {
                const inGarage = garageIds.has(car.car_id)
                const isFactoryNotSold =
                  (car.price_basis || '').toLowerCase() === 'factory / not sold'
                const buyPrice = car.effective_buy_price ?? car.career_price
                const isContractOnly =
                  isFactoryNotSold || buyPrice === null || buyPrice === undefined
                const canAfford =
                  !isContractOnly && Number(prof.money_balance) >= Number(buyPrice)
                return (
                  <div key={car.car_id} className="panel bg-[var(--panel2)] flex flex-col gap-2">
                    <CarGraphic
                      carId={car.car_id}
                      carName={car.car_name}
                      discipline={car.discipline}
                      fullWidth
                    />
                    <div className="flex items-start justify-between gap-2">
                      <h4 className="cond text-base font-bold m-0 leading-tight">
                        {car.car_name}
                      </h4>
                      <span
                        className={`mono text-[11px] font-bold px-1.5 py-0.5 rounded shrink-0 ${
                          TIER_COLORS[car.license_tier] || 'bg-slate-600 text-white'
                        }`}
                      >
                        {car.license_tier}
                      </span>
                    </div>
                    <div className="mono text-xs text-[var(--muted)]">
                      {isFactoryNotSold
                        ? 'Factory Works / Contract Only'
                        : isContractOnly
                        ? 'Contract Offer Only'
                        : `${fmtMoney(buyPrice)}`}
                    </div>
                    {(car.era_years || car.price_basis) && (
                      <div className="mono text-[11px] text-[var(--faint)] leading-snug">
                        {car.era_years || ''}
                        {car.era_years && car.price_basis ? ' · ' : ''}
                        {car.price_basis || ''}
                      </div>
                    )}
                    {car.real_world_series?.length > 0 && (
                      <div className="text-[11px] text-[var(--muted)] line-clamp-2 leading-snug">
                        {car.real_world_series.slice(0, 2).join(' · ')}
                      </div>
                    )}
                    <div className="mt-auto pt-1">
                      {inGarage ? (
                        <span className="tag done">In Garage</span>
                      ) : isFactoryNotSold ? (
                        <span className="tag todo">Factory Works / Contract Only</span>
                      ) : isContractOnly ? (
                        <span className="tag todo">Pro Contract Only</span>
                      ) : (
                        <button
                          type="button"
                          className="btn small w-full"
                          disabled={busy || !canAfford}
                          onClick={() => handleBuyCar(car)}
                        >
                          {canAfford
                            ? `Buy · ${fmtMoney(buyPrice)}`
                            : `Need ${fmtMoney(buyPrice)}`}
                        </button>
                      )}
                    </div>
                  </div>
                )
              })}
            </div>
          </div>
        </div>
      )}

      {/* TAB: SPONSORS (Stitch Team Management & Financial Budget Layout) */}
      {tab === 'sponsors' && (
        <div className="flex flex-col gap-gutter-lg">
          {/* 3 Financial KPI Cards */}
          <section className="grid grid-cols-1 md:grid-cols-3 gap-gutter-lg items-stretch">
            <article className="bg-surface-container border border-outline-variant rounded p-gutter-lg flex flex-col justify-between gap-gutter-md">
              <div className="flex items-center justify-between">
                <span className="font-mono text-mono-sm text-on-surface-variant uppercase">TEAM BANK BALANCE</span>
                <span className="px-gutter-sm py-0.5 rounded-xs bg-success-container text-on-success-container border border-success font-mono text-mono-sm uppercase">
                  SOLVENT
                </span>
              </div>
              <div className="flex items-baseline justify-between">
                <span className="font-headline text-display-lg text-on-surface tabular-nums">
                  {fmtMoney(prof.money_balance)}
                </span>
                <span className="font-mono text-mono-sm text-on-surface-variant">
                  CLASS {prof.career_tier}
                </span>
              </div>
            </article>

            <article className="bg-surface-container border border-outline-variant rounded p-gutter-lg flex flex-col justify-between gap-gutter-md">
              <div className="flex items-center justify-between">
                <span className="font-mono text-mono-sm text-on-surface-variant uppercase">SPONSOR BASE INCOME</span>
                <span className="material-symbols-outlined text-[18px] text-success" aria-hidden="true">
                  trending_up
                </span>
              </div>
              <div className="flex items-baseline justify-between">
                <span className="font-headline text-display-lg text-success tabular-nums">
                  +{fmtMoney(activeSponsors.reduce((s, sp) => s + Number(sp.retainer_per_race || 0), 0))}
                </span>
                <span className="font-mono text-mono-sm text-on-surface-variant">PER RACE</span>
              </div>
            </article>

            <article className="bg-surface-container border border-outline-variant rounded p-gutter-lg flex flex-col justify-between gap-gutter-md">
              <div className="flex items-center justify-between">
                <span className="font-mono text-mono-sm text-on-surface-variant uppercase">AI PACE VALUATION</span>
                <span className="font-mono text-mono-sm text-success uppercase">SCOUTED</span>
              </div>
              <div className="flex items-baseline justify-between">
                <span className="font-headline text-display-lg text-on-surface tabular-nums">
                  {hub.driver_ai_pace_avg != null ? `${Number(hub.driver_ai_pace_avg).toFixed(1)}%` : '—'}
                </span>
                <span className="font-mono text-mono-sm text-on-surface-variant">SKILLDATA AVG</span>
              </div>
            </article>
          </section>

          <section className="grid grid-cols-1 lg:grid-cols-12 gap-gutter-lg items-start">
            {/* Left (6/12): Active Sponsor Contracts */}
            <div className="lg:col-span-6 bg-surface-container border border-outline-variant rounded overflow-hidden flex flex-col">
              <div className="px-gutter-xl py-gutter-md bg-surface-container-high border-b border-outline-variant flex items-center justify-between">
                <div className="flex items-center gap-gutter-sm">
                  <span className="w-1 h-4 bg-primary rounded-xs" aria-hidden="true" />
                  <h3 className="font-headline text-headline-md uppercase text-on-surface m-0">
                    Active Sponsor Contracts ({activeSponsors.length} / {hub.max_active_sponsors || 2})
                  </h3>
                </div>
              </div>
              <div className="p-gutter-xl flex flex-col gap-gutter-md">
                {activeSponsors.length === 0 ? (
                  <div className="text-body-md text-on-surface-variant">No active sponsors yet.</div>
                ) : (
                  activeSponsors.map((sp) => (
                    <div
                      key={sp.id}
                      className="p-gutter-lg rounded-sm bg-surface-container-high border border-outline-variant flex flex-col gap-gutter-sm"
                    >
                      <div className="flex items-center justify-between gap-2">
                        <span className="font-headline text-headline-md uppercase text-on-surface">
                          {sp.sponsor_name}
                        </span>
                        <span className="font-mono text-mono-md text-success tabular-nums">
                          +{fmtMoney(sp.retainer_per_race)} / RD
                        </span>
                      </div>
                      <p className="text-body-sm text-on-surface-variant m-0">
                        {sp.objective_bonus > 0
                          ? `Bonus Objective: ${sp.objective_label} (+${fmtMoney(sp.objective_bonus)})`
                          : sp.sponsor_type === 'family'
                            ? 'Day-1 Family Backer · Guaranteed per-race stipend'
                            : 'Active Commercial Sponsor'}
                      </p>
                      <div className="flex items-center justify-between pt-gutter-xs border-t border-outline-variant">
                        <span className="font-mono text-mono-sm text-on-surface-variant uppercase">
                          {sp.sponsor_type === 'family' ? 'DAY-1 BACKER' : 'COMMERCIAL'}
                        </span>
                        <span className="font-mono text-mono-sm text-success uppercase">ACTIVE</span>
                      </div>
                    </div>
                  ))
                )}
              </div>
            </div>

            {/* Right (6/12): Commercial Sponsor Offers & Recent Ledger */}
            <div className="lg:col-span-6 flex flex-col gap-gutter-lg">
              <div className="bg-surface-container border border-outline-variant rounded overflow-hidden">
                <div className="px-gutter-xl py-gutter-md bg-surface-container-high border-b border-outline-variant flex items-center justify-between">
                  <h3 className="font-headline text-headline-md uppercase text-on-surface m-0">
                    Commercial Sponsor Offers
                  </h3>
                  <span className="font-mono text-mono-sm text-on-surface-variant">CLASS C+</span>
                </div>
                <div className="p-gutter-xl flex flex-col gap-gutter-md">
                  {sponsorOffers.length === 0 ? (
                    <p className="text-body-sm text-on-surface-variant m-0">
                      Commercial sponsors unlock once you reach <b>License Class C</b> and scale directly with your <b>AI Pace Rating</b> and career podiums.
                    </p>
                  ) : (
                    sponsorOffers.map((sp) => (
                      <div
                        key={sp.id}
                        className="p-gutter-lg rounded-sm bg-surface-container-high border border-outline-variant flex flex-col gap-gutter-sm"
                      >
                        <div className="flex items-center justify-between">
                          <span className="font-headline text-headline-md uppercase text-on-surface">
                            {sp.sponsor_name}
                          </span>
                          <span className="font-mono text-mono-sm text-success tabular-nums">
                            +{fmtMoney(sp.retainer_per_race)} / RD
                          </span>
                        </div>
                        <div className="font-mono text-mono-sm text-on-surface-variant">
                          Signing: +{fmtMoney(sp.signing_bonus)} · Bonus ({sp.objective_label}): +{fmtMoney(sp.objective_bonus)}
                        </div>
                        <div className="flex gap-gutter-sm pt-gutter-xs">
                          <button
                            type="button"
                            disabled={busy}
                            onClick={() => handleSignSponsor(sp)}
                            className="flex-1 py-gutter-xs px-gutter-md rounded-sm bg-primary text-on-primary hover:bg-primary-hover font-headline text-label-sm uppercase cursor-pointer disabled:opacity-40"
                          >
                            Sign Sponsor
                          </button>
                          <button
                            type="button"
                            disabled={busy}
                            onClick={() => handleDeclineSponsor(sp.id)}
                            className="py-gutter-xs px-gutter-md rounded-sm bg-surface text-on-surface-variant border border-outline-variant hover:text-on-surface font-body text-body-sm cursor-pointer disabled:opacity-40"
                          >
                            Decline
                          </button>
                        </div>
                      </div>
                    ))
                  )}
                </div>
              </div>

              <div className="bg-surface-container border border-outline-variant rounded overflow-hidden">
                <div className="px-gutter-xl py-gutter-md bg-surface-container-high border-b border-outline-variant flex items-center justify-between">
                  <h3 className="font-headline text-headline-md uppercase text-on-surface m-0">
                    Recent Financial Ledger
                  </h3>
                  <button
                    type="button"
                    onClick={() => setTab('ledger')}
                    className="font-mono text-mono-sm text-primary hover:underline bg-transparent border-0 p-0 cursor-pointer uppercase"
                  >
                    Full Ledger →
                  </button>
                </div>
                <ul className="divide-y divide-outline-variant m-0 p-0 list-none">
                  {(hub.transactions || []).slice(0, 5).map((tx) => {
                    const amt = Number(tx.amount || 0)
                    return (
                      <li key={tx.id} className="px-gutter-xl py-gutter-sm flex items-center justify-between gap-gutter-md">
                        <span className="text-body-md text-on-surface truncate">{tx.description}</span>
                        <span
                          className={`font-mono text-mono-md tabular-nums shrink-0 ${
                            amt >= 0 ? 'text-success' : 'text-warning'
                          }`}
                        >
                          {amt >= 0 ? `+${fmtMoney(amt)}` : `-${fmtMoney(Math.abs(amt))}`}
                        </span>
                      </li>
                    )
                  })}
                </ul>
              </div>
            </div>
          </section>
        </div>
      )}

      {/* TAB 2: CONTRACT OFFERS INBOX */}
      {tab === 'offers' && (
        <div className="space-y-4">
          {/* Crown Jewel Guest Drive Invitationals */}
          {pendingCrownJewels.length > 0 && (
            <section className="bg-surface-container border border-amber-400/70 rounded overflow-hidden">
              <div className="px-gutter-xl py-gutter-md bg-amber-500/15 border-b border-amber-400/40 flex items-center justify-between gap-gutter-md flex-wrap">
                <div className="flex items-center gap-gutter-sm">
                  <span className="text-lg" aria-hidden="true">👑</span>
                  <h3 className="font-headline text-headline-md uppercase text-on-surface m-0">
                    Crown Jewel Guest Drive Invitationals ({pendingCrownJewels.length})
                  </h3>
                </div>
                <span className="font-mono text-mono-sm text-amber-300 uppercase">
                  Team-Supplied Loaned Car · $0 Entry Fee · Pre-Event Test Included
                </span>
              </div>
              <div className="p-gutter-xl grid grid-cols-1 md:grid-cols-2 gap-gutter-lg">
                {pendingCrownJewels.map((cj) => (
                  <article
                    key={cj.id}
                    className="p-gutter-lg rounded-sm bg-surface-container-high border border-amber-400/40 flex flex-col gap-gutter-md"
                  >
                    <div className="flex items-start justify-between gap-2">
                      <div>
                        <div className="flex items-center gap-gutter-xs flex-wrap mb-1">
                          <span className="px-1.5 py-0.5 rounded-xs bg-amber-500/20 text-amber-300 border border-amber-400/60 font-mono text-[10px] uppercase font-bold">
                            CROWN JEWEL
                          </span>
                          <span className="font-mono text-mono-sm text-on-surface-variant tabular-nums">
                            {cj.event_date || cj.season_year}
                          </span>
                        </div>
                        <h4 className="font-headline text-headline-lg uppercase text-on-surface m-0">
                          {cj.crown_jewel_name || cj.team_name}
                        </h4>
                        <div className="text-body-sm text-on-surface-variant mt-0.5">
                          {cj.team_name} · {cj.venue_name || 'Marquee Circuit'}
                        </div>
                      </div>
                    </div>

                    <div className="p-gutter-sm rounded-xs bg-surface border border-outline-variant flex items-center justify-between gap-2">
                      <div>
                        <div className="font-mono text-[10px] uppercase text-on-surface-muted">
                          Team-Supplied Loaned Car
                        </div>
                        <div className="font-body text-body-md text-on-surface font-semibold">
                          {cj.car_name}
                        </div>
                      </div>
                      <span className="px-gutter-sm py-0.5 rounded-xs bg-success-container text-on-success-container border border-success font-mono text-[10px] uppercase">
                        $0 Entry Fee
                      </span>
                    </div>

                    <div className="grid grid-cols-3 gap-gutter-xs text-center">
                      <div className="p-gutter-sm rounded-xs bg-surface border border-outline-variant">
                        <div className="font-mono text-[9px] uppercase text-on-surface-muted">Appearance</div>
                        <div className="font-mono text-mono-sm text-success font-bold tabular-nums">
                          +{fmtMoney(cj.retainer_per_race)}
                        </div>
                      </div>
                      <div className="p-gutter-sm rounded-xs bg-surface border border-outline-variant">
                        <div className="font-mono text-[9px] uppercase text-on-surface-muted">Podium</div>
                        <div className="font-mono text-mono-sm text-on-surface font-bold tabular-nums">
                          +{fmtMoney(cj.podium_bonus)}
                        </div>
                      </div>
                      <div className="p-gutter-sm rounded-xs bg-surface border border-outline-variant">
                        <div className="font-mono text-[9px] uppercase text-on-surface-muted">Victory</div>
                        <div className="font-mono text-mono-sm text-amber-300 font-bold tabular-nums">
                          +{fmtMoney(cj.completion_bonus)}
                        </div>
                      </div>
                    </div>

                    <div className="flex gap-gutter-sm mt-auto">
                      <button
                        type="button"
                        disabled={busy}
                        onClick={async () => {
                          setBusy(true)
                          setError('')
                          setNotice('')
                          try {
                            const res = await api.acceptCareerOffer(prof.id, cj.id, {})
                            setNotice(
                              `Accepted ${res.event_name}! Pre-Event Test scheduled for ${res.test_date} and Marquee Weekend on ${res.event_date}.`
                            )
                            await loadHub(prof.id)
                            setCalendarRefreshToken((n) => n + 1)
                            setTab('calendar')
                          } catch (err) {
                            setError(err.message)
                          } finally {
                            setBusy(false)
                          }
                        }}
                        className="flex-1 py-gutter-sm px-gutter-md rounded-sm bg-primary text-on-primary hover:bg-primary-hover font-headline text-label-sm uppercase cursor-pointer disabled:opacity-40"
                      >
                        Accept Guest Drive
                      </button>
                      <button
                        type="button"
                        disabled={busy}
                        onClick={() => handleDeclineOffer(cj.id)}
                        className="py-gutter-sm px-gutter-md rounded-sm bg-surface text-on-surface-variant border border-outline-variant hover:text-on-surface font-body text-body-sm cursor-pointer disabled:opacity-40"
                      >
                        Decline
                      </button>
                    </div>
                  </article>
                ))}
              </div>
            </section>
          )}

          {/* Test Drive Invitations (Practice-only, 10-15 same-car AI test day) */}
          {(hub.test_invites || []).filter((i) => i.status === 'pending' || i.status === 'launched').length > 0 && (
            <div className="panel space-y-3 border-[var(--amber)]">
              <div className="flex items-center justify-between gap-2 flex-wrap">
                <h3 className="text-xl font-bold m-0">Test Drive Invitations</h3>
                <span className="mono text-xs text-[var(--muted)]">
                  120 min Practice · Unlocks formal contract on pass
                </span>
              </div>
              <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
                {(hub.test_invites || [])
                  .filter((i) => i.status === 'pending' || i.status === 'launched')
                  .map((inv) => (
                    <div key={inv.id} className="panel bg-[var(--panel2)] space-y-2">
                      <div className="flex items-start justify-between gap-2">
                        <div>
                          <div className="flex items-center gap-1.5 flex-wrap">
                            <h4 className="cond text-lg font-bold m-0">{inv.team_name}</h4>
                            {inv.is_cross_discipline ? (
                              <span className="tag next">Cross-Discipline</span>
                            ) : null}
                          </div>
                          <div className="mono text-xs text-[var(--muted)]">
                            {inv.car_name} · {inv.track_name}
                          </div>
                        </div>
                        <span className="tag todo shrink-0">Class {inv.target_tier}</span>
                      </div>
                      <div className="mono text-xs text-[var(--muted)]">
                        Target Pace: <b className="text-[var(--ink)]">{inv.target_rating}%</b> · 120 min Practice · AI Pace: Calibrating
                      </div>
                      <div className="flex gap-2 pt-1">
                        <button
                          type="button"
                          className="btn small"
                          disabled={busy}
                          onClick={() => handleLaunchTestInvite(inv)}
                        >
                          {inv.status === 'launched' ? 'Re-write Test Session' : 'Launch Test Drive →'}
                        </button>
                        {inv.status === 'launched' && (
                          <button
                            type="button"
                            className="btn ghost small"
                            disabled={busy}
                            onClick={() => handleSyncTestInvite(inv)}
                          >
                            Sync Test Result
                          </button>
                        )}
                      </div>
                    </div>
                  ))}
              </div>
            </div>
          )}

          {/* Goodwood Revival & BOSS GP Historic Invitations */}
          {pendingHistoricInvites.length > 0 && (
            <div className="panel space-y-3 border-amber-500/60">
              <div className="flex items-center justify-between gap-2 flex-wrap">
                <div>
                  <h3 className="text-xl font-bold m-0">Historic Revival &amp; BOSS GP Invitations</h3>
                  <p className="text-xs text-[var(--muted)] m-0">
                    Collector guest drives on 1967–early 70s classic circuits (Thruxton, Monza w/o Chicanes, Watkins Glen Classic, Oulton w/o Chicanes) · $0 car purchase &amp; $0 entry.
                  </p>
                </div>
                <span className="tag next">Guest Collector Entry</span>
              </div>
              <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
                {pendingHistoricInvites.map((o) => (
                  <div key={o.id} className="panel bg-[var(--panel2)] space-y-3">
                    <div className="flex items-start justify-between gap-2">
                      <div>
                        <span className="mono text-[11px] font-bold px-2 py-0.5 rounded bg-amber-600 text-white">
                          HISTORIC REVIVAL INVITE
                        </span>
                        <h4 className="cond text-2xl font-bold m-0 mt-1">
                          {o.series_name || o.car_name}
                        </h4>
                        <div className="mono text-xs text-[var(--muted)]">
                          Entrant: <b className="text-[var(--ink)]">{o.team_name}</b> · {o.car_name}
                          {o.teammate_name ? ` · Teammate: ${o.teammate_name}` : ''}
                        </div>
                        {o.round_preview && (
                          <div className="mono text-[11px] text-[var(--muted)] mt-1">
                            {o.total_rounds || 7} rounds: {o.round_preview}…
                          </div>
                        )}
                      </div>
                    </div>
                    <CarGraphic
                      carId={o.car_id}
                      carName={o.car_name}
                      discipline={o.discipline}
                      fullWidth
                    />
                    <div className="grid grid-cols-3 gap-2 text-xs bg-[var(--panel)] p-2.5 rounded-lg">
                      <div>
                        <div className="mono text-[10px] uppercase text-[var(--faint)]">Appearance</div>
                        <b>{fmtMoney(o.retainer_per_race)}/race</b>
                      </div>
                      <div>
                        <div className="mono text-[10px] uppercase text-[var(--faint)]">Podium</div>
                        <b>+{fmtMoney(o.podium_bonus)}</b>
                      </div>
                      <div>
                        <div className="mono text-[10px] uppercase text-[var(--faint)]">Trophy Bonus</div>
                        <b>{fmtMoney(o.completion_bonus)}</b>
                      </div>
                    </div>
                    <div className="flex gap-2">
                      <button
                        type="button"
                        className="btn small flex-1"
                        disabled={busy || !hub.can_start_more_this_year}
                        onClick={() => openAcceptModal(o)}
                      >
                        {hub.can_start_more_this_year
                          ? 'Accept Guest Drive →'
                          : `${hub.max_championships_per_year || 3}/${hub.max_championships_per_year || 3} Seasons Full`}
                      </button>
                      <button
                        type="button"
                        className="btn ghost small"
                        disabled={busy}
                        onClick={() => handleDeclineOffer(o.id)}
                      >
                        Decline
                      </button>
                    </div>
                  </div>
                ))}
              </div>
            </div>
          )}

          {pendingContracts.length === 0 ? (
            <div className="panel space-y-3">
              <h3 className="text-xl font-bold m-0">No Pending Contract Offers</h3>
              <p className="text-sm text-[var(--muted)] m-0">
                Teams scout your <b>AI Pace Rating</b> average strictly across cars you have raced in the class immediately below:
              </p>
              <div className="grid grid-cols-1 md:grid-cols-3 gap-3">
                {['C', 'B', 'A'].map((t) => {
                  const info = scouting?.tiers?.[t]
                  if (!info) return null
                  return (
                    <div key={t} className="panel bg-[var(--panel2)] space-y-1">
                      <div className="flex items-center justify-between">
                        <b className="cond text-base">{info.label}</b>
                        <span className={`tag ${info.unlocked ? 'done' : 'todo'}`}>
                          {info.unlocked ? 'Unlocked' : 'Locked'}
                        </span>
                      </div>
                      <div className="mono text-xs text-[var(--muted)]">
                        Class {info.prev_tier} Avg:{' '}
                        <b>
                          {info.tier_average !== null
                            ? `${info.tier_average.toFixed(1)}%`
                            : '—'}
                        </b>{' '}
                        / {info.required_average.toFixed(1)}%
                      </div>
                      <div className="mono text-xs text-[var(--muted)]">
                        Class {info.prev_tier} Seasons: <b>{info.completed_seasons_in_prev} / 1</b>
                      </div>
                    </div>
                  )
                })}
              </div>
            </div>
          ) : (
            <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
              {pendingContracts.map((o) => (
                <div key={o.id} className="panel space-y-3">
                  <div className="flex items-start justify-between gap-2">
                    <div>
                      <span
                        className={`mono text-[11px] font-bold px-2 py-0.5 rounded ${
                          TIER_COLORS[o.target_tier] || 'bg-slate-600 text-white'
                        }`}
                      >
                        CLASS {o.target_tier} CONTRACT
                      </span>
                      <h4 className="cond text-2xl font-bold m-0 mt-1">{o.team_name}</h4>
                      <div className="mono text-xs text-[var(--muted)]">
                        {o.car_name} · {o.template_name}
                        {o.teammate_name ? ` · Teammate: ${o.teammate_name}` : ''}
                      </div>
                    </div>
                  </div>
                  <CarGraphic
                    carId={o.car_id}
                    carName={o.car_name}
                    discipline={o.discipline}
                    fullWidth
                  />
                  <div className="grid grid-cols-3 gap-2 text-xs bg-[var(--panel2)] p-2.5 rounded-lg">
                    <div>
                      <div className="mono text-[10px] uppercase text-[var(--faint)]">Retainer</div>
                      <b>{fmtMoney(o.retainer_per_race)}/race</b>
                    </div>
                    <div>
                      <div className="mono text-[10px] uppercase text-[var(--faint)]">Podium</div>
                      <b>+{fmtMoney(o.podium_bonus)}</b>
                    </div>
                    <div>
                      <div className="mono text-[10px] uppercase text-[var(--faint)]">Target</div>
                      <b>Top {o.season_target_pos}</b>
                    </div>
                  </div>
                  <div className="flex gap-2">
                    <button
                      type="button"
                      className="btn small flex-1"
                      disabled={busy || !hub.can_start_more_this_year}
                      onClick={() => openAcceptModal(o)}
                    >
                      {hub.can_start_more_this_year
                        ? 'Accept Contract'
                        : '2/2 Seasons Full'}
                    </button>
                    <button
                      type="button"
                      className="btn ghost small"
                      disabled={busy}
                      onClick={() => handleDeclineOffer(o.id)}
                    >
                      Decline
                    </button>
                  </div>
                </div>
              ))}
            </div>
          )}
        </div>
      )}

      {/* TAB 3: LEDGER */}
      {tab === 'ledger' && (
        <div className="panel">
          <h3 className="text-xl font-bold mb-3">Financial Ledger</h3>
          {hub.transactions.length === 0 ? (
            <div className="text-sm text-[var(--muted)]">No transactions yet.</div>
          ) : (
            <div className="overflow-x-auto">
              <table className="results">
                <thead>
                  <tr>
                    <th>Year</th>
                    <th>Description</th>
                    <th className="num">Amount</th>
                  </tr>
                </thead>
                <tbody>
                  {hub.transactions.map((tx) => (
                    <tr key={tx.id}>
                      <td className="mono">{tx.season_year}</td>
                      <td>{tx.reason}</td>
                      <td
                        className={`num mono font-bold ${
                          tx.amount > 0
                            ? 'text-[var(--green)]'
                            : tx.amount < 0
                            ? 'text-[var(--red)]'
                            : 'text-[var(--muted)]'
                        }`}
                      >
                        {tx.amount > 0 ? '+' : ''}
                        {fmtMoney(tx.amount)}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>
      )}

      {/* Career History (Past Years) */}
      {hub.history_by_year?.length > 0 && (
        <div className="panel space-y-3">
          <h3 className="text-xl font-bold m-0">Career History</h3>
          {hub.history_by_year.map((grp) => (
            <div key={grp.year} className="space-y-1.5">
              <div className="mono text-xs font-bold text-[var(--muted)]">
                {grp.year} Season
              </div>
              <div className="grid grid-cols-1 md:grid-cols-2 gap-2">
                {grp.championships.map((c) => (
                  <div
                    key={c.id}
                    className="p-2.5 rounded-lg border border-[var(--line)] bg-[var(--panel2)] flex items-center justify-between cursor-pointer hover:border-[var(--red)]"
                    onClick={() => onOpenChampionship(c.id)}
                  >
                    <div>
                      <b className="text-sm">{c.name}</b>
                      <div className="mono text-xs text-[var(--muted)]">
                        {c.car_name} · {c.user_position}
                      </div>
                    </div>
                    <span className="tag done">View →</span>
                  </div>
                ))}
              </div>
            </div>
          ))}
        </div>
      )}

      {/* Accept Contract Modal (Pick Trading Paints Roster) */}
      {acceptingOffer && (
        <div className="fixed inset-0 z-50 bg-black/60 flex items-center justify-center p-4">
          <div className="panel max-w-md w-full space-y-4">
            <h3 className="text-2xl font-bold m-0">Sign with {acceptingOffer.team_name}</h3>
            <p className="text-sm text-[var(--muted)] m-0">
              Free {acceptingOffer.car_name} seat · {fmtMoney(acceptingOffer.retainer_per_race)}/race retainer · Target: Top {acceptingOffer.season_target_pos}.
            </p>
            <div className="field">
              <label>AI Roster (Optional Trading Paints Grid)</label>
              <select
                value={offerRosterKey}
                onChange={(e) => setOfferRosterKey(e.target.value)}
              >
                <option value="">
                  {acceptingOffer.offer_type === 'historic_invite'
                    ? 'Career World Pool (Contemporary Historic Grid)'
                    : 'Default Career World / Auto Grid'}
                </option>
                {offerRosters.map((r) => (
                  <option key={r.key} value={r.key}>
                    {r.name} ({r.driver_count} AI · {r.tga_count} paints)
                  </option>
                ))}
              </select>
            </div>
            <div className="flex justify-end gap-2">
              <button
                type="button"
                className="btn ghost small"
                disabled={busy}
                onClick={() => setAcceptingOffer(null)}
              >
                Cancel
              </button>
              <button
                type="button"
                className="btn small"
                disabled={busy}
                onClick={confirmAcceptOffer}
              >
                {busy ? 'Creating Season...' : 'Sign & Start Season →'}
              </button>
            </div>
          </div>
        </div>
      )}

      {/* End-of-Year Silly Season Digest Modal */}
      {digestModal && (
        <div className="fixed inset-0 z-50 bg-black/60 flex items-center justify-center p-4">
          <div className="panel max-w-2xl w-full space-y-4 max-h-[85vh] overflow-y-auto">
            <div className="flex items-center justify-between gap-2">
              <div>
                <div className="mono text-xs uppercase text-[var(--red)]">
                  End-of-Year Motorsport Digest
                </div>
                <h3 className="text-2xl font-bold m-0">
                  {digestModal.finished_year} Season Wrap &amp; {digestModal.next_year} Silly Season
                </h3>
              </div>
              <button
                type="button"
                className="btn small"
                onClick={() => setDigestModal(null)}
              >
                Continue to {digestModal.next_year} →
              </button>
            </div>

            <div className="grid grid-cols-2 gap-3 text-center">
              <div className="p-3 rounded-lg bg-[var(--panel2)] border border-[var(--line-soft)]">
                <div className="mono text-[10px] uppercase text-[var(--faint)]">Incoming Test Invites</div>
                <div className="cond text-2xl font-bold">{digestModal.incoming_test_invites}</div>
              </div>
              <div className="p-3 rounded-lg bg-[var(--panel2)] border border-[var(--line-soft)]">
                <div className="mono text-[10px] uppercase text-[var(--faint)]">Pending Contract Offers</div>
                <div className="cond text-2xl font-bold">{digestModal.incoming_contract_offers}</div>
              </div>
            </div>

            {digestModal.champions?.length > 0 && (
              <div>
                <div className="mono text-xs uppercase text-[var(--muted)] mb-1.5">
                  {digestModal.finished_year} World Champions
                </div>
                <ul className="text-xs space-y-1 m-0 pl-4">
                  {digestModal.champions.map((h, i) => (
                    <li key={i}>{h}</li>
                  ))}
                </ul>
              </div>
            )}

            {digestModal.moves?.length > 0 && (
              <div>
                <div className="mono text-xs uppercase text-[var(--muted)] mb-1.5">
                  {digestModal.next_year} Driver Moves &amp; Promotions
                </div>
                <ul className="text-xs space-y-1 m-0 pl-4">
                  {digestModal.moves.map((h, i) => (
                    <li key={i}>{h}</li>
                  ))}
                </ul>
              </div>
            )}

            {digestModal.retirements?.length > 0 && (
              <div>
                <div className="mono text-xs uppercase text-[var(--muted)] mb-1.5">
                  Notable Retirements
                </div>
                <ul className="text-xs space-y-1 m-0 pl-4">
                  {digestModal.retirements.map((h, i) => (
                    <li key={i}>{h}</li>
                  ))}
                </ul>
              </div>
            )}
          </div>
        </div>
      )}

      {/* Delete Career Confirmation Modal */}
      {showDeleteModal && (
        <div className="fixed inset-0 z-50 bg-black/60 flex items-center justify-center p-4">
          <div className="panel max-w-md w-full space-y-4">
            <h3 className="text-2xl font-bold m-0">Delete Career Profile?</h3>
            <p className="text-sm text-[var(--muted)] m-0">
              Are you sure you want to permanently delete <b>{prof.driver_name}</b> and all of its career championships, garage cars, and ledger history? Your Custom Championships and iRacing files will not be affected.
            </p>
            <div className="flex justify-end gap-2">
              <button
                type="button"
                className="btn ghost small"
                disabled={busy}
                onClick={() => setShowDeleteModal(false)}
              >
                Cancel
              </button>
              <button
                type="button"
                className="btn small bg-[var(--red)]"
                disabled={busy}
                onClick={handleDeleteProfile}
              >
                {busy ? 'Deleting...' : 'Yes, Delete Career'}
              </button>
            </div>
          </div>
        </div>
      )}
    </section>
  )
}
