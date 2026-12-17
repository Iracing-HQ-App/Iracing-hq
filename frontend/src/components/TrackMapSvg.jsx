import React, { useEffect, useState } from 'react'
import { api } from '../api.js'

const mapCache = new Map()

export default function TrackMapSvg({
  trackId,
  svgPath,
  className = 'w-56 h-28',
  lightSurface = false,
}) {
  const [layers, setLayers] = useState(() =>
    trackId && mapCache.has(trackId) ? mapCache.get(trackId) : null
  )

  useEffect(() => {
    if (!trackId) {
      setLayers(null)
      return
    }
    if (mapCache.has(trackId)) {
      setLayers(mapCache.get(trackId))
      return
    }
    let cancelled = false
    api
      .getTrackMap(trackId)
      .then((res) => {
        const l = res?.official && res?.layers ? res.layers : null
        mapCache.set(trackId, l)
        if (!cancelled) setLayers(l)
      })
      .catch(() => {
        if (!cancelled) setLayers(null)
      })
    return () => {
      cancelled = true
    }
  }, [trackId])

  if (layers && layers.active) {
    // Official iRacing multi-layer SVG stack (1920x1080 viewBox).
    // Each SVG uses Illustrator .st0 classes that collide when inlined together,
    // and active.svg defaults to fill:#FFFFFF (invisible on Light Theme).
    // Override fills cleanly per layer for both Light and Dark surfaces!
    const filterStyle = lightSurface
      ? undefined
      : { filter: 'drop-shadow(0 1px 2px rgba(0,0,0,0.6))' }
    return (
      <div
        className={`relative overflow-hidden select-none ${className}`}
        style={filterStyle}
        role="img"
        aria-label="Official iRacing track map"
      >
        {layers.inactive && (
          <div
            className={`absolute inset-0 [&>svg]:w-full [&>svg]:h-full [&>svg]:block opacity-45 ${
              lightSurface
                ? '[&_path]:!fill-[#94a3b8] [&_polygon]:!fill-[#94a3b8]'
                : '[&_path]:!fill-[#64748b] [&_polygon]:!fill-[#64748b]'
            }`}
            dangerouslySetInnerHTML={{ __html: layers.inactive }}
          />
        )}
        <div
          className={`absolute inset-0 [&>svg]:w-full [&>svg]:h-full [&>svg]:block ${
            lightSurface
              ? '[&_path]:!fill-[#1e2430] [&_polygon]:!fill-[#1e2430]'
              : '[&_path]:!fill-[#f8fafc] [&_polygon]:!fill-[#f8fafc]'
          }`}
          dangerouslySetInnerHTML={{ __html: layers.active }}
        />
        {layers.pitroad && (
          <div
            className={`absolute inset-0 [&>svg]:w-full [&>svg]:h-full [&>svg]:block opacity-90 ${
              lightSurface
                ? '[&_path]:!fill-[#64748b] [&_polygon]:!fill-[#64748b]'
                : '[&_path]:!fill-[#94a3b8] [&_polygon]:!fill-[#94a3b8]'
            }`}
            dangerouslySetInnerHTML={{ __html: layers.pitroad }}
          />
        )}
        {layers.start_finish && (
          <div
            className="absolute inset-0 [&>svg]:w-full [&>svg]:h-full [&>svg]:block [&_path]:!fill-[#d82520] [&_polygon]:!fill-[#d82520] [&_rect]:!fill-[#d82520]"
            dangerouslySetInnerHTML={{ __html: layers.start_finish }}
          />
        )}
        {layers.turns && (
          <div
            className={`absolute inset-0 [&>svg]:w-full [&>svg]:h-full [&>svg]:block ${
              lightSurface
                ? '[&_text]:!fill-[#1e2430]'
                : '[&_text]:!fill-[#f3f6fa]'
            }`}
            dangerouslySetInnerHTML={{ __html: layers.turns }}
          />
        )}
      </div>
    )
  }

  // Fallback bundled SVG outline
  const path =
    svgPath ||
    'M 32,70 L 148,70 C 170,70 174,36 150,28 L 70,24 C 34,24 20,70 32,70 Z'
  return (
    <svg
      viewBox="0 0 200 100"
      className={className}
      role="img"
      aria-label="Track map outline"
    >
      <path
        d={path}
        fill="none"
        stroke={lightSurface ? 'rgba(20,25,33,0.14)' : 'rgba(238,241,245,0.16)'}
        strokeWidth="9"
        strokeLinecap="round"
        strokeLinejoin="round"
      />
      <path
        d={path}
        fill="none"
        stroke="#e8521a"
        strokeWidth="3.2"
        strokeLinecap="round"
        strokeLinejoin="round"
      />
      <circle cx="36" cy="70" r="4" fill={lightSurface ? '#141921' : '#eef1f5'} />
    </svg>
  )
}
