export type Category = 'movie' | 'music' | 'book' | 'activity'
export type Mood = 'happy' | 'sad' | 'stressed' | 'excited' | 'neutral' | 'angry'
export type SelectedState = 'happy' | 'sad' | 'tired' | 'angry' | 'confident' | 'excited' | 'calm' | 'overloaded'
export interface GuestSession {
  userId: string
  token: string
  expiresAt: string
}
export interface Profile {
  userId: string
  favoriteGenres: string[]
  dislikedGenres: string[]
  favoriteCategories: Category[]
  updatedAt: string
}
export type ProfilePatch = Partial<
  Pick<Profile, 'favoriteGenres' | 'dislikedGenres' | 'favoriteCategories'>
>
export interface CheckInRequest {
  text: string
  emoji: string
  goal?: Goal
  state?: SelectedState
  voiceInputId?: string
}
export interface Analysis {
  mood: Mood
  energy: number
  valence: number
  themes: string[]
  confidence: number
  wantedCategories?: Category[]
  excludedCategories?: Category[]
  distributions?: Record<string, number[]>
  uncertain?: boolean
  heuristicMetrics?: boolean
  modelVersion?: string
  intentSource?: string
  fusionWeights?: Partial<Record<'text' | 'voice', number>> | null
}
export interface MoodEntry {
  id: string
  text: string
  emoji: string
  analysis: Analysis
  analysisMode: string
  createdAt: string
  goal?: Goal
  state?: SelectedState
}
export interface CatalogItem {
  id: string
  sourceId: string
  title: string
  category: Category
  tags: string[]
  energy: number
  moodTags: Mood[]
  externalUrl: string | null
  source?: string
}
export interface Recommendation {
  id: string
  item: CatalogItem
  score: number
  explanation: string
  reasons: { type: 'request' | 'profile' | 'goal' | 'energy' | 'novelty'; basis: string; text: string }[]
  components: {
    moodMatch: number
    preferenceMatch: number
    contextMatch: number
    novelty: number
  }
}
export interface CheckInResponse {
  moodEntry: MoodEntry
  recommendations: Recommendation[]
  categoryCounts: Partial<Record<Category, number>>
  hasMore: boolean
  catalogStatus?: 'live' | 'cached' | 'partial' | 'unavailable' | 'local'
}
export interface RecommendationPage {
  items: Recommendation[]
  total: number
  hasMore: boolean
}
export interface AnalysisFeedbackRequest {
  verdict: 'confirmed' | 'corrected'
  mood?: Mood
  wantedCategories?: Category[]
  excludedCategories?: Category[]
}
export interface AnalysisFeedbackResponse extends AnalysisFeedbackRequest {
  id: string
  moodEntryId: string
  mood: Mood
  source: string
  createdAt: string
}
export interface HistoryResponse {
  page: number
  pageSize: number
  total: number
  items: MoodEntry[]
}
export interface FeedbackRequest {
  recommendationId: string
  rating: 1 | -1
}
export interface FeedbackResponse extends FeedbackRequest {
  id: string
  createdAt: string
}
export interface AudioFeatures {
  durationSeconds: number
  sampleRate: number
  rms: number
  peakAmplitude: number
  dominantFrequencyHz: number
  spectralCentroidHz: number
}
export interface VoiceInput {
  id: string
  transcript: string
  probabilities: number[] | null
  features: AudioFeatures
  modelVersion: string
  asrVersion: string
  status: 'ok' | 'insufficient_data'
}
export interface Health {
  status: string
  database: string
  python: { status: string; textAnalysisMode: string; version: string; reviewModel?: string | null } | null
}
export interface ProblemDetails {
  title?: string
  detail?: string
  status?: number
  traceId?: string
}
export type Goal = 'support' | 'change'

export * from './feedback'
