import type { AudioFeatures, CatalogItem, CheckInRequest, CheckInResponse, FeedbackRequest, FeedbackResponse, GuestSession, Health, HistoryResponse, Profile, ProfilePatch, VoiceInput } from '../types/api'
import { http } from './http'

export const sessionApi = { create: () => http<GuestSession>('/api/sessions/guest', { method: 'POST' }) }
export const profileApi = {
  get: (signal?: AbortSignal) => http<Profile>('/api/profile', { signal }),
  patch: (input: ProfilePatch) => http<Profile>('/api/profile', { method: 'PATCH', body: JSON.stringify(input) }),
  delete: () => http<void>('/api/profile', { method: 'DELETE' }),
}
export const moodApi = {
  checkin: (input: CheckInRequest, signal?: AbortSignal) => http<CheckInResponse>('/api/checkins', { method: 'POST', body: JSON.stringify(input), signal }),
}
export const audioApi = {
  voice: (file: Blob, signal?: AbortSignal) => {
    const body = new FormData()
    body.append('file', file, 'voice.wav')
    return http<VoiceInput>('/api/audio/voice', { method: 'POST', body, signal })
  },
  analyze: (file: Blob, signal?: AbortSignal) => {
    const body = new FormData()
    body.append('file', file, 'recording.wav')
    return http<AudioFeatures>('/api/audio/analyze', { method: 'POST', body, signal })
  },
}
export const recommendationApi = { catalog: (signal?: AbortSignal) => http<CatalogItem[]>('/api/catalog', { signal }) }
export const feedbackApi = { save: (input: FeedbackRequest) => http<FeedbackResponse>('/api/feedback', { method: 'POST', body: JSON.stringify(input) }) }
export const historyApi = { page: (page = 1, pageSize = 100, signal?: AbortSignal) => http<HistoryResponse>(`/api/history?page=${page}&pageSize=${pageSize}`, { signal }) }
export const healthApi = { get: (signal?: AbortSignal) => http<Health>('/api/health', { signal }) }
