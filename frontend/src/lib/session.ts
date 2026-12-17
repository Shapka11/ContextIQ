import type { GuestSession } from '../types/api'
type StoredSession = GuestSession & { email?: string; customOptions?: Record<string, string> }

const key = 'contextiq.session'
export const sessionStore = {
  get(): StoredSession | null {
    try {
      const raw: unknown = JSON.parse(localStorage.getItem(key) ?? 'null')
      if (
        raw &&
        typeof raw === 'object' &&
        'token' in raw &&
        typeof raw.token === 'string' &&
        'userId' in raw &&
        typeof raw.userId === 'string' &&
        'expiresAt' in raw &&
        typeof raw.expiresAt === 'string' &&
        Date.parse(raw.expiresAt) > Date.now()
      )
        return raw as StoredSession
    } catch {
      return null
    }
    return null
  },
  set(value: StoredSession) {
    localStorage.setItem(key, JSON.stringify(value))
    window.dispatchEvent(new Event('session-change'))
  },
  clear() {
    localStorage.removeItem(key)
    window.dispatchEvent(new Event('session-change'))
  },
}
