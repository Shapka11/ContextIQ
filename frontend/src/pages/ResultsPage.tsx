import { useState } from 'react'
import { useQueryClient } from '@tanstack/react-query'
import { Link } from 'react-router-dom'
import { ArrowRight, Sparkles, Zap } from 'lucide-react'
import type { Category, CheckInResponse, Goal } from '../types/api'
import { categories, moods, percent, tagLabel, selectedStates } from '../lib/utils'
import { RecommendationCard } from '../components/recommendations/RecommendationCard'
import { Button } from '../components/ui/button'
import { EmptyState } from '../components/ui/states'
export default function ResultsPage() {
  const client = useQueryClient()
  const result = client.getQueryData<CheckInResponse>(['result'])
  const goal = client.getQueryData<Goal>(['goal'])
  const [category, setCategory] = useState<Category | 'all'>('all')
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
  const { moodEntry, recommendations } = result
  const { analysis } = moodEntry
  const selected = moodEntry.state ? selectedStates[moodEntry.state] : undefined
  const mood = selected ?? moods[analysis.mood]
  const uncertain = !selected && analysis.uncertain
  const effectiveGoal = moodEntry.goal ?? goal ?? 'support'
  const emotionKeys = ['happy', 'sad', 'angry', 'neutral'] as const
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
            {selected ? 'Состояние выбрано тобой.' : `По ${analysis.distributions?.voice ? 'тексту и голосу' : 'тексту'}. Уверенность — ${percent(analysis.confidence)}.`}
          </p>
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
          {recommendations.filter((r) => category === 'all' || r.item.category === category).length}{' '}
          В ПОДБОРКЕ
        </span>
      </div>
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
