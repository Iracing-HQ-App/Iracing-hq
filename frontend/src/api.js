const API_BASE = ''

async function request(path, options = {}) {
  const res = await fetch(`${API_BASE}${path}`, {
    headers: { 'Content-Type': 'application/json', ...(options.headers || {}) },
    ...options,
  })
  const text = await res.text()
  let data = null
  try {
    data = text ? JSON.parse(text) : null
  } catch {
    data = { detail: text }
  }
  if (!res.ok) {
    throw new Error(data?.detail || `HTTP ${res.status}`)
  }
  return data
}

export const api = {
  health: () => request('/api/health'),
  getSettings: () => request('/api/settings'),
  updateSettings: (body) =>
    request('/api/settings', { method: 'PUT', body: JSON.stringify(body) }),
  scanContent: () => request('/api/settings/scan-content', { method: 'POST' }),
  exportDbBackup: () => request('/api/settings/export-db-backup', { method: 'POST' }),
  toggleCar: (carId, body) =>
    request(`/api/settings/cars/${carId}`, {
      method: 'PATCH',
      body: JSON.stringify(body),
    }),
  toggleTrack: (trackId, body) =>
    request(`/api/settings/tracks/${trackId}`, {
      method: 'PATCH',
      body: JSON.stringify(body),
    }),
  getSkilldata: () => request('/api/settings/skilldata'),
  getCars: (params = {}) => {
    const q = new URLSearchParams(params).toString()
    return request(`/api/catalog/cars${q ? `?${q}` : ''}`)
  },
  getTracks: (params = {}) => {
    const q = new URLSearchParams(params).toString()
    return request(`/api/catalog/tracks${q ? `?${q}` : ''}`)
  },
  getCarDetail: (carId) => request(`/api/catalog/car-detail/${carId}`),
  getTrackDetail: (trackId) => request(`/api/catalog/track-detail/${trackId}`),
  getTrackMap: (trackId) => request(`/api/catalog/track-map/${trackId}`),
  getTemplates: () => request('/api/catalog/templates'),
  getSeries: (params = {}) => {
    const q = new URLSearchParams(params).toString()
    return request(`/api/catalog/series${q ? `?${q}` : ''}`)
  },
  scanRosters: () => request('/api/paint-vault/scan'),
  importRoster: (body) =>
    request('/api/paint-vault/import', {
      method: 'POST',
      body: JSON.stringify(body),
    }),
  getVaultRosters: (carPath = '') =>
    request(`/api/paint-vault/vault${carPath ? `?car_path=${encodeURIComponent(carPath)}` : ''}`),
  getAvailableRosters: (params = {}) => {
    const q = new URLSearchParams(params).toString()
    return request(`/api/paint-vault/available-rosters${q ? `?${q}` : ''}`)
  },
  getVaultDetail: (vaultId) => request(`/api/paint-vault/vault/${vaultId}`),
  getRosterPreview: (params = {}) => {
    const q = new URLSearchParams(params).toString()
    return request(`/api/paint-vault/roster-preview${q ? `?${q}` : ''}`)
  },
  browseTradingPaints: () =>
    request('/api/paint-vault/browse-trading-paints', { method: 'POST' }),
  listTestSessions: () => request('/api/testing/sessions'),
  startTestSession: (body) =>
    request('/api/testing/start', { method: 'POST', body: JSON.stringify(body) }),
  syncTestSession: (testId) =>
    request(`/api/testing/${testId}/sync`, { method: 'POST' }),
  getPointsSystems: () => request('/api/championships/points-systems'),
  getCommandCenter: (careerId = null) =>
    request(`/api/championships/command-center${careerId ? `?career_id=${encodeURIComponent(careerId)}` : ''}`),
  listChampionships: () => request('/api/championships'),
  createChampionship: (body) =>
    request('/api/championships', { method: 'POST', body: JSON.stringify(body) }),
  getChampionship: (id) => request(`/api/championships/${id}`),
  relinkChampionshipPaints: (id) =>
    request(`/api/championships/${id}/relink-paints`, { method: 'POST' }),
  deleteChampionship: (id) =>
    request(`/api/championships/${id}`, { method: 'DELETE' }),
  getWeekend: (roundId) => request(`/api/weekend/${roundId}`),
  launchPractice: (roundId, body = { launch_iracing_ui: true, start_watcher: true }) =>
    request(`/api/weekend/${roundId}/launch-practice`, {
      method: 'POST',
      body: JSON.stringify(body),
    }),
  syncPractice: (roundId, body = {}) =>
    request(`/api/weekend/${roundId}/sync-practice`, {
      method: 'POST',
      body: JSON.stringify(body),
    }),
  skipPractice: (roundId, body = {}) =>
    request(`/api/weekend/${roundId}/skip-practice`, {
      method: 'POST',
      body: JSON.stringify(body),
    }),
  launchQuali: (roundId, body = { launch_iracing_ui: true, start_watcher: true }) =>
    request(`/api/weekend/${roundId}/launch-quali`, {
      method: 'POST',
      body: JSON.stringify(body),
    }),
  syncQuali: (roundId, body = {}) =>
    request(`/api/weekend/${roundId}/sync-quali`, {
      method: 'POST',
      body: JSON.stringify(body),
    }),
  setAiOverride: (roundId, body) =>
    request(`/api/weekend/${roundId}/ai-override`, {
      method: 'POST',
      body: JSON.stringify(body),
    }),
  launchRace: (roundId, body = { launch_iracing_ui: true, start_watcher: true }) =>
    request(`/api/weekend/${roundId}/launch-race`, {
      method: 'POST',
      body: JSON.stringify(body),
    }),
  syncRace: (roundId, body = {}) =>
    request(`/api/weekend/${roundId}/sync-race`, {
      method: 'POST',
      body: JSON.stringify(body),
    }),
  confirmResults: (roundId) =>
    request(`/api/weekend/${roundId}/confirm-results`, { method: 'POST' }),
  discardResults: (roundId) =>
    request(`/api/weekend/${roundId}/discard-results`, { method: 'POST' }),
  swapRoundTrack: (roundId, trackId) =>
    request(`/api/weekend/${roundId}/swap-track`, {
      method: 'POST',
      body: JSON.stringify({ track_id: trackId }),
    }),
  skipRoundDns: (roundId) =>
    request(`/api/weekend/${roundId}/skip-dns`, { method: 'POST' }),
  devSimulateRound: (roundId, body) =>
    request(`/api/weekend/${roundId}/dev-simulate`, {
      method: 'POST',
      body: JSON.stringify(body),
    }),
  // Career Mode V1
  listCareerProfiles: () => request('/api/career/profiles'),
  createCareerProfile: (body) =>
    request('/api/career/profiles', { method: 'POST', body: JSON.stringify(body) }),
  deleteCareerProfile: (careerId) =>
    request(`/api/career/profiles/${careerId}`, { method: 'DELETE' }),
  getCareerHub: (careerId) => request(`/api/career/profiles/${careerId}`),
  getCareerDealership: (params = {}) => {
    const q = new URLSearchParams(params).toString()
    return request(`/api/career/dealership${q ? `?${q}` : ''}`)
  },
  buyCareerCar: (careerId, carId) =>
    request(`/api/career/profiles/${careerId}/buy-car`, {
      method: 'POST',
      body: JSON.stringify({ car_id: carId }),
    }),
  sellCareerCar: (careerId, carId) =>
    request(`/api/career/profiles/${careerId}/sell-car`, {
      method: 'POST',
      body: JSON.stringify({ car_id: carId }),
    }),
  signCareerSponsor: (careerId, sponsorId) =>
    request(`/api/career/profiles/${careerId}/sponsors/${sponsorId}/sign`, {
      method: 'POST',
    }),
  declineCareerSponsor: (careerId, sponsorId) =>
    request(`/api/career/profiles/${careerId}/sponsors/${sponsorId}/decline`, {
      method: 'POST',
    }),
  acceptCareerOffer: (careerId, offerId, body = {}) =>
    request(`/api/career/profiles/${careerId}/offers/${offerId}/accept`, {
      method: 'POST',
      body: JSON.stringify(body),
    }),
  declineCareerOffer: (careerId, offerId) =>
    request(`/api/career/profiles/${careerId}/offers/${offerId}/decline`, {
      method: 'POST',
    }),
  advanceCareerYear: (careerId) =>
    request(`/api/career/profiles/${careerId}/advance-year`, { method: 'POST' }),
  launchTestInvite: (inviteId) =>
    request(`/api/career/test-invites/${inviteId}/launch`, { method: 'POST' }),
  syncTestInvite: (inviteId) =>
    request(`/api/career/test-invites/${inviteId}/sync`, { method: 'POST' }),
  getWorldRacing: (careerId, params = {}) => {
    const q = new URLSearchParams(params).toString()
    return request(`/api/career/profiles/${careerId}/world${q ? `?${q}` : ''}`)
  },
  getWorldDriver: (careerId, driverId) =>
    request(`/api/career/profiles/${careerId}/world/drivers/${driverId}`),
  getCareerCalendar: (careerId, params = {}) => {
    const q = new URLSearchParams(params).toString()
    return request(`/api/career/profiles/${careerId}/calendar${q ? `?${q}` : ''}`)
  },
  advanceCareerDate: (careerId) =>
    request(`/api/career/profiles/${careerId}/advance-date`, { method: 'POST' }),
  scheduleEvalTest: (careerId, body) =>
    request(`/api/career/profiles/${careerId}/schedule-eval-test`, {
      method: 'POST',
      body: JSON.stringify(body),
    }),
  enterWildcardRace: (careerId, body) =>
    request(`/api/career/profiles/${careerId}/enter-wildcard`, {
      method: 'POST',
      body: JSON.stringify(body),
    }),
  joinSeriesMidseason: (careerId, body) =>
    request(`/api/career/profiles/${careerId}/join-midseason`, {
      method: 'POST',
      body: JSON.stringify(body),
    }),
  bookTrackDay: (careerId, body) =>
    request(`/api/career/profiles/${careerId}/book-track-day`, {
      method: 'POST',
      body: JSON.stringify(body),
    }),
  getDriverStats: () => request('/api/driver-stats'),
  getSkillLapCurve: (carId, trackId) =>
    request(`/api/driver-stats/curve?car_id=${encodeURIComponent(carId)}&track_id=${encodeURIComponent(trackId)}`),
  listMarqueeEvents: () => request('/api/marquee/events'),
  previewMarqueeEvent: (eventKey, params = {}) => {
    const q = new URLSearchParams(params).toString()
    return request(`/api/marquee/events/${encodeURIComponent(eventKey)}/preview${q ? `?${q}` : ''}`)
  },
  startMarqueeEvent: (eventKey, body) =>
    request(`/api/marquee/events/${encodeURIComponent(eventKey)}/start`, {
      method: 'POST',
      body: JSON.stringify(body),
    }),
}
