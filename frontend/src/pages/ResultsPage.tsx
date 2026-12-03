import { useState } from 'react'
import { useMutation, useQueryClient } from '@tanstack/react-query'
import { Link } from 'react-router-dom'
import { ArrowRight, Sparkles, Zap } from 'lucide-react'
import { toast } from 'sonner'
import { moodApi } from '../api'
import type { Category, CheckInResponse, Goal, Mood } from '../types/api'
import { categories, moods, percent, tagLabel, selectedStates } from '../lib/utils'
import { RecommendationCard } from '../components/recommendations/RecommendationCard'
import { Button } from '../components/ui/button'
import { EmptyState, ErrorState } from '../components/ui/states'
export default function ResultsPage() {
  const client = useQueryClient()
  const result = client.getQueryData<CheckInResponse>(['result'])
  const goal = client.getQueryData<Goal>(['goal'])
  const [category, setCategory] = useState<Category | 'all'>('all')
  const [recommendations, setRecommendations] = useState(result?.recommendations ?? [])
  const [offsets, setOffsets] = useState<Record<Category | 'all', number>>(() => ({
    all: result?.recommendations.length ?? 0,
    movie: result?.recommendations.filter(value => value.item.category === 'movie').length ?? 0,
    music: result?.recommendations.filter(value => value.item.category === 'music').length ?? 0,
    book: result?.recommendations.filter(value => value.item.category === 'book').length ?? 0,
    activity: result?.recommendations.filter(value => value.item.category === 'activity').length ?? 0,
  }))
  const [editing, setEditing] = useState(false)
  const [correctedMood, setCorrectedMood] = useState<Mood>(result?.moodEntry.analysis.mood ?? 'neutral')
  const [wanted, setWanted] = useState<Category[]>(result?.moodEntry.analysis.wantedCategories ?? [])
  const [excluded, setExcluded] = useState<Category[]>(result?.moodEntry.analysis.excludedCategories ?? [])
  const analysisFeedback = useMutation({
    mutationFn: (verdict: 'confirmed' | 'corrected') => moodApi.feedback(result!.moodEntry.id, verdict === 'confirmed'
      ? { verdict }
      : { verdict, mood: correctedMood, wantedCategories: wanted, excludedCategories: excluded }),
    onSuccess: () => { setEditing(false); toast.success('Оценка анализа сохранена.') },
  })
  const more = useMutation({
    mutationFn: (view: Category | 'all') => moodApi.more(result!.moodEntry.id,
      offsets[view],
      view === 'all' ? undefined : view),
    onSuccess: (page, view) => {
      setOffsets(current => ({ ...current, [view]: current[view] + page.items.length }))
      setRecommendations(current => {
        const known = new Set(current.map(value => value.id))
        return [...current, ...page.items.filter(value => !known.has(value.id))]
      })
    },
  })
  if (!result)
    return (
      <EmptyState
        title="Сначала расскажи о настроении"
        text="После анализа здесь появится твоя подборка."
      >
        <Button asChild>
          <Link to="/dashboard">
            К сканеру настроения <ArrowRight size={16} />
          </Link>
        </Button>
      </EmptyState>
    )
  const { moodEntry } = result
  const { analysis } = moodEntry
  const selected = moodEntry.state ? selectedStates[moodEntry.state] : undefined
  const mood = selected ?? moods[analysis.mood]
  const uncertain = !selected && analysis.uncertain
  const effectiveGoal = moodEntry.goal ?? goal ?? 'support'
  const emotionKeys = ['happy', 'sad', 'angry', 'neutral'] as const
  const branches = analysis.distributions
  const conflicting = branches?.text && branches?.voice &&
    branches.text.indexOf(Math.max(...branches.text)) !== branches.voice.indexOf(Math.max(...branches.voice))
  return (
    <>
      <div className="page-heading">
        <span className="eyebrow">ТВОЯ ПОДБОРКА</span>
        <h1>
          Под <span className="gradient-text">твоё настроение.</span>
        </h1>
        <p>Музыка, фильмы, книги и занятия с учётом твоего запроса.</p>
      </div>
      <section className="vibe-banner">
        <div className="vibe-mood-emoji">{uncertain ? '🤔' : mood.emoji}</div>
        <div className="vibe-summary">
          <span className="eyebrow">
            <Sparkles size={13} /> {selected ? 'ТВОЙ ВЫБОР' : 'АНАЛИЗ НАСТРОЕНИЯ'}
          </span>
          <h2>{uncertain ? 'Настроение не определено' : mood.label}</h2>
          <p>
            {selected ? 'Состояние выбрано тобой.' : `По ${analysis.distributions?.voice ? 'тексту и голосу' : 'тексту'}. ${uncertain ? 'Максимальная оценка' : 'Уверенность'} — ${percent(analysis.confidence)}.`}
          </p>
          {!selected && uncertain && conflicting && <p>Текст и голос дают разные оценки.</p>}
          <div className="tags">
            {analysis.themes.map((theme) => (
              <span key={theme}>{tagLabel(theme)}</span>
            ))}
          </div>
        </div>
        <div className="vibe-stats">
          <span>
            <Zap size={16} /> Энергия <strong>{percent(analysis.energy)}</strong>
          </span>
          <div className="energy-track">
            <i style={{ width: percent(analysis.energy) }} />
          </div>
          <span>
            Твой ориентир{' '}
            <strong>{effectiveGoal === 'change' ? 'Изменить настроение' : 'Поддержать настроение'}</strong>
          </span>
        </div>
      </section>
      <section className="request-context panel" aria-label="Контекст подбора">
        {moodEntry.text && <p className="request-quote">«{moodEntry.text}»</p>}
        {!!analysis.wantedCategories?.length && <p><strong>Хочется:</strong> {analysis.wantedCategories.map(value => categories[value]).join(', ')}</p>}
        {!!analysis.excludedCategories?.length && <p><strong>Не предлагать:</strong> {analysis.excludedCategories.map(value => categories[value]).join(', ')}</p>}
        {!analysis.wantedCategories?.length && <p>Категории — по интересам из профиля.</p>}
      </section>
      <section className="analysis-feedback panel" aria-label="Оценка анализа">
        <strong>Анализ верный?</strong>
        <div>
          <Button size="sm" disabled={analysisFeedback.isPending} onClick={() => analysisFeedback.mutate('confirmed')}>Верно</Button>
          <Button size="sm" variant="secondary" disabled={analysisFeedback.isPending} onClick={() => setEditing(value => !value)}>Исправить</Button>
        </div>
        {editing && <div className="analysis-editor">
          <label>Эмоция
            <select value={correctedMood} onChange={event => setCorrectedMood(event.target.value as Mood)}>
              {Object.entries(moods).map(([value, item]) => <option key={value} value={value}>{item.label}</option>)}
            </select>
          </label>
          <fieldset><legend>Хочется</legend>{Object.entries(categories).map(([value, label]) => <label key={value}>
            <input type="checkbox" checked={wanted.includes(value as Category)} onChange={() => {
              const next = value as Category
              setWanted(items => items.includes(next) ? items.filter(item => item !== next) : [...items, next])
              setExcluded(items => items.filter(item => item !== next))
            }} /> {label}
          </label>)}</fieldset>
          <fieldset><legend>Не предлагать</legend>{Object.entries(categories).map(([value, label]) => <label key={value}>
            <input type="checkbox" checked={excluded.includes(value as Category)} onChange={() => {
              const next = value as Category
              setExcluded(items => items.includes(next) ? items.filter(item => item !== next) : [...items, next])
              setWanted(items => items.filter(item => item !== next))
            }} /> {label}
          </label>)}</fieldset>
          <Button size="sm" disabled={analysisFeedback.isPending} onClick={() => analysisFeedback.mutate('corrected')}>Сохранить исправление</Button>
        </div>}
        {analysisFeedback.isError && <ErrorState error={analysisFeedback.error} />}
      </section>
      {(result.catalogStatus === 'unavailable' || result.catalogStatus === 'partial') && <p className="field-hint">Часть внешних источников сейчас недоступна. Для них использована локальная подборка.</p>}
      <details className="analysis-details">
        <summary>Как получен анализ</summary>
        <p>{moodEntry.analysisMode === 'local' ? 'Текст и голос анализируются локальными моделями. Эмодзи — явный выбор состояния.' : 'Сохранённый результат предыдущей версии анализа.'}</p>
        {Object.entries(analysis.distributions ?? {}).filter(([source]) => source !== 'selection').map(([source, values]) => <div className="analysis-source" key={source}>
          <strong>{source === 'text' ? 'По тексту' : 'По звучанию голоса'}</strong>
          {emotionKeys.map((key, index) => <div className="probability-row" key={key}>
            <span>{moods[key].label}</span><meter min="0" max="1" value={values[index] ?? 0} aria-label={`${source === 'text' ? 'Текст' : 'Голос'}: ${moods[key].label}`} /><span>{percent(values[index] ?? 0)}</span>
          </div>)}
        </div>)}
        {!selected && branches?.text && branches?.voice && analysis.fusionWeights && <p>
          Вклад текста — {percent(analysis.fusionWeights.text ?? 0)}, голоса — {percent(analysis.fusionWeights.voice ?? 0)}.
        </p>}
        {analysis.intentSource === 'explicit_text' && <p>Учтены пожелания и исключения из текста.</p>}
        {analysis.modelVersion && <small>Версия анализа: {analysis.modelVersion}</small>}
      </details>
      <div className="results-toolbar">
        <div className="filter-tabs" aria-label="Категории рекомендаций">
          {(['all', ...Object.keys(categories)] as (Category | 'all')[]).map((value) => (
            <button
              key={value}
              aria-pressed={category === value}
              className={category === value ? 'active' : ''}
              onClick={() => setCategory(value)}
            >
              {value === 'all' ? 'Всё для тебя' : categories[value]}
            </button>
          ))}
        </div>
        <span className="subtle-label">
          {(category === 'all' ? Object.values(result.categoryCounts).reduce((sum, value) => sum + (value ?? 0), 0) : result.categoryCounts[category] ?? 0)}{' '}
          В ПОДБОРКЕ
        </span>
      </div>
      {offsets[category] <
        (category === 'all' ? Object.values(result.categoryCounts).reduce((sum, value) => sum + (value ?? 0), 0) : result.categoryCounts[category] ?? 0) &&
        <div className="load-more"><Button variant="secondary" disabled={more.isPending} onClick={() => more.mutate(category)}>
          {more.isPending ? 'Загружаем…' : 'Показать ещё'}
        </Button></div>}
      {more.isError && <ErrorState error={more.error} />}
      <div className="recommendation-grid">
        {recommendations
          .filter((r) => category === 'all' || r.item.category === category)
          .map((recommendation, i) => (
            <RecommendationCard key={recommendation.id} recommendation={recommendation} index={i} />
          ))}
      </div>
      {!recommendations.some((r) => category === 'all' || r.item.category === category) && (
        <EmptyState
          title="В этой категории пока нет рекомендаций"
          text="Посмотри другие категории."
        />
      )}
      <div className="result-bottom">
        <p>Хочется чего-то другого?</p>
        <Button asChild variant="secondary">
          <Link to="/dashboard">
            Новый чек-ин <ArrowRight size={16} />
          </Link>
        </Button>
      </div>
    </>
  )
}
