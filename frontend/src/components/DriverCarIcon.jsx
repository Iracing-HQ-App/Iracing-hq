import React from 'react'

function resolveKind(carName = '', discipline = '') {
  const n = (carName || '').toLowerCase()
  const d = (discipline || '').toLowerCase()
  if (
    n.includes('lotus') ||
    n.includes('formula') ||
    n.includes('f3') ||
    n.includes('f4') ||
    n.includes('ff1600') ||
    n.includes('skip') ||
    n.includes('w13') ||
    n.includes('w12') ||
    n.includes('ir18') ||
    n.includes('indy')
  ) {
    return 'formula'
  }
  if (
    n.includes('gtp') ||
    n.includes('lmp') ||
    n.includes('499p') ||
    n.includes('963') ||
    n.includes('p217') ||
    n.includes('p320') ||
    n.includes('radical')
  ) {
    return 'prototype'
  }
  if (d.includes('oval') || n.includes('nascar') || n.includes('stock')) {
    return 'stock'
  }
  return 'gt'
}

export default function DriverCarIcon({
  colors = ['#e8521a', '#ffffff', '#141921'],
  carName = '',
  discipline = '',
}) {
  const [c1, c2, c3] = [
    colors?.[0] || '#e8521a',
    colors?.[1] || '#ffffff',
    colors?.[2] || '#141921',
  ]
  const kind = resolveKind(carName, discipline)

  if (kind === 'formula') {
    return (
      <svg
        viewBox="0 0 56 22"
        className="w-11 h-4 shrink-0 inline-block align-middle"
        aria-hidden="true"
      >
        {/* Rear wing */}
        <path d="M 3,5 L 9,5 L 10,12 L 5,12 Z" fill={c2} stroke="#1e293b" strokeWidth="0.7" />
        {/* Main body */}
        <path
          d="M 8,14 L 19,9 L 29,9 L 38,12 L 52,15 L 52,17 L 9,17 Z"
          fill={c1}
          stroke="#1e293b"
          strokeWidth="0.8"
        />
        {/* Accent stripe */}
        <path d="M 16,12 L 38,13 L 36,15.2 L 14,15 Z" fill={c2} />
        {/* Cockpit */}
        <path d="M 22,9 L 26,6 L 30,9 Z" fill={c3} />
        {/* Front wing */}
        <rect x="47" y="15.2" width="6.5" height="2.2" rx="0.8" fill={c3} />
        {/* Wheels */}
        <circle cx="13.5" cy="16" r="4.2" fill="#0f172a" stroke="#64748b" strokeWidth="1" />
        <circle cx="13.5" cy="16" r="1.6" fill={c2} />
        <circle cx="43.5" cy="16.2" r="3.8" fill="#0f172a" stroke="#64748b" strokeWidth="1" />
        <circle cx="43.5" cy="16.2" r="1.4" fill={c2} />
      </svg>
    )
  }

  if (kind === 'prototype') {
    return (
      <svg
        viewBox="0 0 56 22"
        className="w-11 h-4 shrink-0 inline-block align-middle"
        aria-hidden="true"
      >
        <path d="M 3,6 L 9,6 L 10,11 L 5,11 Z" fill={c3} />
        <path
          d="M 6,16 L 8,11 L 18,10 L 26,5.5 L 36,6.5 L 42,11 L 52,13.5 L 52,17 L 6,17 Z"
          fill={c1}
          stroke="#1e293b"
          strokeWidth="0.8"
        />
        <path d="M 24,7 L 35,7.5 L 38,10.8 L 22,10.8 Z" fill="#0f172a" />
        <rect x="13" y="12.8" width="28" height="2" rx="0.7" fill={c2} />
        <circle cx="14.5" cy="16.2" r="3.8" fill="#0f172a" stroke="#64748b" strokeWidth="1" />
        <circle cx="43" cy="16.2" r="3.8" fill="#0f172a" stroke="#64748b" strokeWidth="1" />
      </svg>
    )
  }

  // GT / Sports / Stock coupe
  return (
    <svg
      viewBox="0 0 56 22"
      className="w-11 h-4 shrink-0 inline-block align-middle"
      aria-hidden="true"
    >
      {kind === 'gt' && <path d="M 3,7 L 9,6.5 L 10,10.5 L 5,10.5 Z" fill={c3} />}
      <path
        d="M 6,16 L 8,10.5 L 16,10 L 23,5.5 L 36,5.5 L 43,10 L 52,12 L 52,16.5 L 6,16.5 Z"
        fill={c1}
        stroke="#1e293b"
        strokeWidth="0.8"
      />
      <path d="M 23.5,6.8 L 35,6.8 L 40,10 L 19.5,10 Z" fill="#0f172a" />
      <rect x="10" y="12.4" width="38" height="2" rx="0.6" fill={c2} />
      <circle cx="15.5" cy="16.2" r="3.8" fill="#0f172a" stroke="#64748b" strokeWidth="1" />
      <circle cx="15.5" cy="16.2" r="1.4" fill={c3} />
      <circle cx="42.5" cy="16.2" r="3.8" fill="#0f172a" stroke="#64748b" strokeWidth="1" />
      <circle cx="42.5" cy="16.2" r="1.4" fill={c3} />
    </svg>
  )
}
