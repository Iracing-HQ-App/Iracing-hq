import React, { useEffect, useState } from 'react'
import { api } from '../api.js'
import CarGraphic from './CarGraphic.jsx'

export default function CarInfoCard({ carId }) {
  const [detail, setDetail] = useState(null)
  const [logoFailed, setLogoFailed] = useState(false)

  useEffect(() => {
    setLogoFailed(false)
    if (!carId) {
      setDetail(null)
      return
    }
    let cancelled = false
    api
      .getCarDetail(carId)
      .then((res) => {
        if (!cancelled) setDetail(res)
      })
      .catch(() => {
        if (!cancelled) setDetail(null)
      })
    return () => {
      cancelled = true
    }
  }, [carId])

  if (!carId || !detail) return null
  const c = detail.car || {}

  return (
    <div className="panel bg-[var(--panel)] overflow-hidden">
      <div className="flex items-center justify-between gap-2 pb-2.5 mb-3 border-b border-[var(--line-soft)]">
        <div className="flex items-center gap-2.5 min-w-0">
          {detail.has_logo && !logoFailed && (
            <div className="h-8 px-2 py-1 rounded bg-[#18202c] flex items-center justify-center shrink-0">
              <img
                src={detail.logo_endpoint}
                alt=""
                className="max-h-6 max-w-[84px] object-contain"
                onError={() => setLogoFailed(true)}
              />
            </div>
          )}
          <h3 className="m-0 text-lg font-bold truncate">
            {c.car_name}
          </h3>
        </div>
        <span className={`tag ${c.effective_owned ? 'done' : 'todo'}`}>
          {c.effective_owned ? 'Owned' : 'Not Owned'}
        </span>
      </div>

      <div className="grid grid-cols-1 md:grid-cols-[240px_1fr] gap-4 items-center">
        <div className="flex justify-center">
          <CarGraphic
            carId={c.car_id}
            carName={c.car_name}
            discipline={c.discipline}
          />
        </div>
        <div className="session-meta m-0">
          <div>
            <span>Class / Type</span>
            <b>{c.car_type || c.discipline}</b>
          </div>
          {detail.hp && (
            <div>
              <span>Horsepower</span>
              <b className="mono">{detail.hp} hp</b>
            </div>
          )}
          {detail.car_weight && (
            <div>
              <span>Weight</span>
              <b className="mono">{detail.car_weight} lbs</b>
            </div>
          )}
          <div>
            <span>Rain Tires</span>
            <b>{c.is_rain_enabled ? 'Yes (Wet & Dry)' : 'Dry Only'}</b>
          </div>
          <div>
            <span>Headlights</span>
            <b>{detail.has_headlights ? 'Yes' : 'No'}</b>
          </div>
          {c.era_years && (
            <div>
              <span>Era</span>
              <b className="mono">{c.era_years}</b>
            </div>
          )}
          {c.real_price_usd != null && (
            <div>
              <span>Real-World Price</span>
              <b className="mono">
                ${Number(c.real_price_usd).toLocaleString()}
                {c.price_basis ? ` (${c.price_basis})` : ''}
              </b>
            </div>
          )}
          {c.real_world_series?.length > 0 && (
            <div className="col-span-full">
              <span>Real-World Series</span>
              <b>{c.real_world_series.join(' · ')}</b>
            </div>
          )}
          {detail.specs?.slice(0, 2).map((sp, i) => (
            <div key={i}>
              <span>{sp.label}</span>
              <b>{sp.value}</b>
            </div>
          ))}
        </div>
      </div>
    </div>
  )
}
