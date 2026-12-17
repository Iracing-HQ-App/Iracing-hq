import React, { useEffect, useState } from 'react'
import { api } from '../api.js'
import PaintVaultPanel from './PaintVaultPanel.jsx'

export default function SettingsModal({ onClose, onSaved, theme = 'light', onChangeTheme }) {
  const [tab, setTab] = useState('general')
  const [cfg, setCfg] = useState(null)
  const [presets, setPresets] = useState({})
  const [diag, setDiag] = useState({})
  const [cars, setCars] = useState([])
  const [tracks, setTracks] = useState([])
  const [scanMsg, setScanMsg] = useState('')
  const [saving, setSaving] = useState(false)

  const loadAll = async () => {
    const [s, c, t] = await Promise.all([
      api.getSettings(),
      api.getCars({ include_hidden: 'true' }),
      api.getTracks({ include_hidden: 'true' }),
    ])
    setCfg(s.settings)
    setPresets(s.presets || {})
    setDiag(s.diagnostics || {})
    setCars(c.cars || [])
    setTracks(t.tracks || [])
  }

  useEffect(() => {
    loadAll()
  }, [])

  const saveGeneral = async () => {
    setSaving(true)
    try {
      await api.updateSettings(cfg)
      await loadAll()
      if (onSaved) onSaved()
    } finally {
      setSaving(false)
    }
  }

  const handleScan = async () => {
    setScanMsg('Scanning iRacing install folder...')
    const res = await api.scanContent()
    setScanMsg(
      `Scan complete: ${res.installed_cars_count} cars, ${res.installed_tracks_count} tracks detected.`
    )
    await loadAll()
  }

  const handleExportBackup = async () => {
    setScanMsg('Backing up career.db...')
    try {
      const res = await api.exportDbBackup()
      setScanMsg(`Backup saved: backups/db/${res.filename}`)
    } catch (err) {
      setScanMsg(`Backup failed: ${err.message}`)
    }
  }

  const toggleCarOwned = async (car) => {
    await api.toggleCar(car.car_id, { owned_override: !car.effective_owned })
    await loadAll()
  }

  const toggleCarHidden = async (car) => {
    await api.toggleCar(car.car_id, { hidden: !car.hidden })
    await loadAll()
  }

  const toggleTrackOwned = async (trk) => {
    await api.toggleTrack(trk.track_id, { owned_override: !trk.effective_owned })
    await loadAll()
  }

  const toggleTrackHidden = async (trk) => {
    await api.toggleTrack(trk.track_id, { hidden: !trk.hidden })
    await loadAll()
  }

  if (!cfg) return null

  return (
    <div className="fixed inset-0 z-50 bg-black/75 flex items-center justify-center p-4">
      <div className="panel w-full max-w-4xl max-h-[88vh] flex flex-col overflow-hidden">
        <div className="flex items-center justify-between gap-4 pb-3 border-b border-[var(--line)]">
          <h2 className="text-2xl font-bold">Settings &amp; Owned Content</h2>
          <button type="button" className="btn ghost small" onClick={onClose}>
            Close
          </button>
        </div>

        <div className="flex gap-2 my-3 flex-wrap">
          {[
            ['general', 'Paths & AI Spread'],
            ['vault', 'Paint Vault'],
            ['cars', `Cars (${cars.length})`],
            ['tracks', `Tracks (${tracks.length})`],
          ].map(([id, label]) => (
            <button
              key={id}
              type="button"
              className={`btn small ${tab === id ? '' : 'ghost'}`}
              onClick={() => setTab(id)}
            >
              {label}
            </button>
          ))}
        </div>

        <div className="overflow-y-auto flex-1 pr-1 space-y-4">
          {tab === 'general' && (
            <div className="space-y-4">
              <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
                <div className="field">
                  <label>Documents\iRacing Folder</label>
                  <input
                    value={cfg.iracing_docs_dir || ''}
                    onChange={(e) => setCfg({ ...cfg, iracing_docs_dir: e.target.value })}
                  />
                  <span className="mono text-xs text-[var(--muted)]">
                    {diag.docs_dir_exists ? 'Found' : 'Not found'} · skilldata.ini:{' '}
                    {diag.skilldata_exists ? 'Found (read-only)' : 'Not found'}
                  </span>
                </div>
                <div className="field">
                  <label>iRacing Install Directory</label>
                  <input
                    value={cfg.iracing_install_dir || ''}
                    onChange={(e) => setCfg({ ...cfg, iracing_install_dir: e.target.value })}
                  />
                  <span className="mono text-xs text-[var(--muted)]">
                    {diag.install_dir_exists ? 'Install folder found' : 'Not found'}
                  </span>
                </div>
              </div>

              <div className="grid grid-cols-1 md:grid-cols-3 gap-3">
                <div className="field">
                  <label>AI Spread Preset</label>
                  <select
                    value={cfg.ai_preset || 'midpack'}
                    onChange={(e) => {
                      const key = e.target.value
                      const p = presets[key]
                      setCfg({
                        ...cfg,
                        ai_preset: key,
                        ai_low_offset: p ? p.low_offset : cfg.ai_low_offset,
                        ai_high_offset: p ? p.high_offset : cfg.ai_high_offset,
                      })
                    }}
                  >
                    {Object.entries(presets).map(([k, v]) => (
                      <option key={k} value={k}>
                        {v.label} ({v.low_offset}/{v.high_offset > 0 ? `+${v.high_offset}` : v.high_offset})
                      </option>
                    ))}
                  </select>
                </div>
                <div className="field">
                  <label>Low Offset</label>
                  <input
                    type="number"
                    value={cfg.ai_low_offset}
                    onChange={(e) => setCfg({ ...cfg, ai_low_offset: Number(e.target.value) })}
                  />
                </div>
                <div className="field">
                  <label>High Offset</label>
                  <input
                    type="number"
                    value={cfg.ai_high_offset}
                    onChange={(e) => setCfg({ ...cfg, ai_high_offset: Number(e.target.value) })}
                  />
                </div>
              </div>

              <div className="grid grid-cols-1 md:grid-cols-3 gap-3">
                <div className="field">
                  <label>Player Display Name</label>
                  <input
                    value={cfg.player_name || ''}
                    onChange={(e) => setCfg({ ...cfg, player_name: e.target.value })}
                  />
                </div>
                <div className="field">
                  <label>Autosync on iRacing Exit</label>
                  <select
                    value={cfg.autosync_enabled ? 'on' : 'off'}
                    onChange={(e) =>
                      setCfg({ ...cfg, autosync_enabled: e.target.value === 'on' })
                    }
                  >
                    <option value="on">Enabled (Recommended)</option>
                    <option value="off">Manual Sync Only</option>
                  </select>
                </div>
                <div className="field">
                  <label>Appearance Theme</label>
                  <select
                    value={theme}
                    onChange={(e) => onChangeTheme && onChangeTheme(e.target.value)}
                  >
                    <option value="light">Light Theme (Default)</option>
                    <option value="dark">Dark Theme</option>
                  </select>
                </div>
              </div>

              <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
                <div className="field">
                  <label>Dev Mode (Simulate Race Result)</label>
                  <select
                    value={cfg.dev_mode ? 'on' : 'off'}
                    onChange={(e) => setCfg({ ...cfg, dev_mode: e.target.value === 'on' })}
                  >
                    <option value="off">Off (Default — Live iRacing Only)</option>
                    <option value="on">On — Show Dev Simulate Button on Weekend Screen</option>
                  </select>
                </div>
                <div className="field">
                  <label>Contract Targets (Experimental)</label>
                  <select
                    value={cfg.enable_contract_targets ? 'on' : 'off'}
                    onChange={(e) =>
                      setCfg({ ...cfg, enable_contract_targets: e.target.value === 'on' })
                    }
                  >
                    <option value="off">Off (Default)</option>
                    <option value="on">On — Bonus for Meeting Team Targets</option>
                  </select>
                </div>
              </div>

              <div className="flex items-center gap-3 flex-wrap pt-2">
                <button
                  type="button"
                  className="btn small"
                  onClick={saveGeneral}
                  disabled={saving}
                >
                  {saving ? 'Saving...' : 'Save Settings'}
                </button>
                <button type="button" className="btn ghost small" onClick={handleScan}>
                  Re-scan Installed Content
                </button>
                <button type="button" className="btn ghost small" onClick={handleExportBackup}>
                  Export Career Backup
                </button>
                {scanMsg && <span className="mono text-xs text-[var(--green)]">{scanMsg}</span>}
              </div>
            </div>
          )}

          {tab === 'vault' && <PaintVaultPanel />}

          {tab === 'cars' && (
            <div>
              <div className="flex items-center justify-between mb-2">
                <span className="text-sm text-[var(--muted)]">
                  Auto-detected from \cars. Toggle Owned or Hidden manually.
                </span>
                <button type="button" className="btn ghost small" onClick={handleScan}>
                  Scan \cars
                </button>
              </div>
              <table className="results">
                <thead>
                  <tr>
                    <th>Car</th>
                    <th>Discipline</th>
                    <th>Rain</th>
                    <th>Owned</th>
                    <th>Hidden</th>
                  </tr>
                </thead>
                <tbody>
                  {cars.map((c) => (
                    <tr key={c.car_id}>
                      <td>
                        <b>{c.car_name}</b>
                        <div className="mono text-xs text-[var(--faint)]">{c.car_path}</div>
                      </td>
                      <td>{c.discipline}</td>
                      <td className="mono text-xs">{c.is_rain_enabled ? 'Yes' : 'Dry'}</td>
                      <td>
                        <button
                          type="button"
                          className={`tag ${c.effective_owned ? 'done' : 'todo'}`}
                          onClick={() => toggleCarOwned(c)}
                        >
                          {c.effective_owned ? 'Owned' : 'Not Owned'}
                        </button>
                      </td>
                      <td>
                        <button
                          type="button"
                          className={`tag ${c.hidden ? 'warn' : 'todo'}`}
                          onClick={() => toggleCarHidden(c)}
                        >
                          {c.hidden ? 'Hidden' : 'Visible'}
                        </button>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}

          {tab === 'tracks' && (
            <div>
              <div className="flex items-center justify-between mb-2">
                <span className="text-sm text-[var(--muted)]">
                  Auto-detected from \tracks. Toggle Owned or Hidden manually.
                </span>
                <button type="button" className="btn ghost small" onClick={handleScan}>
                  Scan \tracks
                </button>
              </div>
              <table className="results">
                <thead>
                  <tr>
                    <th>Track</th>
                    <th>Country</th>
                    <th className="num">Length</th>
                    <th>Owned</th>
                    <th>Hidden</th>
                  </tr>
                </thead>
                <tbody>
                  {tracks.map((t) => (
                    <tr key={t.track_id}>
                      <td>
                        <b>{t.display_name}</b>
                        <div className="mono text-xs text-[var(--faint)]">
                          {t.skill_data_track_key}
                        </div>
                      </td>
                      <td>{t.country}</td>
                      <td className="num">{t.track_length_miles.toFixed(2)} mi</td>
                      <td>
                        <button
                          type="button"
                          className={`tag ${t.effective_owned ? 'done' : 'todo'}`}
                          onClick={() => toggleTrackOwned(t)}
                        >
                          {t.effective_owned ? 'Owned' : 'Not Owned'}
                        </button>
                      </td>
                      <td>
                        <button
                          type="button"
                          className={`tag ${t.hidden ? 'warn' : 'todo'}`}
                          onClick={() => toggleTrackHidden(t)}
                        >
                          {t.hidden ? 'Hidden' : 'Visible'}
                        </button>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>
      </div>
    </div>
  )
}
