import React, { useMemo } from 'react'

const PREFERRED_CONFIGS = [
  'grand prix',
  'international',
  'full course',
  'full',
  'gp',
  'boot',
  'road course',
  'oval',
]

function pickDefaultVariant(variants) {
  if (!variants.length) return null
  for (const pref of PREFERRED_CONFIGS) {
    const found = variants.find((v) => (v.config_name || '').toLowerCase() === pref)
    if (found) return found
  }
  return variants[0]
}

export function groupTracksByVenue(tracks = []) {
  const map = new Map()
  for (const t of tracks) {
    const venue = t.track_name || t.display_name
    if (!map.has(venue)) {
      map.set(venue, {
        track_name: venue,
        country: t.country || '',
        effective_owned: Boolean(t.effective_owned),
        variants: [],
      })
    }
    const grp = map.get(venue)
    if (t.effective_owned) grp.effective_owned = true
    grp.variants.push(t)
  }
  const list = Array.from(map.values()).sort((a, b) =>
    a.track_name.localeCompare(b.track_name)
  )
  list.forEach((grp) => {
    grp.variants.sort((a, b) =>
      (a.config_name || a.display_name).localeCompare(b.config_name || b.display_name)
    )
  })
  return list
}

export default function TrackConfigPicker({
  tracks = [],
  value,
  onChange,
  compact = false,
  placeholder = 'Choose a track…',
}) {
  const groups = useMemo(() => groupTracksByVenue(tracks), [tracks])

  const selectedTrack = useMemo(
    () => tracks.find((t) => String(t.track_id) === String(value)) || null,
    [tracks, value]
  )

  const selectedVenueName = selectedTrack
    ? selectedTrack.track_name || selectedTrack.display_name
    : ''

  const activeGroup = useMemo(
    () => groups.find((g) => g.track_name === selectedVenueName) || null,
    [groups, selectedVenueName]
  )

  const handleVenueChange = (venueName) => {
    if (!venueName) {
      onChange('')
      return
    }
    const grp = groups.find((g) => g.track_name === venueName)
    if (!grp) return
    const def = pickDefaultVariant(grp.variants)
    if (def) onChange(def.track_id)
  }

  if (compact) {
    return (
      <div className="flex flex-1 min-w-[260px] gap-2 flex-wrap">
        <select
          className="flex-1 min-w-[170px] px-2.5 py-1.5 rounded bg-[var(--panel2)] border border-[var(--line)] text-[var(--ink)] font-semibold"
          value={selectedVenueName}
          onChange={(e) => handleVenueChange(e.target.value)}
          aria-label="Track venue"
        >
          {!selectedVenueName && <option value="">{placeholder}</option>}
          {groups.map((g) => (
            <option key={g.track_name} value={g.track_name}>
              [{g.effective_owned ? 'Owned' : 'Not Owned'}] {g.track_name}
              {g.variants.length > 1 ? ` (${g.variants.length} layouts)` : ''}
            </option>
          ))}
        </select>

        {activeGroup && (
          <select
            className="min-w-[165px] px-2.5 py-1.5 rounded bg-[var(--panel2)] border border-[var(--line)] text-[var(--ink)] text-sm"
            value={selectedTrack ? selectedTrack.track_id : ''}
            onChange={(e) => onChange(Number(e.target.value))}
            disabled={activeGroup.variants.length <= 1}
            aria-label="Track layout variant"
          >
            {activeGroup.variants.map((v) => (
              <option key={v.track_id} value={v.track_id}>
                {v.config_name || 'Standard'} ({Number(v.track_length_miles).toFixed(2)} mi)
              </option>
            ))}
          </select>
        )}
      </div>
    )
  }

  return (
    <div className="space-y-3">
      <div className="field">
        <label>Select Track ({groups.length} circuits)</label>
        <select
          value={selectedVenueName}
          onChange={(e) => handleVenueChange(e.target.value)}
        >
          <option value="">{placeholder}</option>
          {groups.map((g) => (
            <option key={g.track_name} value={g.track_name}>
              [{g.effective_owned ? 'Owned' : 'Not Owned'}] {g.track_name}
              {g.country ? ` · ${g.country}` : ''}
              {g.variants.length > 1 ? ` (${g.variants.length} layouts)` : ''}
            </option>
          ))}
        </select>
      </div>

      {activeGroup && (
        <div className="field">
          <label>
            Layout / Variant ({activeGroup.variants.length})
          </label>
          <select
            value={selectedTrack ? selectedTrack.track_id : ''}
            onChange={(e) => onChange(Number(e.target.value))}
            disabled={activeGroup.variants.length <= 1}
          >
            {activeGroup.variants.map((v) => (
              <option key={v.track_id} value={v.track_id}>
                {v.config_name || 'Standard'} · {Number(v.track_length_miles).toFixed(2)} mi
              </option>
            ))}
          </select>
        </div>
      )}
    </div>
  )
}
