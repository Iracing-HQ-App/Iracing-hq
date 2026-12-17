import React, { useEffect, useState } from 'react'
import { api } from './api.js'
import HomeView from './components/HomeView.jsx'
import CareerView from './components/CareerView.jsx'
import MarqueeView from './components/MarqueeView.jsx'
import CarGraphic from './components/CarGraphic.jsx'
import WorldRacingView from './components/WorldRacingView.jsx'
import DriverStatsView from './components/DriverStatsView.jsx'
import TestingView from './components/TestingView.jsx'
import BuilderView from './components/BuilderView.jsx'
import HubView from './components/HubView.jsx'
import WeekendView from './components/WeekendView.jsx'
import SettingsModal from './components/SettingsModal.jsx'

export default function App() {
  const [view, setView] = useState('home') // home | career | testing | builder | hub | weekend | world | driver_stats
  const [returnMode, setReturnMode] = useState('home') // home | career
  const [activeCareerId, setActiveCareerId] = useState(null)
  const [careerTestContext, setCareerTestContext] = useState(null)
  const [careerBuilderContext, setCareerBuilderContext] = useState(null)
  const [careerBannerNotice, setCareerBannerNotice] = useState('')
  const [helperOnline, setHelperOnline] = useState(false)
  const [showSettings, setShowSettings] = useState(false)
  const [championships, setChampionships] = useState([])
  const [selectedChampId, setSelectedChampId] = useState(null)
  const [selectedRoundId, setSelectedRoundId] = useState(null)
  const [theme, setTheme] = useState(() => {
    try {
      return localStorage.getItem('careerhq_theme') || 'dark'
    } catch {
      return 'dark'
    }
  })

  useEffect(() => {
    document.documentElement.dataset.theme = theme
    try {
      localStorage.setItem('careerhq_theme', theme)
    } catch {}
  }, [theme])

  const refreshChampionships = () => {
    api
      .listChampionships()
      .then((res) => setChampionships(res.championships || []))
      .catch(() => {})
  }

  useEffect(() => {
    api
      .health()
      .then(() => {
        setHelperOnline(true)
        refreshChampionships()
      })
      .catch(() => setHelperOnline(false))
  }, [])

  const isHomeNav = view === 'home'
  const isCareerNav =
    view === 'career' || view === 'world' || (returnMode === 'career' && ['hub', 'weekend'].includes(view))
  const isChampsNav =
    view === 'championships' ||
    view === 'builder' ||
    (returnMode === 'championships' && ['hub', 'weekend'].includes(view))
  const isMarqueeNav =
    view === 'marquee' || (returnMode === 'marquee' && ['hub', 'weekend'].includes(view))
  const isTestingNav = view === 'testing'
  const isStatsNav = view === 'driver_stats'

  return (
    <div className="min-h-screen flex flex-col bg-surface text-on-surface font-body antialiased">
      {/* Stitch Top Navigation Bar */}
      <header className="sticky top-0 z-30 bg-surface-container border-b border-outline-variant">
        <div className="max-w-[1440px] mx-auto px-gutter-xl h-14 flex items-center justify-between gap-gutter-lg">
          <div className="flex items-center gap-gutter-xl">
            <button
              type="button"
              onClick={() => {
                setReturnMode('home')
                setCareerTestContext(null)
                setCareerBuilderContext(null)
                setView('home')
                refreshChampionships()
              }}
              className="flex items-center gap-gutter-sm bg-transparent border-0 p-0 cursor-pointer focus-visible:outline focus-visible:outline-2 focus-visible:outline-primary rounded-xs"
            >
              <span className="w-1.5 h-6 bg-primary rounded-xs" aria-hidden="true" />
              <span className="font-headline text-headline-md uppercase tracking-wider text-on-surface">
                CAREER HQ
              </span>
            </button>

            <nav aria-label="Primary navigation" className="hidden md:flex items-center gap-gutter-xs">
              {[
                {
                  id: 'home',
                  label: 'Home',
                  active: isHomeNav,
                  onClick: () => {
                    setReturnMode('home')
                    setCareerTestContext(null)
                    setCareerBuilderContext(null)
                    setView('home')
                    refreshChampionships()
                  },
                },
                {
                  id: 'career',
                  label: 'Career',
                  active: isCareerNav,
                  onClick: () => {
                    setReturnMode('career')
                    setCareerTestContext(null)
                    setCareerBuilderContext(null)
                    setView('career')
                  },
                },
                {
                  id: 'championships',
                  label: 'Championships',
                  active: isChampsNav,
                  onClick: () => {
                    setReturnMode('championships')
                    setCareerTestContext(null)
                    setCareerBuilderContext(null)
                    setView('championships')
                    refreshChampionships()
                  },
                },
                {
                  id: 'marquee',
                  label: 'Marquee Events',
                  active: isMarqueeNav,
                  onClick: () => {
                    setReturnMode('marquee')
                    setCareerTestContext(null)
                    setCareerBuilderContext(null)
                    setView('marquee')
                  },
                },
                {
                  id: 'testing',
                  label: 'Testing',
                  active: isTestingNav,
                  onClick: () => {
                    setReturnMode('home')
                    setCareerTestContext(null)
                    setView('testing')
                  },
                },
                {
                  id: 'driver_stats',
                  label: 'Driver Stats',
                  active: isStatsNav,
                  onClick: () => setView('driver_stats'),
                },
              ].map((item) => (
                <button
                  key={item.id}
                  type="button"
                  aria-current={item.active ? 'page' : undefined}
                  onClick={item.onClick}
                  className={`px-gutter-md py-gutter-sm rounded-sm font-body text-body-md transition-colors cursor-pointer ${
                    item.active
                      ? 'bg-surface-container-high text-on-surface border border-outline font-semibold'
                      : 'text-on-surface-variant hover:text-on-surface hover:bg-surface-container-high border border-transparent'
                  }`}
                >
                  {item.label}
                </button>
              ))}
            </nav>
          </div>

          <div className="flex items-center gap-gutter-sm">
            <span
              role="status"
              className={`inline-flex items-center gap-gutter-sm px-gutter-md py-gutter-xs rounded-full border font-label text-label-sm uppercase ${
                helperOnline
                  ? 'bg-success-container text-on-success-container border-success'
                  : 'bg-warning-container text-on-warning-container border-warning'
              }`}
            >
              <span
                className={`w-2 h-2 rounded-full ${helperOnline ? 'bg-success' : 'bg-warning'}`}
                aria-hidden="true"
              />
              {helperOnline ? 'Helper Connected' : 'Helper Offline'}
            </span>

            {/* Light / Dark Pit-Wall Toggle */}
            <button
              type="button"
              onClick={() => setTheme((t) => (t === 'dark' ? 'light' : 'dark'))}
              title={`Switch to ${theme === 'dark' ? 'Light' : 'Dark'} Pit-Wall theme`}
              aria-label="Toggle Light or Dark Pit-Wall theme"
              className="inline-flex items-center gap-gutter-xs h-9 px-gutter-md rounded-sm bg-surface-container-high text-on-surface-variant border border-outline-variant hover:text-on-surface hover:bg-surface-hover transition-colors cursor-pointer font-mono text-mono-sm uppercase"
            >
              <span className="material-symbols-outlined text-[16px]" aria-hidden="true">
                {theme === 'dark' ? 'light_mode' : 'dark_mode'}
              </span>
              <span className="hidden sm:inline">{theme === 'dark' ? 'Light' : 'Dark'}</span>
            </button>

            <button
              type="button"
              aria-label="Settings"
              onClick={() => setShowSettings(true)}
              className="inline-flex items-center justify-center w-9 h-9 rounded-sm bg-surface-container-high text-on-surface-variant border border-outline-variant hover:text-on-surface hover:bg-surface-hover transition-colors cursor-pointer"
            >
              <span className="material-symbols-outlined text-[18px]" aria-hidden="true">
                settings
              </span>
            </button>
          </div>
        </div>
      </header>

      <main className="flex-1 max-w-[1440px] w-full mx-auto px-gutter-xl py-section">
        {view === 'home' && (
          <HomeView
            activeCareerId={activeCareerId}
            onOpenCareer={(cid) => {
              if (cid) setActiveCareerId(cid)
              setReturnMode('career')
              setView('career')
            }}
            onOpenWeekendDirect={(champId, roundId, source = 'home', cid = null) => {
              if (cid) setActiveCareerId(cid)
              setReturnMode(source === 'career' ? 'career' : source === 'marquee' ? 'marquee' : 'home')
              setSelectedChampId(champId)
              setSelectedRoundId(roundId)
              setView('weekend')
            }}
            onOpenChampionship={(id, source = 'championships', cid = null) => {
              if (cid) setActiveCareerId(cid)
              setReturnMode(source === 'career' ? 'career' : source === 'marquee' ? 'marquee' : 'championships')
              setSelectedChampId(id)
              setView('hub')
            }}
            onOpenMarquee={() => {
              setReturnMode('marquee')
              setView('marquee')
            }}
            onNewChampionship={() => {
              setReturnMode('championships')
              setCareerBuilderContext(null)
              setView('builder')
            }}
            onOpenDriverStats={() => {
              setReturnMode('home')
              setView('driver_stats')
            }}
          />
        )}
        {view === 'championships' && (
          <section className="flex flex-col gap-gutter-lg">
            <header className="bg-surface-container border border-outline-variant rounded p-gutter-xl flex items-center justify-between gap-gutter-md flex-wrap">
              <div>
                <div className="font-mono text-[10px] uppercase tracking-wider text-primary font-bold">
                  Custom Seasons
                </div>
                <h1 className="font-headline text-3xl md:text-4xl uppercase text-on-surface m-0 mt-1 leading-none">
                  Custom Championships
                </h1>
                <div className="font-mono text-mono-sm text-on-surface-muted mt-1">
                  {championships.length} active custom {championships.length === 1 ? 'championship' : 'championships'}
                </div>
              </div>
              <button
                type="button"
                onClick={() => {
                  setReturnMode('championships')
                  setCareerBuilderContext(null)
                  setView('builder')
                }}
                className="inline-flex items-center gap-gutter-sm px-gutter-xl py-2.5 rounded-sm bg-primary text-on-primary hover:bg-primary-hover font-headline font-bold text-label-lg uppercase cursor-pointer"
              >
                <span className="material-symbols-outlined text-[18px]" aria-hidden="true">add</span>
                <span>New Championship</span>
              </button>
            </header>

            {championships.length === 0 ? (
              <div className="bg-surface-container border border-dashed border-outline rounded p-gutter-xl text-center flex flex-col items-center gap-gutter-md">
                <div className="font-headline text-headline-md uppercase text-on-surface">
                  No Custom Championships Yet
                </div>
                <p className="text-body-sm text-on-surface-variant m-0 max-w-md">
                  Build a custom season with any car, real-world calendar template, points system, and Paint Vault roster.
                </p>
                <button
                  type="button"
                  onClick={() => {
                    setReturnMode('championships')
                    setCareerBuilderContext(null)
                    setView('builder')
                  }}
                  className="px-gutter-xl py-2 rounded-sm bg-primary text-on-primary hover:bg-primary-hover font-headline font-bold text-label-sm uppercase cursor-pointer"
                >
                  + Create First Championship
                </button>
              </div>
            ) : (
              <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-gutter-lg">
                {championships.map((c) => {
                  const total = c.total_rounds || 0
                  const done = c.completed_rounds || 0
                  const pct = total > 0 ? Math.round((done / total) * 100) : 0
                  return (
                    <article
                      key={c.id}
                      onClick={() => {
                        setReturnMode('championships')
                        setSelectedChampId(c.id)
                        setView('hub')
                      }}
                      className="bg-surface-container border border-outline-variant hover:border-primary rounded overflow-hidden cursor-pointer transition-colors flex flex-col"
                    >
                      <div className="p-gutter-lg bg-[#0f141c] text-white flex flex-col gap-gutter-sm border-b border-outline-variant">
                        <div className="flex items-center justify-between gap-2 font-mono text-[11px]">
                          <span className="px-2 py-0.5 rounded-xs bg-white/10 text-white">
                            {total > 0 ? `Round ${Math.min(done + 1, total)} of ${total}` : 'No rounds'}
                          </span>
                          <span className="text-slate-300">{c.season_year || new Date().getFullYear()}</span>
                        </div>
                        <div className="flex items-center justify-center py-1">
                          <CarGraphic carId={c.car_id} carName={c.car_name} discipline={c.discipline} compact />
                        </div>
                        <div className="h-1.5 bg-white/15 rounded-full overflow-hidden">
                          <div className="h-full bg-primary rounded-full" style={{ width: `${pct}%` }} />
                        </div>
                      </div>
                      <div className="p-gutter-lg flex flex-col gap-2 flex-1">
                        <h3 className="font-headline text-headline-md uppercase text-on-surface m-0 leading-tight">
                          {c.name}
                        </h3>
                        <div className="font-mono text-mono-sm text-on-surface-muted">{c.car_name}</div>
                        <div className="mt-auto pt-2 border-t border-outline-variant flex items-center justify-between font-mono text-[11px]">
                          <span className="text-on-surface-variant">{c.user_position || '—'} · {c.points_gap || 'Ready'}</span>
                          <span className="text-primary font-bold uppercase">Open →</span>
                        </div>
                      </div>
                    </article>
                  )
                })}
              </div>
            )}
          </section>
        )}
        {view === 'marquee' && (
          <MarqueeView
            onOpenWeekendDirect={(champId, roundId) => {
              setReturnMode('marquee')
              setSelectedChampId(champId)
              setSelectedRoundId(roundId)
              setView('weekend')
            }}
            onOpenChampionship={(id) => {
              setReturnMode('marquee')
              setSelectedChampId(id)
              setView('hub')
            }}
          />
        )}
        {view === 'career' && (
          <CareerView
            activeCareerId={activeCareerId}
            onSelectCareerId={setActiveCareerId}
            externalNotice={careerBannerNotice}
            onClearExternalNotice={() => setCareerBannerNotice('')}
            onOpenWorldRacing={(cid) => {
              setActiveCareerId(cid)
              setReturnMode('career')
              setView('world')
            }}
            onOpenChampionship={(id) => {
              setReturnMode('career')
              setSelectedChampId(id)
              setView('hub')
            }}
            onOpenWeekendDirect={(champId, roundId) => {
              setReturnMode('career')
              setSelectedChampId(champId)
              setSelectedRoundId(roundId)
              setView('weekend')
            }}
            onOpenDriverStats={() => {
              setReturnMode('career')
              setView('driver_stats')
            }}
            onStartCareerTesting={(careerId, carId) => {
              setReturnMode('career')
              setCareerTestContext({ careerId, carId })
              setView('testing')
            }}
            onStartCareerChampionship={(ctx) => {
              setReturnMode('career')
              setCareerBuilderContext(ctx)
              setView('builder')
            }}
          />
        )}
        {view === 'world' && activeCareerId && (
          <WorldRacingView
            careerId={activeCareerId}
            onBack={() => setView('career')}
          />
        )}
        {view === 'driver_stats' && (
          <DriverStatsView onBack={() => setView(returnMode || 'home')} />
        )}
        {view === 'testing' && (
          <TestingView
            careerContext={careerTestContext}
            onBack={() => {
              setCareerTestContext(null)
              setView(returnMode)
              refreshChampionships()
            }}
          />
        )}
        {view === 'builder' && (
          <BuilderView
            careerContext={careerBuilderContext}
            onCancel={() => {
              setCareerBuilderContext(null)
              setView(returnMode)
            }}
            onGoTesting={() => setView('testing')}
            onCreated={(newChampId, meta) => {
              const ctx = careerBuilderContext
              setCareerBuilderContext(null)
              refreshChampionships()
              const isFutureCareerStart =
                Boolean(meta?.isCareer && ctx?.currentDate && meta?.firstRoundDate && meta.firstRoundDate > ctx.currentDate)
              if (isFutureCareerStart) {
                setCareerBannerNotice(
                  `Entered ${meta.name} (starts ${meta.firstRoundDate}) — added to your schedule.`
                )
                setView('career')
              } else {
                setSelectedChampId(newChampId)
                setView('hub')
              }
            }}
          />
        )}
        {view === 'hub' && selectedChampId && (
          <HubView
            championshipId={selectedChampId}
            onBack={() => {
              setView(returnMode)
              refreshChampionships()
            }}
            onDeleted={() => {
              setSelectedChampId(null)
              setView(returnMode)
              refreshChampionships()
            }}
            onOpenWeekend={(roundId) => {
              setSelectedRoundId(roundId)
              setView('weekend')
            }}
          />
        )}
        {view === 'weekend' && selectedRoundId && (
          <WeekendView
            roundId={selectedRoundId}
            onBack={() => setView('hub')}
            onRoundCompleted={() => {
              refreshChampionships()
              setView('hub')
            }}
          />
        )}
      </main>

      {showSettings && (
        <SettingsModal
          onClose={() => setShowSettings(false)}
          onSaved={refreshChampionships}
          theme={theme}
          onChangeTheme={setTheme}
        />
      )}
    </div>
  )
}
