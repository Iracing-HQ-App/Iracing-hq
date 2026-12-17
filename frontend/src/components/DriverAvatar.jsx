import React, { useEffect, useState } from 'react'

function getInitials(name) {
  const parts = String(name || '?')
    .replace(/\(You\)/gi, '')
    .trim()
    .split(/\s+/)
    .filter(Boolean)
  if (parts.length === 0) return '?'
  if (parts.length === 1) return parts[0].slice(0, 2).toUpperCase()
  return (parts[0][0] + parts[parts.length - 1][0]).toUpperCase()
}

const SIZE_CLASSES = {
  xs: 'w-5 h-5 text-[9px]',
  sm: 'w-6 h-6 text-[10px]',
  md: 'w-9 h-9 text-xs',
  lg: 'w-16 h-16 text-lg',
}

export default function DriverAvatar({
  name,
  isPlayer = false,
  size = 'sm',
  className = '',
}) {
  const [failed, setFailed] = useState(false)
  const rawName = String(name || '')
  const hasYouTag = /\(You\)/i.test(rawName)
  const cleanName = rawName.replace(/\(You\)/gi, '').trim()

  useEffect(() => {
    setFailed(false)
  }, [cleanName])

  const sz = SIZE_CLASSES[size] || SIZE_CLASSES.sm

  if (!cleanName || isPlayer || hasYouTag || failed) {
    return (
      <span
        className={`inline-flex items-center justify-center rounded-full bg-[var(--chip)] border border-[var(--line)] font-bold mono text-[var(--muted)] shrink-0 select-none ${sz} ${className}`}
        aria-hidden="true"
      >
        {getInitials(cleanName)}
      </span>
    )
  }

  return (
    <img
      src={`/api/catalog/driver-headshot?name=${encodeURIComponent(cleanName)}`}
      alt={cleanName}
      loading="lazy"
      onError={() => setFailed(true)}
      className={`rounded-full object-cover object-top border border-[var(--line)] bg-[var(--chip)] shrink-0 ${sz} ${className}`}
    />
  )
}
