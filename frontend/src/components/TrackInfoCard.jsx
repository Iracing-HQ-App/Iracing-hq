import React, { useEffect, useState } from 'react'
import { api } from '../api.js'
import TrackMapSvg from './TrackMapSvg.jsx'

export default function TrackInfoCard({ trackId, svgPath, title }) {
  const [detail, setDetail] = useState(null)
  const [logoFailed, setLogoFailed] = useState(false)

  useEffect(() => {
    setLogoFailed(false)
    if (!trackId) {
      setDetail(null)
      return
    }
    let cancelled = false
    api
      .getTrackDetail(trackId)
      .then((res) => {
        if (!cancelled) setDetail(res)
      })
      .catch(() => {
        if (!cancelled) setDetail(null)
      })
    return () => {
      cancelled = true
    }
  }, [trackId])

  if (!trackId || !detail) return null

  const t = detail.track || {}
  const pitText = detail.pit_speed_mph
    ? `${detail.pit_speed_mph} mph / ${detail.pit_speed_kph} kph`
    : '—'

  return (
    <div className="panel bg-[var(--panel)] overflow-hidden">
      <div className="flex items-center justify-between gap-2 pb-2.5 mb-3 border-b border-[var(--line-soft)]">
        <h3 className="m-0 text-lg font-bold">
          Track Info: {title || t.display_name}
        </h3>
        <span className={`tag ${t.effective_owned ? 'done' : 'todo'}`}>
          {t.effective_owned ? 'Owned' : 'Not Owned'}
        </span>
      </div>

      <div className="space-y-4">
        {/* Top: Official Multi-Layer iRacing Track Map */}
        <div className="rounded-xl border border-[var(--line-soft)] bg-[#f8fafc] p-3 flex items-center justify-center min-h-[220px]">
          <TrackMapSvg
            trackId={t.track_id}
            svgPath={svgPath || t.svg_path}
            className="w-full h-56 md:h-64"
            lightSurface
          />
        </div>

        {/* Bottom: Official Logo + iRacing Track Info table */}
        <div className="grid grid-cols-1 md:grid-cols-[200px_1fr] gap-4 items-center">
          {detail.has_logo && !logoFailed && (
            <div className="h-20 flex items-center justify-center bg-[var(--panel2)] rounded-lg border border-[var(--line-soft)] p-2">
              <img
                src={detail.logo_endpoint}
                alt={`${t.track_name} logo`}
                className="max-h-14 max-w-full object-contain"
                onError={() => setLogoFailed(true)}
              />
            </div>
          )}
          <div className={`session-meta m-0 ${detail.has_logo && !logoFailed ? '' : 'md:col-span-2'}`}>
            <div>
              <span>Location</span>
              <b>{detail.location}</b>
            </div>
            <div>
              <span>Config Length</span>
              <b className="mono">
                {detail.config_length_mi} mi / {detail.config_length_km} km
              </b>
            </div>
            <div>
              <span>Track Type</span>
              <b>{detail.track_type}</b>
            </div>
            <div>
              <span>Pit Speed</span>
              <b className="mono">{pitText}</b>
            </div>
            <div>
              <span>Night Lighting</span>
              <b>{detail.night_lighting ? 'Yes' : 'No'}</b>
            </div>
            {detail.corners_per_lap != null && (
              <div>
                <span>Turns</span>
                <b className="mono">{detail.corners_per_lap}</b>
              </div>
            )}
            <div>
              <span>Configs</span>
              <b className="mono">{detail.configs_available}</b>
            </div>
            <div>
              <span>Track No.</span>
              <b className="mono">{t.track_id}</b>
            </div>
          </div>
        </div>
      </div>
    </div>
  )
}
