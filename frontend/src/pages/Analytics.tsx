import { useState } from "react";
import { ArrowUpRight, ChevronRight, CalendarDays } from "lucide-react";
import type {
  CountGroup,
  FeedbackFilters,
  Preview,
  ProjectAnalytics,
  ReviewAnalysis,
} from "../types/feedback";
import "./analytics.css";

type Open = (filters: FeedbackFilters & { feedback?: string }) => void;
type Label = { name: string; count: number; filters?: FeedbackFilters };
const tones: Record<string, string> = {
  positive: "Позитивные",
  neutral: "Нейтральные",
  mixed: "Смешанные",
  undetermined: "Не определены",
  negative: "Негативные",
};
const kinds: Record<string, string> = {
  complaint: "Жалобы",
  question: "Вопросы",
  suggestion: "Предложения",
  thanks: "Благодарности",
  comparison: "Сравнения",
  other: "Другое",
};
const emotions: Record<string, string> = {
  happy: "Радость",
  sad: "Грусть",
  angry: "Гнев",
  neutral: "Нейтральное состояние",
  joy: "Радость",
  sadness: "Грусть",
  anger: "Гнев",
  fear: "Страх",
  surprise: "Удивление",
  disgust: "Отвращение",
  calm: "Спокойствие",
  happiness: "Счастье",
};
const formats: Record<string, string> = { voice: "Голос", text: "Текст" };
export const stages: Record<string, string> = {
  queued: "В очереди",
  processing: "В обработке",
  failed: "Ошибка анализа",
  completed: "Разобрано",
};
const label = (name: string) => emotions[name.toLowerCase()] ?? name;
const words = new Intl.PluralRules("ru");
const reviews = (n: number) =>
  (({ one: "отзыв", few: "отзыва" }) as Record<string, string>)[
    words.select(n)
  ] ?? "отзывов";
const day = (date: string, long = false) =>
  new Date(date)
    .toLocaleDateString("ru", {
      timeZone: "UTC",
      day: "numeric",
      month: long ? "long" : "short",
    })
    .replace(".", "");
const pct = (n: number, total: number) => Math.round((100 * n) / total) + "%";
const number = (n: number) =>
  n > 0 && n < 0.005
    ? "<0,01"
    : n.toLocaleString("ru", {
        minimumFractionDigits: 2,
        maximumFractionDigits: 2,
      });
const sorted = <T extends Label>(items: T[]) =>
  [...items].sort((a, b) => b.count - a.count);

export function AnalyticsHeader({
  period,
  change,
  models,
  tab,
}: {
  period: string;
  change: (p: string) => void;
  models: boolean;
  tab: (models: boolean) => void;
}) {
  return (
    <header className="iq-header">
      <h1>Аналитика</h1>
      <div className="iq-tabs">
        {["Обзор", "Эмоции и модели"].map((title, i) => (
          <button
            key={title}
            aria-pressed={models === !!i}
            onClick={() => tab(!!i)}
          >
            {title}
          </button>
        ))}
      </div>
      <div className="iq-period" role="group" aria-label="Период в UTC">
        {["7", "30", "90", "custom"].map((p) => (
          <button
            key={p}
            aria-label={p === "custom" ? "Произвольный период" : undefined}
            aria-pressed={period === p}
            onClick={() => change(p)}
          >
            {p === "custom" ? <CalendarDays size={16} /> : p + " дней"}
          </button>
        ))}
      </div>
    </header>
  );
}

function Bars({
  items,
  total,
  open,
  title = label,
}: {
  items: Label[];
  total: number;
  open?: Open;
  title?: (v: string) => string;
}) {
  return (
    <div className="iq-bars">
      {items.map((row) => {
        const content = (
          <>
            <span>{title(row.name)}</span>
            <i
              className={total <= 12 ? "iq-units" : undefined}
              style={
                total <= 12
                  ? { backgroundSize: 100 / Math.max(1, total) + "% 100%" }
                  : undefined
              }
            >
              <b
                style={{ width: (100 * row.count) / Math.max(1, total) + "%" }}
              />
            </i>
            <strong>{row.count}</strong>
          </>
        );
        const filters = row.filters;
        return open && filters && row.count ? (
          <button key={row.name} onClick={() => open(filters)}>
            {content}
          </button>
        ) : (
          <div key={row.name}>{content}</div>
        );
      })}
    </div>
  );
}

function Tone({ data, open }: { data: ProjectAnalytics; open: Open }) {
  const parts = Object.keys(tones).flatMap((name) =>
    data.sentiments.filter((x) => x.name === name && x.count),
  );
  const total = data.classified.value!;
  return (
    <section>
      <h2>Тональность</h2>
      <div className="iq-tone" aria-hidden="true">
        {parts.map((g) => (
          <i key={g.name} data-tone={g.name} style={{ flex: g.count }}>
            {g.count / total >= 0.13 && pct(g.count, total)}
          </i>
        ))}
      </div>
      {parts.map((g) => (
        <button
          className="iq-tone-row"
          key={g.name}
          onClick={() => open(g.filters)}
        >
          <i data-tone={g.name} />
          {tones[g.name]}
          <span>{pct(g.count, total)}</span>
          <strong>{g.count}</strong>
        </button>
      ))}
    </section>
  );
}

function Timeline({
  daily,
  open,
  range,
}: {
  daily: ProjectAnalytics["daily"];
  open: Open;
  range: FeedbackFilters;
}) {
  const [active, setActive] = useState<number>();
  const events = new Map(daily.map((d) => [d.date.slice(0, 10), d]));
  const start = Date.parse(range.from || daily[0].date);
  const length =
    Math.ceil(
      (Date.parse(range.to || daily[daily.length - 1].date) - start) / 86400000,
    ) + (range.to ? 0 : 1);
  const stride = length <= 45 ? 1 : Math.max(7, Math.ceil(length / 90));
  const days = Array.from({ length: Math.ceil(length / stride) }, (_, i) => {
    const iso = (index: number) =>
      new Date(start + index * 86400000).toISOString().slice(0, 10);
    const date = iso(i * stride),
      end = iso(Math.min(length, (i + 1) * stride) - 1);
    if (stride === 1)
      return {
        date,
        end,
        ...(events.get(date) ?? { total: 0, negativeTone: 0, filters: {} }),
      };
    const group = daily.filter(
      (d) => d.date.slice(0, 10) >= date && d.date.slice(0, 10) <= end,
    );
    return {
      date,
      end,
      total: group.reduce((s, d) => s + d.total, 0),
      negativeTone: group.reduce((s, d) => s + d.negativeTone, 0),
      filters: {
        from: date + "T00:00:00Z",
        to: iso(Math.min(length, (i + 1) * stride)) + "T00:00:00Z",
      },
    };
  });
  const max = Math.max(...days.map((d) => d.total), 1),
    step = Math.ceil(max / 4),
    ticks = Math.ceil(max / step),
    top = ticks * step;
  const describe = (d: (typeof days)[number]) =>
    day(d.date) +
    (stride > 1 ? " – " + day(d.end) : "") +
    " · Всего " +
    d.total +
    " · Негативных " +
    d.negativeTone;
  return (
    <section className="iq-time">
      <div className="iq-title">
        <h2>
          {stride === 1
            ? "Отзывы по дням"
            : stride === 7
              ? "Отзывы по неделям"
              : "Отзывы за интервалы по " + stride + " дн."}
        </h2>
        <span className="iq-legend">
          <i data-tone="negative" />
          Негативные
          <i data-tone="positive" />
          Остальные · UTC
        </span>
      </div>
      <div className="iq-plot">
        {Array.from({ length: ticks + 1 }, (_, i) => (
          <div
            key={i}
            className="iq-rule"
            style={{ bottom: (100 * i) / ticks + "%" }}
          >
            <span>{step * i}</span>
          </div>
        ))}
        {days.map((d, i) => (
          <button
            key={d.date}
            aria-label={describe(d)}
            aria-disabled={!d.total}
            onMouseEnter={() => setActive(i)}
            onMouseLeave={() => setActive(undefined)}
            onFocus={() => setActive(i)}
            onBlur={() => setActive(undefined)}
            onClick={() => d.total && open(d.filters)}
          >
            <i
              data-tone="positive"
              style={{ height: (100 * (d.total - d.negativeTone)) / top + "%" }}
            />
            <i
              data-tone="negative"
              style={{ height: (100 * d.negativeTone) / top + "%" }}
            />
          </button>
        ))}
        {active !== undefined && days[active] && (
          <span
            className="iq-tip"
            style={{
              left: Math.min(100, (100 * (active + 0.5)) / days.length) + "%",
              transform:
                "translateX(-" + (100 * (active + 0.5)) / days.length + "%)",
            }}
          >
            {describe(days[active])}
          </span>
        )}
      </div>
      <div className="iq-axis">
        {Array.from({ length: Math.min(7, days.length) }, (_, i) => i).map(
          (i, _, arr) => {
            const index = Math.round(
              (i * (days.length - 1)) / Math.max(1, arr.length - 1),
            );
            const d = days[index];
            return (
              <span
                key={i}
                style={{
                  left:
                    "clamp(20px, " +
                    (100 * (index + 0.5)) / days.length +
                    "%, 100% - 20px)",
                }}
              >
                {day(i === arr.length - 1 ? d.end : d.date)}
              </span>
            );
          },
        )}
      </div>
    </section>
  );
}

function Quotes({
  rows,
  open,
  source,
  urgent = false,
}: {
  rows: Preview[];
  open: Open;
  source: (s: string) => string;
  urgent?: boolean;
}) {
  return (
    <div className="iq-quotes">
      {rows.map((r) => (
        <button key={r.id} onClick={() => open({ feedback: r.id })}>
          <span>
            {urgent && (
              <b>
                {r.priorityReason ||
                  (r.priorityCorrected
                    ? "Приоритет изменён оператором"
                    : "Высокий приоритет")}
              </b>
            )}
            <span>{r.text || "Голосовой отзыв"}</span>
            <small>
              {day(r.occurredAt)} · {source(r.source)}
              {r.processingStatus !== "completed"
                ? " · " + stages[r.processingStatus]
                : ""}
            </small>
          </span>
          <ChevronRight size={16} />
        </button>
      ))}
    </div>
  );
}

function Labels({ data, open }: { data: ProjectAnalytics; open: Open }) {
  const { available, labels } = data.models.textEmotions;
  return (
    <section>
      <h2>Эмоции в тексте</h2>
      <p>
        {available} из {data.total.value} · в отзыве может быть несколько эмоций
      </p>
      {labels.length ? (
        <Bars items={sorted(labels)} total={available} open={open} />
      ) : (
        <p>Явных эмоций нет.</p>
      )}
    </section>
  );
}

type Scores = { name: string; mean: number; count?: number }[];
function ScoresList({
  scores,
  alphabetical,
}: {
  scores: Scores;
  alphabetical?: boolean;
}) {
  return (
    <div className="iq-scores">
      {[...scores]
        .sort((a, b) =>
          alphabetical
            ? label(a.name).localeCompare(label(b.name), "ru")
            : b.mean - a.mean,
        )
        .map((s) => (
          <div key={s.name}>
            <span>{label(s.name)}</span>
            <i className="iq-meter">
              <b
                style={{
                  width: Math.max(0, Math.min(100, s.mean * 100)) + "%",
                }}
              />
            </i>
            <strong>{number(s.mean)}</strong>
            {s.count !== undefined && <small>{s.count}</small>}
          </div>
        ))}
    </div>
  );
}
function ModelView({ data, open }: { data: ProjectAnalytics; open: Open }) {
  const {
    spectrum,
    dominantEmotion,
    versions,
    correctionCount,
    correctedReviews,
    textEmotions,
  } = data.models;
  const total = data.total.value!;
  const [alphabetical, sortByName] = useState(false);
  const version = (id: string | null) =>
    versions.length > 1
      ? " · Версия " + (versions.findIndex((v) => v.name === id) + 1)
      : "";
  return (
    <>
      <div className="iq-grid iq-analysis">
        {!!spectrum.groups.length && (
          <section className="iq-spectrum">
            <div className="iq-title">
              <h2>Эмоциональный спектр</h2>
              <button
                className="iq-sort"
                onClick={() => sortByName(!alphabetical)}
                aria-label={
                  alphabetical
                    ? "Сортировать по баллу"
                    : "Сортировать по алфавиту"
                }
              >
                {alphabetical ? "По баллу ↓" : "А–Я ↓"}
              </button>
            </div>
            <p>Средняя сила эмоции · от 0 до 1</p>
            {spectrum.groups.map((g, i) => (
              <div key={i}>
                <h3>
                  {g.format === "voice" ? "Расшифровка" : "Текст"}
                  {version(g.modelVersion)} · {g.available} из {total}
                </h3>
                <div className="iq-scale">
                  <span>Эмоция</span>
                  <span>Балл</span>
                  <span>Отзывов</span>
                </div>
                <ScoresList scores={g.labels} alphabetical={alphabetical} />
              </div>
            ))}
          </section>
        )}
        <div className="iq-stack">
          {!!textEmotions.available && <Labels data={data} open={open} />}
          {!!dominantEmotion.groups.length && (
            <section>
              <h2>Преобладающая эмоция</h2>
              <p>Одна на отзыв · по высшему баллу</p>
              {dominantEmotion.groups.map((g, i) => (
                <div key={i}>
                  <h3>
                    {g.prediction === "text_audio"
                      ? "Голос и текст"
                      : formats[g.format]}
                    {version(g.modelVersion)} · {g.available} из {total}
                  </h3>
                  <Bars
                    items={sorted(g.labels)}
                    total={g.available}
                    open={open}
                  />
                </div>
              ))}
            </section>
          )}
          <section className="iq-coverage">
            <h2>Обработка отзывов</h2>
            {versions.map((v, i) => (
              <div key={i}>
                <b>
                  {versions.length === 1
                    ? "Разобрано"
                    : v.name
                      ? "Версия " + (i + 1)
                      : "Без версии"}
                </b>
                <span>
                  {v.formats
                    .map((f) => formats[f.name] + " " + f.count)
                    .join(" · ")}
                </span>
                <strong>
                  {v.count} из {total}
                </strong>
              </div>
            ))}
            {!!correctionCount && (
              <div>
                <b>Правки оператора</b>
                <span>{correctionCount} изм.</span>
                <strong>
                  {correctedReviews} из {total}
                </strong>
              </div>
            )}
            {!!textEmotions.withoutLabels && (
              <div>
                <b>Без явных эмоций</b>
                <span />
                <strong>
                  {textEmotions.withoutLabels} из {textEmotions.available}
                </strong>
              </div>
            )}
          </section>
        </div>
      </div>
    </>
  );
}

export function Report({
  data,
  open,
  models,
  range,
  source,
}: {
  data: ProjectAnalytics;
  open: Open;
  models: boolean;
  range: FeedbackFilters;
  source: (s: string) => string;
}) {
  const total = data.total.value!,
    negative = data.negativeTone,
    classified = data.classified.value!,
    processed = data.processed.value!;
  const activeDays = data.daily.filter((d) => d.total > 0);
  const hasLabels = data.models.textEmotions.available > 0;
  const types = sorted(data.kinds.filter((g) => g.count));
  const sources = data.sources.filter((s) => s.count);
  const group = (
    title: string,
    items: CountGroup[],
    name?: (v: string) => string,
  ) => (
    <section>
      <h2>{title}</h2>
      <Bars items={sorted(items)} total={total} title={name} open={open} />
    </section>
  );
  return (
    <>
      <div
        className={
          models
            ? "iq-model-summary"
            : activeDays.length > 1
              ? "iq-calendar"
              : "iq-day"
        }
      >
        <div className="iq-summary">
          <div>
            <button
              className="iq-total"
              onClick={() => open(data.total.filters)}
            >
              <strong>{total.toLocaleString("ru")}</strong> {reviews(total)}{" "}
              <ArrowUpRight size={18} />
            </button>
            <p>
              {activeDays.length === 1
                ? (total === 1
                    ? "Отзыв поступил "
                    : "Все " + total + " " + reviews(total) + " поступили ") +
                  day(activeDays[0].date, true)
                : [
                    range.from && "с " + day(range.from),
                    range.to &&
                      "по " +
                        day(new Date(Date.parse(range.to) - 1).toISOString()),
                  ]
                    .filter(Boolean)
                    .join(" ") || "Весь период"}{" "}
            </p>
          </div>
          <div className="iq-metrics">
            <button onClick={() => open(data.processed.filters)}>
              Разобрано{" "}
              <b>
                {processed} из {total}
              </b>
              <i className="iq-progress">
                <i style={{ width: (100 * processed) / total + "%" }} />
              </i>
            </button>
            {classified > 0 && (
              <button
                className="iq-risk"
                onClick={() => open(negative.filters)}
              >
                Негативных{" "}
                <b>
                  {negative.value} из {negative.denominator} ·{" "}
                  {pct(negative.value!, negative.denominator)}
                </b>
                <i className="iq-progress">
                  <i
                    style={{
                      width:
                        (100 * negative.value!) / negative.denominator + "%",
                    }}
                  />
                </i>
              </button>
            )}
            {data.processingStatuses
              .filter((s) => s.name !== "completed" && s.count)
              .map((s) => (
                <button key={s.name} onClick={() => open(s.filters)}>
                  {stages[s.name]} <b>{s.count}</b>
                </button>
              ))}
          </div>
        </div>
        {!models && activeDays.length > 1 && (
          <Timeline daily={data.daily} open={open} range={range} />
        )}
      </div>
      {models && processed > 0 ? (
        <ModelView data={data} open={open} />
      ) : (
        <>
          {!!data.urgentOpen.value && (
            <section className="iq-alert">
              <button onClick={() => open(data.urgentOpen.filters)}>
                Требуют внимания · {data.urgentOpen.value}{" "}
                <ArrowUpRight size={16} />
              </button>
              <Quotes
                urgent
                rows={data.urgent}
                open={(f) => open({ ...data.urgentOpen.filters, ...f })}
                source={source}
              />
            </section>
          )}

          {(classified > 0 || !!types.length) && (
            <div className="iq-grid">
              {classified > 0 && <Tone data={data} open={open} />}
              {!!types.length && (
                <section>
                  <h2>Типы обращений</h2>
                  <p>У одного отзыва может быть несколько типов</p>
                  <Bars
                    items={types}
                    total={processed}
                    open={open}
                    title={(v) => kinds[v] ?? v}
                  />
                </section>
              )}
            </div>
          )}
          <div className="iq-grid">
            {data.topics.length ? (
              group("Темы отзывов", data.topics, (v) => v)
            ) : (
              <section>
                <div className="iq-title">
                  <h2>Что пишут</h2>
                  <button onClick={() => open(data.total.filters)}>
                    Все отзывы <ArrowUpRight size={15} />
                  </button>
                </div>
                <Quotes rows={data.latest} open={open} source={source} />
              </section>
            )}
            {hasLabels && data.models.textEmotions.labels.length > 0 && (
              <Labels data={data} open={open} />
            )}
          </div>
          {(!!data.rated.value || sources.length > 1) && (
            <div className="iq-grid">
              {!!data.rated.value && (
                <section>
                  <h2>Оценки клиентов</h2>
                  <button
                    className="iq-link"
                    onClick={() => open(data.rated.filters)}
                  >
                    С оценкой {data.rated.value} из {total}{" "}
                    <ArrowUpRight size={14} />
                  </button>
                  <Bars
                    items={[...data.ratings].sort(
                      (a, b) => Number(b.name) - Number(a.name),
                    )}
                    total={data.rated.value}
                    open={open}
                    title={(v) => v + " ★"}
                  />
                  {!!data.highRatingComplaints.value && (
                    <button
                      className="iq-link"
                      onClick={() => open(data.highRatingComplaints.filters)}
                    >
                      Поставили 4 или 5, но пожаловались ·{" "}
                      {data.highRatingComplaints.value}{" "}
                      <ArrowUpRight size={15} />
                    </button>
                  )}
                </section>
              )}
              {sources.length > 1 && group("Источники", sources, source)}
            </div>
          )}
        </>
      )}
    </>
  );
}

export function Breakdown({
  analysis: a,
  voice,
}: {
  analysis: ReviewAnalysis;
  voice: boolean;
}) {
  const signal =
    a.signal && typeof a.signal === "object"
      ? (a.signal as Record<string, unknown>)
      : {};
  const acousticNames: Record<string, string> = {
    durationSeconds: "Длительность, с",
    sampleRate: "Частота дискретизации, Гц",
    rms: "Среднеквадратичная амплитуда",
    peakAmplitude: "Пиковая амплитуда",
    dominantFrequencyHz: "Доминирующая частота, Гц",
    spectralCentroidHz: "Спектральный центроид, Гц",
  };
  const audio = Object.entries(signal).filter(
    ([k, v]) => Object.hasOwn(acousticNames, k) && typeof v === "number",
  );
  const scores = (values: Record<string, number>) =>
    Object.entries(values).map(([name, mean]) => ({ name, mean }));
  return (
    <details className="iq-details">
      <summary>Разбор модели</summary>
      {a.modelVersion && (
        <p>
          {a.modelVersion.startsWith("reviews-spectrum")
            ? "Спектр · 12 эмоций"
            : "Базовый анализ"}
          {voice ? " · Голосовой отзыв" : ""}
        </p>
      )}
      {a.textEmotions && (
        <>
          <h3>Эмоции в тексте</h3>
          <p>{a.textEmotions.join(" · ") || "Нет меток выше порога"}</p>
        </>
      )}
      {a.spectrum && Object.keys(a.spectrum).length > 0 && (
        <>
          <h3>Сила эмоций · от 0 до 1</h3>
          <ScoresList scores={scores(a.spectrum)} />
        </>
      )}
      {a.emotion && <h3>Преобладающая эмоция · {label(a.emotion)}</h3>}
      {a.emotionScores && <ScoresList scores={scores(a.emotionScores)} />}
      {!!a.cues?.length && <p>Признаки в тексте · {a.cues.join(", ")}</p>}
      {voice && audio.length > 0 && (
        <>
          <h3>Характеристики аудио</h3>
          <dl>
            {audio.map(([key, v]) => (
              <div key={key}>
                <dt>{acousticNames[key]}</dt>
                <dd>{Number(v).toLocaleString("ru")}</dd>
              </div>
            ))}
          </dl>
        </>
      )}
    </details>
  );
}
