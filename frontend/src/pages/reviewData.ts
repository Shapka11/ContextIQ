import { http } from '../api/http'
import { sessionApi } from '../api'
import { sessionStore } from '../lib/session'
export type Product = { id: string, name: string, count: number }
export type Row = { id: string, source: string, createdAt: string, result: Review }
export const tones = { very_positive: "Крайне положительная", very_negative: "Крайне отрицательная", mostly_positive: 'Скорее положительная', mostly_negative: 'Скорее отрицательная', positive: 'Положительная', negative: 'Отрицательная', neutral: 'Нейтральная', mixed: 'Смешанная', undetermined: 'Не определена' }
export const kinds = { comparison: 'Сравнение', complaint: 'Жалоба', suggestion: 'Предложение', thanks: 'Благодарность', question: 'Вопрос', other: 'Другое' }
export const emotions = { happy: 'Радость', angry: 'Гнев', sad: 'Грусть', neutral: 'Спокойствие', excited: 'Воодушевление', stressed: 'Напряжение' }

export const categories = {
  possibleIrony: 'Возможная ирония · проверьте контекст',
  praise: 'Что понравилось',
  problem: 'Проблема',
  reservation: 'Оговорка',
  qualifiedPraise: 'Сдержанная похвала',
  advantage: 'Сравнение в вашу пользу',
  disadvantage: 'Сравнение не в вашу пользу',
  resolution: 'Что удалось исправить',
}

export function describeTone(review: Review) {
  const has = (category: keyof typeof categories) => review.evidence?.some(item => item.category === category)
  if (review.sentiment === 'mixed') {
    if (has('disadvantage')) return 'Смешанная · есть более привлекательная альтернатива'
    if (has('resolution')) return 'Смешанная · отмечено решение проблемы'
    if (!has('praise') && !has('problem')) return tones.mixed
    return 'Смешанная · есть и плюсы, и минусы'
  }
  if (review.sentiment === 'negative' && has('reservation') && !has('problem')) return 'Скорее отрицательная'
  if (review.sentiment === 'positive' && has('qualifiedPraise') && !has('praise')) return 'Скорее положительная'
  return tones[review.sentiment]
}

export type Review = {
  spectrum?: Record<string,number> | null
  textEmotions?: string[] | null
  emotionScores?: Partial<Record<keyof typeof emotions, number>>
  cues?: string[]
  aspects?: { name: string, sentiment: keyof typeof tones, quote: string }[]
  signal?: { durationSeconds: number, rms: number, dominantFrequencyHz: number, spectralCentroidHz: number }
  evidence?: { category: keyof typeof categories, quote: string }[]
  text: string
  sentiment: keyof typeof tones
  kinds: (keyof typeof kinds)[]
  priority: 'high' | 'normal'
  priorityReason: string | null
  emotion: keyof typeof emotions | null
  modelVersion: string | null
}

export async function analyze(input: string | Blob, productId?: string) {
  const query = productId ? '?productId=' + productId : ''
  if (!sessionStore.get()) sessionStore.set(await sessionApi.create())
  if (typeof input === 'string') {
    return http<Review>('/api/reviews/text' + query, { method: 'POST', body: JSON.stringify({ text: input }) })
  }
  const body = new FormData()
  body.append('file', input, 'review.wav')
  return http<Review>('/api/reviews/voice' + query, { method: 'POST', body })
}


// Voice can contrast with the wording. Only suppress contradictory text labels.
export function primaryEmotion(r: Review, source: string) {
  if (source === 'voice') return r.emotion
  if (r.sentiment === 'mixed' || (r.sentiment.includes('negative') && r.emotion === 'happy')
    || (r.sentiment.includes('positive') && (r.emotion === 'sad' || r.emotion === 'angry'))) return null
  return r.emotion
}
export function emotionLabel(r: Review, source: string) {
  if(source !== "voice" && r.textEmotions) return r.textEmotions.join(" · ") || "Не определена"
  const emotion = primaryEmotion(r, source)
  return emotion ? emotions[emotion] : 'Не определена'
}

export function labelsForReview(row: Row): string[] {
  return row.result.textEmotions ?? [emotionLabel(row.result,row.source)]
}
