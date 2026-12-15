import { useState } from 'react'
import { useMutation } from '@tanstack/react-query'
import { Brand } from '../components/layout/Brand'
import { Button } from '../components/ui/button'
import { http, ApiError } from '../api/http'
import { sessionApi } from '../api'
import { sessionStore } from '../lib/session'
import { useAudioRecorder } from '../hooks/useAudioRecorder'
import './reviews.css'

const tones = { mostly_positive: 'Скорее положительная', mostly_negative: 'Скорее отрицательная', positive: 'Положительная', negative: 'Отрицательная', neutral: 'Нейтральная', mixed: 'Смешанная', undetermined: 'Не определена' }
const kinds = { comparison: 'Сравнение', complaint: 'Жалоба', suggestion: 'Предложение', thanks: 'Благодарность', question: 'Вопрос', other: 'Другое' }
const emotions = { happy: 'Радость', angry: 'Гнев', sad: 'Грусть', neutral: 'Спокойствие', excited: 'Воодушевление', stressed: 'Напряжение' }

const categories = {
  praise: 'Что понравилось',
  problem: 'Проблема',
  reservation: 'Оговорка',
  qualifiedPraise: 'Сдержанная похвала',
  advantage: 'Сравнение в вашу пользу',
  disadvantage: 'Сравнение не в вашу пользу',
  resolution: 'Что удалось исправить',
}

function describeTone(review: Review) {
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

type Review = {
  evidence?: { category: keyof typeof categories, quote: string }[]
  text: string
  sentiment: keyof typeof tones
  kinds: (keyof typeof kinds)[]
  priority: 'high' | 'normal'
  priorityReason: string | null
  emotion: keyof typeof emotions | null
  modelVersion: string | null
}

async function analyze(input: string | Blob) {
  if (!sessionStore.get()) sessionStore.set(await sessionApi.create())
  if (typeof input === 'string') {
    return http<Review>('/api/reviews/text', { method: 'POST', body: JSON.stringify({ text: input }) })
  }
  const body = new FormData()
  body.append('file', input, 'review.wav')
  return http<Review>('/api/reviews/voice', { method: 'POST', body })
}

export default function ReviewsPage() {
  const [mode, setMode] = useState<'text' | 'voice'>('text')
  const [text, setText] = useState('')
  const [audio, setAudio] = useState<Blob | null>(null)
  const [filename, setFilename] = useState('')
  const analysis = useMutation({ mutationFn: analyze })
  const recorder = useAudioRecorder(blob => {
    setAudio(blob)
    setFilename('Запись с микрофона')
  })
  const busy = analysis.isPending || recorder.recording || recorder.starting
  const result = analysis.data

  return <main className="reviews">
    <header><Brand /></header>
    <h1>Анализ отзыва</h1>
    <p className="reviews-intro">Определите тональность обращения и приоритет ответа.</p>
    <div className="reviews-grid">
      <section className="panel review-card">
        <h2>Отзыв</h2>
        <div className="review-switch" role="group" aria-label="Формат отзыва">
          {(['text', 'voice'] as const).map(value => <button key={value} type="button"
            aria-pressed={mode === value} disabled={busy} onClick={() => { setMode(value); analysis.reset() }}>
            {value === 'text' ? 'Текст' : 'Голос'}
          </button>)}
        </div>
        {mode === 'text' ? <label>Текст отзыва
          <textarea maxLength={8000} rows={6} disabled={busy} value={text}
            placeholder="Например, после обновления касса не принимает оплату."
            onChange={event => { setText(event.target.value); analysis.reset() }} />
        </label> : <>
          <p className="field-hint">Запишите отзыв или выберите PCM WAV до 120 секунд и 20 МиБ.</p>
          <div className="record-controls">
            <Button variant="secondary" disabled={recorder.starting || analysis.isPending} onClick={() => {
              if (recorder.recording) recorder.stop()
              else { analysis.reset(); setAudio(null); setFilename(''); void recorder.start() }
            }}>{recorder.recording ? `Остановить · ${recorder.seconds} с` : 'Записать с микрофона'}</Button>
            <label>Загрузить WAV
              <input aria-label="Загрузить WAV" type="file" accept=".wav,audio/wav" disabled={busy}
                onChange={event => {
                  const file = event.target.files?.[0]
                  if (file) { setAudio(file); setFilename(file.name); analysis.reset() }
                  event.target.value = ''
                }} />
            </label>
          </div>
          {recorder.error && <p role="alert">{recorder.error}</p>}
          {filename && <p>{filename}</p>}
          {audio && audio === recorder.result?.blob && <audio controls src={recorder.result.url} />}
        </>}
        <Button className="review-submit" disabled={busy || (mode === 'text' ? !text.trim() : !audio)}
          onClick={() => {
            if (mode === 'text') analysis.mutate(text.trim())
            else if (audio) analysis.mutate(audio)
          }}>{analysis.isPending ? 'Идёт анализ…' : 'Проанализировать'}</Button>
        {analysis.error && <p role="alert">{analysis.error instanceof ApiError && analysis.error.status === 422 && mode === 'voice'
          ? 'Не удалось прочитать запись или распознать речь. Проверьте формат WAV и попробуйте ещё раз.'
          : analysis.error.message}</p>}
      </section>
      <section className="panel review-card" aria-live="polite">
        <h2>Результат</h2>
        {result ? <>
          <dl>
            <dt>Тональность</dt><dd>{describeTone(result)}</dd>
            {!!result.evidence?.length && <><dt>Что повлияло на оценку</dt>
              <dd className="review-evidence">{result.evidence.map(({ category, quote }, index) =>
                <div key={index} data-category={category}><strong>{categories[category]}</strong>«{quote}»</div>
              )}</dd></>}
            {mode === 'text' && result.sentiment === 'mixed' && <><dt>Эмоциональная окраска текста</dt><dd>Смешанные чувства</dd></>}
            {(mode === 'voice' || (result.emotion && !['mixed', 'mostly_positive', 'mostly_negative'].includes(result.sentiment) && !result.evidence?.some(item => ['reservation', 'qualifiedPraise'].includes(item.category)))) && <><dt>Эмоциональная окраска {mode === 'voice' ? 'записи' : 'текста'}</dt>
              <dd>{result.emotion ? emotions[result.emotion] : 'Не определена уверенно'}</dd></>}
            <dt>Тип обращения</dt><dd>{result.kinds.map(kind => kinds[kind]).join(' · ')}</dd>
            <dt>Приоритет ответа</dt><dd>{result.priority === 'high' ? 'Высокий' : 'Обычный'}</dd>
          </dl>
          {result.priorityReason && <p className="review-reason">{result.priorityReason}</p>}
          {mode === 'voice' && <><h3>Расшифровка</h3><p className="review-transcript">{result.text}</p></>}
        </> : <p className="field-hint">{analysis.isPending ? 'Обрабатываем отзыв…' : 'Здесь появится разбор отправленного отзыва.'}</p>}
      </section>
    </div>
  </main>
}
