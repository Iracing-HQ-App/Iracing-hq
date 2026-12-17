import React, { useEffect, useState } from 'react'

function getCarStyle(carName = '', discipline = '') {
  const n = carName.toLowerCase()
  const d = discipline.toLowerCase()
  if (
    n.includes('lotus') ||
    n.includes('formula') ||
    n.includes('f3') ||
    n.includes('f4') ||
    n.includes('ff1600') ||
    n.includes('skip') ||
    n.includes('w13') ||
    n.includes('ir18')
  ) {
    return {
      kind: 'formula',
      accent: '#e8521a',
      badge: 'OPEN-WHEEL',
    }
  }
  if (
    n.includes('gtp') ||
    n.includes('lmp') ||
    n.includes('499p') ||
    n.includes('963') ||
    n.includes('p320') ||
    n.includes('hybrid') ||
    n.includes('radical')
  ) {
    return {
      kind: 'prototype',
      accent: '#2276c3',
      badge: 'PROTOTYPE',
    }
  }
  if (d.includes('oval') || n.includes('nascar') || n.includes('stock')) {
    return {
      kind: 'stock',
      accent: '#d97706',
      badge: d.includes('dirt') ? 'DIRT OVAL' : 'OVAL',
    }
  }
  if (d.includes('dirt') || n.includes('rally') || n.includes('truck')) {
    return {
      kind: 'rally',
      accent: '#169c53',
      badge: 'OFF-ROAD',
    }
  }
  return {
    kind: 'gt',
    accent: '#e8521a',
    badge: 'GT / ROAD',
  }
}

function SilhouetteSvg({ kind, accent }) {
  if (kind === 'formula') {
    return (
      <svg viewBox="0 0 240 80" className="w-full h-full" aria-hidden="true">
        <line x1="16" y1="64" x2="224" y2="64" stroke="rgba(255,255,255,0.18)" strokeWidth="2" />
        {/* Rear wing */}
        <path d="M 28,26 L 44,26 L 48,42 L 32,42 Z" fill={accent} />
        {/* Chassis & nose */}
        <path
          d="M 42,46 L 86,34 L 116,32 L 154,42 L 214,52 L 218,56 L 146,56 L 44,56 Z"
          fill="#eef2f7"
        />
        {/* Cockpit & roll hoop */}
        <path d="M 96,33 L 106,22 L 118,32 Z" fill="#0f172a" />
        <path d="M 118,35 L 144,41 L 138,46 L 114,43 Z" fill={accent} />
        {/* Front wing */}
        <rect x="202" y="53" width="20" height="5" rx="2" fill={accent} />
        {/* Wheels */}
        <circle cx="62" cy="54" r="12" fill="#0f172a" stroke="#94a3b8" strokeWidth="3" />
        <circle cx="62" cy="54" r="5" fill={accent} />
        <circle cx="182" cy="55" r="11" fill="#0f172a" stroke="#94a3b8" strokeWidth="3" />
        <circle cx="182" cy="55" r="4.5" fill={accent} />
      </svg>
    )
  }

  if (kind === 'prototype') {
    return (
      <svg viewBox="0 0 240 80" className="w-full h-full" aria-hidden="true">
        <line x1="16" y1="64" x2="224" y2="64" stroke="rgba(255,255,255,0.18)" strokeWidth="2" />
        <path d="M 24,30 L 42,30 L 44,42 L 28,42 Z" fill={accent} />
        <path
          d="M 34,54 L 40,40 L 82,36 L 112,24 L 148,26 L 172,40 L 214,48 L 216,56 L 34,56 Z"
          fill="#eef2f7"
        />
        <path d="M 106,27 L 144,29 L 156,39 L 102,38 Z" fill="#0f172a" />
        <rect x="64" y="45" width="94" height="4" rx="2" fill={accent} />
        <circle cx="66" cy="55" r="11" fill="#0f172a" stroke="#94a3b8" strokeWidth="3" />
        <circle cx="180" cy="55" r="11" fill="#0f172a" stroke="#94a3b8" strokeWidth="3" />
      </svg>
    )
  }

  // GT / Stock / Rally coupe silhouette
  return (
    <svg viewBox="0 0 240 80" className="w-full h-full" aria-hidden="true">
      <line x1="16" y1="64" x2="224" y2="64" stroke="rgba(255,255,255,0.18)" strokeWidth="2" />
      {kind === 'gt' && <path d="M 26,32 L 42,30 L 44,40 L 32,40 Z" fill={accent} />}
      <path
        d="M 36,54 L 42,38 L 76,36 L 104,22 L 152,22 L 178,36 L 212,42 L 214,55 L 36,55 Z"
        fill="#eef2f7"
      />
      <path d="M 106,26 L 148,26 L 166,36 L 94,36 Z" fill="#0f172a" />
      <path d="M 52,44 L 194,44 L 190,48 L 48,48 Z" fill={accent} />
      <circle cx="70" cy="55" r="11" fill="#0f172a" stroke="#94a3b8" strokeWidth="3" />
      <circle cx="70" cy="55" r="4" fill={accent} />
      <circle cx="178" cy="55" r="11" fill="#0f172a" stroke="#94a3b8" strokeWidth="3" />
      <circle cx="178" cy="55" r="4" fill={accent} />
    </svg>
  )
}

export default function CarGraphic({
  carId,
  carName,
  discipline,
  compact = false,
  fullWidth = false,
}) {
  const [imgFailed, setImgFailed] = useState(false)
  const style = getCarStyle(carName, discipline)

  useEffect(() => {
    setImgFailed(false)
  }, [carId])

  const sizeClass = fullWidth
    ? 'w-full aspect-[16/10]'
    : compact
    ? 'w-48 aspect-[16/10]'
    : 'w-60 aspect-[16/10]'

  if (!imgFailed && carId) {
    return (
      <div className={`relative overflow-hidden rounded-lg ${sizeClass}`}>
        <img
          src={`/api/catalog/car-image/${carId}`}
          alt={carName || 'Race car'}
          loading="lazy"
          className="w-full h-full object-cover block"
          onError={() => setImgFailed(true)}
        />
      </div>
    )
  }

  return (
    <div
      className={`relative overflow-hidden rounded-lg flex items-center justify-center ${sizeClass}`}
      style={{
        background: 'linear-gradient(135deg, #161e2b, #0f141d)',
      }}
    >
      <div className="w-full h-full px-2.5 pt-2 pb-2 flex flex-col justify-between">
        <div className="flex items-center justify-between">
          <span
            className="mono text-[9px] font-bold tracking-wider px-1.5 py-0.5 rounded text-white"
            style={{ background: style.accent }}
          >
            {style.badge}
          </span>
        </div>
        <div className="flex-1 min-h-0">
          <SilhouetteSvg kind={style.kind} accent={style.accent} />
        </div>
      </div>
    </div>
  )
}
