import { useState } from 'react'
import { useMutation } from '@tanstack/react-query'

import { Button } from '../components/ui/button'
import { ApiError } from '../api/http'


import { useAudioRecorder } from '../hooks/useAudioRecorder'
import './reviews.css'

import { analyze, emotionLabel, describeTone, categories, emotions, kinds, tones } from './reviewData'
import { Bars } from './ReviewStats'


export function Editor({ productId, saved }: { productId?: string, saved?: () => void }) {
  const [mode, setMode] = useState<'text' | 'voice'>('text')
  const [text, setText] = useState('')
  const [audio, setAudio] = useState<Blob | null>(null)
  const [filename, setFilename] = useState('')
  const analysis = useMutation({ mutationFn: (input: string | Blob) => analyze(input, productId), onSuccess: saved })
  const recorder = useAudioRecorder(blob => {
    setAudio(blob)
    setFilename('Запись с микрофона')
  })
  const busy = analysis.isPending || recorder.recording || recorder.starting
  const result = analysis.data

  return <div className="reviews-grid">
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
          {productId && <p className="saved">Сохранено в папке товара</p>}
          <dl>
            <dt>Тональность</dt><dd>{describeTone(result)}</dd>
            {!!result.evidence?.length && <><dt>Что повлияло на оценку</dt>
              <dd className="review-evidence">{result.evidence.map(({ category, quote }, index) =>
                <div key={index} data-category={category}><strong>{categories[category]}</strong>«{quote}»</div>
              )}</dd></>}
            {!!result.aspects?.length && <><dt>Характеристики товара</dt>
              <dd>{result.aspects.map((a,i) => <div className="aspect" key={i}>{a.name}<span>{tones[a.sentiment]}</span></div>)}</dd></>}
            {!!result.cues?.length && <><dt>Эмоции по словам отзыва</dt><dd>{result.cues.join(' · ')}</dd></>}
            {result.spectrum && <><dt>Эмоции в {mode==='voice'?'расшифровке':'тексте'}</dt>
              <dd>{result.textEmotions?.join(' · ') || 'Нет уверенной оценки'}
                <details><summary>Все 12 эмоций</summary>
                  <Bars entries={Object.entries(result.spectrum).sort((a,b)=>b[1]-a[1]).map(([k,v])=>[k,Math.round(v*100)])} percent />
                  <small>Независимые оценки модели. Порог выбора — 65%. Сумма может превышать 100%.</small>
                </details>
              </dd></>}
            {(mode==='voice' || !result.spectrum) && <><dt>Эмоциональная окраска {mode === 'voice' ? 'записи' : 'текста'}</dt>
            <dd>{emotionLabel(result,mode)}
              {result.emotionScores && <details><summary>Оценки модели</summary><Bars entries={Object.entries(result.emotionScores).map(([k,v]) => [emotions[k as keyof typeof emotions],Math.round(v*100)])} percent />
              <small>Оценки четырёх классов могут противоречить смыслу отзыва.</small></details>}</dd></>}
            {result.signal && <><dt>Параметры записи</dt><dd>{result.signal.durationSeconds.toFixed(1)} с · RMS {result.signal.rms.toFixed(3)} · пик спектра {Math.round(result.signal.dominantFrequencyHz)} Гц</dd></>}
            <dt>Тип обращения</dt><dd>{result.kinds.map(kind => kinds[kind]).join(' · ')}</dd>
            <dt>Приоритет ответа</dt><dd>{result.priority === 'high' ? 'Высокий' : 'Обычный'}</dd>
          </dl>
          {result.priorityReason && <p className="review-reason">{result.priorityReason}</p>}
          {mode === 'voice' && <><h3>Расшифровка</h3><p className="review-transcript">{result.text}</p></>}
        </> : <p className="field-hint">{analysis.isPending ? 'Обрабатываем отзыв…' : 'Здесь появится разбор отправленного отзыва.'}</p>}
      </section>
    </div>
}
