import { Sparkles } from 'lucide-react'
import { percent } from '../../lib/utils'

export function RecommendationExplanation({ text }: { text: string }) {
  const match =
    /^Настроение: (\d+\.\d+); предпочтения: (\d+\.\d+); контекст: (\d+\.\d+); новизна: (\d+\.\d+)\.$/.exec(
      text,
    )
  const values = match?.slice(1).map(Number)
  const valid = values?.every((value) => value >= 0 && value <= 1)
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
      {valid && values ? (
        <>
          <ul className="recommendation-reasons">
            {values[1] > .5 && <li>Есть совпадение с интересами из твоего профиля.</li>}
            <li>Учтены настроение, цель подбора и контекст запроса.</li>
            {values[3] === 1 && <li>Эта карточка ещё не попадала в твои подборки.</li>}
          </ul>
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
        </>
      ) : (
        <p>{text}</p>
      )}
    </div>
  )
}
