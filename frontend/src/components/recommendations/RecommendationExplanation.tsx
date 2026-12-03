import { Sparkles } from 'lucide-react'
import { percent } from '../../lib/utils'
import type { Recommendation } from '../../types/api'

export function RecommendationExplanation({ reasons, components }: Pick<Recommendation, 'reasons' | 'components'>) {
  const values = [components.moodMatch, components.preferenceMatch, components.contextMatch, components.novelty]
  const labels = ['Настроение', 'Предпочтения', 'Контекст', 'Новизна']
  const descriptions = [
    'Совпадение с настроениями материала',
    'Совпадение с тегами и категориями профиля',
    'Близость энергии и совпадение тем',
    'Был ли материал в предыдущих подборках',
  ]
  return (
    <div className="explanation">
      <span>
        <Sparkles size={13} /> Почему тебе подходит
      </span>
      {reasons.length > 0 && <ul className="recommendation-reasons">
        {reasons.map(reason => <li key={`${reason.type}:${reason.basis}`}>{reason.text}</li>)}
      </ul>}
      <details>
        <summary>Подробности оценки</summary>
        <div className="explanation-metrics">
          {values.map((value, i) => (
            <div key={labels[i]} title={descriptions[i]}>
              <span>
                {labels[i]}
                <strong>{percent(value)}</strong>
              </span>
              <div className="explanation-track">
                <i style={{ width: percent(value) }} />
              </div>
            </div>
          ))}
        </div>
      </details>
    </div>
  )
}
