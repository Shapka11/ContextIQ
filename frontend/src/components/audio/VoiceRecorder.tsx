import { useEffect, useRef } from 'react'
import { useMutation } from '@tanstack/react-query'
import { useAudioRecorder } from '../../hooks/useAudioRecorder'
import { audioApi } from '../../api'
import type { VoiceInput } from '../../types/api'
import { Button } from '../ui/button'
import { ErrorState } from '../ui/states'
import { moods } from '../../lib/utils'
const voiceMoods = ['happy', 'sad', 'angry', 'neutral'] as const

export function VoiceRecorder({ onResult, disabled, onBusyChange, onNewRecording }: {
  onResult: (value: VoiceInput) => void; disabled: boolean; onBusyChange: (value: boolean) => void; onNewRecording: () => void
}) {
  const controller = useRef<AbortController | null>(null)
  const mutation = useMutation({
    onMutate: () => onBusyChange(true),
    mutationFn: (blob: Blob) => {
      onNewRecording()
      controller.current?.abort()
      controller.current = new AbortController()
      return audioApi.voice(blob, controller.current.signal)
    },
    onSuccess: (value) => { if (value.status === 'ok') onResult(value) },
  })
  const recorder = useAudioRecorder(blob => mutation.mutate(blob))
  useEffect(() => { onBusyChange(recorder.recording || recorder.starting || mutation.isPending) }, [recorder.recording, recorder.starting, mutation.isPending, onBusyChange])
  useEffect(() => () => { controller.current?.abort(); onBusyChange(false) }, [onBusyChange])
  const probabilities = mutation.data?.probabilities
  const strongest = probabilities ? Math.max(...probabilities) : 0
  const voiceMood = probabilities ? voiceMoods[probabilities.indexOf(strongest)] : undefined
  return <div className="audio-recorder panel">
    <h3>Расскажи голосом</h3>
    <p className="field-hint">Запиши, что чувствуешь и чего хочется. После остановки появится расшифровка — её можно исправить. До 120 секунд.</p>
    <div className="record-controls">
      <Button type="button" variant="secondary" disabled={disabled || mutation.isPending || recorder.starting}
        onClick={() => { if (recorder.recording) recorder.stop(); else { onNewRecording(); mutation.reset(); void recorder.start() } }}>
        {recorder.recording ? `Остановить · ${Math.floor(recorder.seconds)} с` : 'Записать голос'}
      </Button>
      <label className="button">Загрузить WAV<input type="file" accept=".wav,audio/wav" aria-label="Загрузить голосовой WAV"
        disabled={disabled || mutation.isPending || recorder.recording || recorder.starting} onChange={(event) => {
          const file = event.target.files?.[0]
          if (file) mutation.mutate(file)
          event.target.value = ''
        }} /></label>
    </div>
    {recorder.error && <p role="alert">{recorder.error}</p>}
    {recorder.result && <>
      <audio controls src={recorder.result.url} aria-label="Прослушать голос" />
      {mutation.isError && <Button type="button" disabled={disabled || recorder.recording || recorder.starting}
        onClick={() => mutation.mutate(recorder.result!.blob)}>Повторить распознавание</Button>}
    </>}
    {mutation.isPending && <div className="voice-processing" role="status">Распознаём речь и анализируем звучание… <button type="button" onClick={() => controller.current?.abort()}>Отменить</button></div>}
    {mutation.isError && <ErrorState error={mutation.error} />}
    {mutation.data?.status === 'insufficient_data' && <p role="status">Недостаточно речи для анализа. Запиши короткую фразу в тихом месте.</p>}
    {mutation.data?.status === 'ok' && <>
      <div className="voice-result" role="status"><strong>Расшифровка готова</strong>
        <p>Проверь и при необходимости исправь текст выше перед подбором.</p>
        <span>{voiceMood && strongest >= .5 ? `По голосу: ${moods[voiceMood].label.toLowerCase()} настроение — ${Math.round(strongest * 100)}%.` : 'Эмоция по голосу не определена.'}</span>
      </div>
    </>}
  </div>
}
