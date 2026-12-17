import React, { useEffect, useState } from 'react'
import { api } from '../api.js'

export default function PaintVaultPanel() {
  const [scanned, setScanned] = useState([])
  const [vault, setVault] = useState([])
  const [statusMsg, setStatusMsg] = useState('')
  const [loading, setLoading] = useState(false)

  const refresh = async () => {
    setLoading(true)
    try {
      const [s, v] = await Promise.all([api.scanRosters(), api.getVaultRosters()])
      setScanned(s.rosters || [])
      setVault(v.rosters || [])
    } finally {
      setLoading(false)
    }
  }

  useEffect(() => {
    refresh()
  }, [])

  const handleImport = async (roster) => {
    setStatusMsg(`Importing ${roster.folder_name}...`)
    try {
      const res = await api.importRoster({ folder_name: roster.folder_name })
      const warnCount = (res.missing_tgas || []).length
      setStatusMsg(
        `Imported "${res.vault_entry.name}" (${res.copied_tgas} .tga files copied${
          warnCount ? `, ${warnCount} missing paint warnings` : ''
        }).`
      )
      await refresh()
    } catch (err) {
      setStatusMsg(`Import failed: ${err.message}`)
    }
  }

  const handleBrowseTP = async () => {
    await api.browseTradingPaints()
  }

  return (
    <div className="space-y-4">
      <div className="flex items-center gap-2 flex-wrap">
        <button type="button" className="btn small" onClick={refresh} disabled={loading}>
          {loading ? 'Scanning...' : 'Re-scan Rosters'}
        </button>
        <button type="button" className="btn ghost small" onClick={handleBrowseTP}>
          Browse Trading Paints
        </button>
        {statusMsg && <span className="mono text-xs text-[var(--green)]">{statusMsg}</span>}
      </div>

      <div>
        <h4 className="cond text-lg font-bold mb-2">
          Local Paint Vault ({vault.length})
        </h4>
        {vault.length === 0 ? (
          <p className="text-sm text-[var(--muted)]">
            No rosters in your Paint Vault yet. Import one from Documents\iRacing\airosters below.
          </p>
        ) : (
          <div className="space-y-2">
            {vault.map((v) => (
              <div
                key={v.id}
                className="p-3 rounded-lg bg-[var(--panel2)] border border-[var(--line-soft)] flex items-start justify-between gap-3 flex-wrap"
              >
                <div>
                  <div className="font-semibold">{v.name}</div>
                  <div className="mono text-xs text-[var(--muted)]">
                    {v.car_path || 'unknown car'} · {v.driver_count} drivers · {v.tga_count} .tga files
                  </div>
                  {v.missing_tgas && v.missing_tgas.length > 0 && (
                    <div className="mt-1 text-xs text-[var(--amber)]">
                      Missing paints ({v.missing_tgas.length}):{' '}
                      {v.missing_tgas
                        .slice(0, 4)
                        .map((m) => `${m.driverName} (${m.carTgaName})`)
                        .join(', ')}
                      {v.missing_tgas.length > 4 ? ` +${v.missing_tgas.length - 4} more` : ''}
                    </div>
                  )}
                </div>
                <span className="tag done">In Vault</span>
              </div>
            ))}
          </div>
        )}
      </div>

      <div>
        <h4 className="cond text-lg font-bold mb-2">
          Detected in Documents\iRacing\airosters ({scanned.length})
        </h4>
        {scanned.length === 0 ? (
          <p className="text-sm text-[var(--muted)]">
            No roster.json folders found in Documents\iRacing\airosters. Download a collection from Trading Paints and click Re-scan Rosters.
          </p>
        ) : (
          <div className="space-y-2">
            {scanned.map((r) => (
              <div
                key={r.folder_name}
                className="p-3 rounded-lg bg-[var(--panel2)] border border-[var(--line-soft)] flex items-center justify-between gap-3 flex-wrap"
              >
                <div>
                  <div className="font-semibold">{r.folder_name}</div>
                  {r.error ? (
                    <div className="mono text-xs text-[var(--red)]">{r.error}</div>
                  ) : (
                    <>
                      <div className="mono text-xs text-[var(--muted)]">
                        {r.car_path} · {r.drivers_count} drivers · {r.tga_count} .tga files
                        {r.has_tradingpaints_txt ? ' · tradingpaints.txt present (will be omitted in Vault)' : ''}
                      </div>
                      {r.missing_tgas && r.missing_tgas.length > 0 && (
                        <div className="text-xs text-[var(--amber)] mt-1">
                          Missing {r.missing_tgas.length} .tga files (e.g. {r.missing_tgas[0].driverName}:{' '}
                          {r.missing_tgas[0].carTgaName})
                        </div>
                      )}
                    </>
                  )}
                </div>
                <button
                  type="button"
                  className="btn small"
                  disabled={Boolean(r.error)}
                  onClick={() => handleImport(r)}
                >
                  Import to Vault
                </button>
              </div>
            ))}
          </div>
        )}
      </div>
    </div>
  )
}
