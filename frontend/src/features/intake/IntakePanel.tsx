import { useEffect, useMemo, useRef, useState } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { projectApi } from "../../api";
import { kinds } from "../../pages/reviewData";
import type { FeedbackItem, ImportJob, ReviewAnalysis } from "../../types/api";
import { useAudioRecorder } from "../../hooks/useAudioRecorder";
import {
  parseCsv,
  validateCsvRows,
  type CsvMapping,
  type CsvTable,
} from "./csv";
import "./intake.css";

export type IntakePanelProps = {
  projectId: string;
  mode: "text" | "voice" | "csv";
  onCreated: (id?: string) => void;
  onClose?: () => void;
};

export function IntakePanel({
  projectId,
  mode,
  onCreated,
  onClose,
}: IntakePanelProps) {
  return (
    <section className="intake" aria-label="Добавление отзывов">
      <header className="intake-header">
        <div>
          <h2>{mode === "csv" ? "Импорт отзывов" : "Добавить отзыв"}</h2>
          <p>Данные сохраняются в выбранном проекте.</p>
        </div>
        {onClose && (
          <button
            className="intake-close"
            type="button"
            onClick={onClose}
            aria-label="Закрыть"
          >
            ×
          </button>
        )}
      </header>
      {mode === "csv" ? (
        <CsvIntake projectId={projectId} onCreated={onCreated} />
      ) : (
        <FeedbackIntake
          projectId={projectId}
          initialMode={mode}
          onCreated={onCreated}
        />
      )}
    </section>
  );
}

function FeedbackIntake({
  projectId,
  initialMode,
  onCreated,
}: {
  projectId: string;
  initialMode: "text" | "voice";
  onCreated: (id?: string) => void;
}) {
  const client = useQueryClient();
  const [formMode, setFormMode] = useState(initialMode);
  const [text, setText] = useState("");
  const [source, setSource] = useState("");
  const [rating, setRating] = useState("");
  const [externalId, setExternalId] = useState("");
  const [occurredAt, setOccurredAt] = useState("");
  const [audio, setAudio] = useState<Blob | null>(null);
  const [audioName, setAudioName] = useState("");
  const [uploadedAudioUrl, setUploadedAudioUrl] = useState<string | null>(null);
  const [item, setItem] = useState<FeedbackItem | null>(null);
  const [acceptedId, setAcceptedId] = useState<string | null>(null);
  const [pollAttempt, setPollAttempt] = useState(0);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const recorder = useAudioRecorder((blob) => {
    setAudio(blob);
    setAudioName("Запись с микрофона");
  });
  useEffect(() => {
    if (!audio || audio === recorder.result?.blob) {
      setUploadedAudioUrl(null);
      return;
    }
    const url = URL.createObjectURL(audio);
    setUploadedAudioUrl(url);
    return () => URL.revokeObjectURL(url);
  }, [audio, recorder.result?.blob]);
  const createdRef = useRef(onCreated);
  useEffect(() => {
    createdRef.current = onCreated;
  }, [onCreated]);
  useEffect(() => {
    setFormMode(initialMode);
  }, [initialMode]);
  useEffect(() => {
    if (
      !acceptedId ||
      item?.processingStatus === "completed" ||
      item?.processingStatus === "failed"
    )
      return;
    const timer = window.setTimeout(
      async () => {
        try {
          setItem(await projectApi.detail(projectId, acceptedId));
          setError("");
          setPollAttempt(0);
        } catch (e) {
          setError(
            e instanceof Error
              ? e.message
              : "Не удалось обновить состояние анализа.",
          );
          setPollAttempt((value) => value + 1);
        }
      },
      Math.min(10_000, 1400 * 2 ** pollAttempt),
    );
    return () => window.clearTimeout(timer);
  }, [acceptedId, item, projectId, pollAttempt]);
  useEffect(() => {
    if (item && ["completed", "failed"].includes(item.processingStatus))
      createdRef.current(item.id);
  }, [item]);
  const busyNow = busy || recorder.starting || recorder.recording;
  const acceptedInProgress =
    !!acceptedId &&
    (!item ||
      (item.processingStatus !== "completed" &&
        item.processingStatus !== "failed"));
  const valid = formMode === "text" ? !!text.trim() : !!audio;
  async function submit() {
    if (!valid || acceptedInProgress) return;
    setBusy(true);
    setError("");
    setItem(null);
    setAcceptedId(null);
    try {
      const metadata = {
        source: source.trim() || undefined,
        rating: rating ? Number(rating) : null,
        externalId: externalId.trim() || undefined,
        occurredAt: occurredAt ? new Date(occurredAt).toISOString() : undefined,
      };
      const accepted =
        formMode === "text"
          ? await projectApi.add(projectId, { ...metadata, text: text.trim() })
          : await projectApi.voice(projectId, audio!, metadata);
      setAcceptedId(accepted.id);
      void client.invalidateQueries({ queryKey: ["feedback", projectId] });
      void client.invalidateQueries({ queryKey: ["analytics", projectId] });
    } catch (e) {
      setError(e instanceof Error ? e.message : "Не удалось добавить отзыв.");
    } finally {
      setBusy(false);
    }
  }
  return (
    <div className="intake-body">
      <div className="intake-tabs" role="group" aria-label="Формат отзыва">
        <button
          type="button"
          aria-pressed={formMode === "text"}
          disabled={busyNow}
          onClick={() => setFormMode("text")}
        >
          Текст
        </button>
        <button
          type="button"
          aria-pressed={formMode === "voice"}
          disabled={busyNow}
          onClick={() => setFormMode("voice")}
        >
          Голос
        </button>
      </div>
      {formMode === "text" ? (
        <label className="intake-field">
          Текст отзыва
          <textarea
            maxLength={8000}
            rows={5}
            value={text}
            onChange={(e) => setText(e.target.value)}
            placeholder="Напишите отзыв или обращение"
          />
        </label>
      ) : (
        <div className="intake-field">
          <span>Запись отзыва</span>
          <p className="intake-hint">
            Запишите отзыв или загрузите PCM WAV до 120 секунд и 20 МиБ.
          </p>
          <div className="intake-actions">
            <button
              type="button"
              disabled={busy || recorder.starting}
              onClick={() =>
                recorder.recording ? recorder.stop() : void recorder.start()
              }
            >
              {recorder.recording
                ? `Остановить · ${recorder.seconds} с`
                : "Записать с микрофона"}
            </button>
            <label className="intake-upload">
              Загрузить WAV
              <input
                type="file"
                accept=".wav,audio/wav"
                disabled={busyNow}
                onChange={(e) => {
                  const file = e.target.files?.[0];
                  if (file) {
                    if (file.size > 20 * 1024 * 1024) {
                      setError("WAV не должен превышать 20 МиБ.");
                      e.currentTarget.value = "";
                      return;
                    }
                    setError("");
                    setAudio(file);
                    setAudioName(file.name);
                  }
                  e.currentTarget.value = "";
                }}
              />
            </label>
          </div>
          {recorder.error && (
            <p role="alert" className="intake-error">
              {recorder.error}
            </p>
          )}
          {audioName && <p>{audioName}</p>}
          {audio && (recorder.result?.blob === audio || uploadedAudioUrl) && (
            <audio
              controls
              src={
                recorder.result?.blob === audio
                  ? recorder.result.url
                  : (uploadedAudioUrl ?? undefined)
              }
            />
          )}
        </div>
      )}
      <div className="intake-grid">
        <label className="intake-field">
          Источник
          <input
            value={source}
            onChange={(e) => setSource(e.target.value)}
            maxLength={100}
            placeholder="Например, Сайт"
          />
        </label>
        <label className="intake-field">
          Оценка
          <select value={rating} onChange={(e) => setRating(e.target.value)}>
            <option value="">Без оценки</option>
            {[5, 4, 3, 2, 1].map((n) => (
              <option key={n} value={n}>
                {n} из 5
              </option>
            ))}
          </select>
        </label>
        <label className="intake-field">
          ID во внешней системе
          <input
            value={externalId}
            onChange={(e) => setExternalId(e.target.value)}
            maxLength={200}
          />
        </label>
        <label className="intake-field">
          Дата отзыва
          <input
            type="date"
            value={occurredAt}
            onChange={(e) => setOccurredAt(e.target.value)}
          />
        </label>
      </div>
      <button
        className="intake-primary"
        type="button"
        disabled={busyNow || !valid || acceptedInProgress}
        onClick={() => void submit()}
      >
        {busy
          ? "Сохраняем отзыв…"
          : acceptedInProgress
            ? "Отзыв уже отправлен"
            : "Добавить и проанализировать"}
      </button>
      {error && (
        <p role="alert" className="intake-error">
          {error}
        </p>
      )}
      {item && (
        <div
          className={`intake-status ${item.processingStatus === "failed" ? "is-error" : ""}`}
          role="status"
        >
          <strong>
            {item.processingStatus === "queued"
              ? "Отзыв в очереди"
              : item.processingStatus === "processing"
                ? "Идёт анализ"
                : item.processingStatus === "completed"
                  ? "Анализ завершён"
                  : "Не удалось проанализировать"}
          </strong>
          <span>
            {item.processingStatus === "failed"
              ? item.error || "Попробуйте добавить отзыв ещё раз."
              : item.processingStatus === "completed"
                ? "Результат сохранён во входящих."
                : "Можно продолжать работу — обновим состояние автоматически."}
          </span>
        </div>
      )}
      {acceptedId && !item && (
        <div className="intake-status" role="status">
          <strong>Отзыв сохранён, загружаем состояние</strong>
          <span>
            Идентификатор {acceptedId.slice(0, 8)} · проверяем обработку.
          </span>
          <button type="button" onClick={() => setPollAttempt(0)}>
            Обновить состояние
          </button>
        </div>
      )}
      {acceptedId && error && (
        <button type="button" onClick={() => setPollAttempt(0)}>
          Повторить проверку состояния
        </button>
      )}
      {item?.analysis && (
        <ReviewResult review={item.analysis} voice={item.format === "voice"} />
      )}
    </div>
  );
}

function ReviewResult({
  review,
  voice,
}: {
  review: ReviewAnalysis;
  voice: boolean;
}) {
  const sentiments: Record<string, string> = {
    positive: "Положительная",
    negative: "Отрицательная",
    neutral: "Нейтральная",
    mixed: "Смешанная",
    very_positive: "Крайне положительная",
    very_negative: "Крайне отрицательная",
    mostly_positive: "Скорее положительная",
    mostly_negative: "Скорее отрицательная",
    undetermined: "Не определена",
  };
  return (
    <div className="intake-result">
      <h3>Результат анализа</h3>
      <dl>
        <dt>Тональность</dt>
        <dd>{sentiments[review.sentiment] ?? review.sentiment}</dd>
        <dt>Тип обращения</dt>
        <dd>
          {review.kinds.map((kind) => kinds[kind]).join(" · ") ||
            "Не определён"}
        </dd>
        <dt>Приоритет</dt>
        <dd>{review.priority === "high" ? "Высокий" : "Обычный"}</dd>
        {review.priorityReason && (
          <>
            <dt>Причина приоритета</dt>
            <dd>{review.priorityReason}</dd>
          </>
        )}
        {voice && (
          <>
            <dt>Расшифровка</dt>
            <dd>{review.text}</dd>
          </>
        )}
        {!!review.evidence?.length && (
          <>
            <dt>Фрагменты</dt>
            <dd>
              {review.evidence.map((entry, i) => (
                <p key={i}>
                  <strong>{entry.category}</strong> «{entry.quote}»
                </p>
              ))}
            </dd>
          </>
        )}
      </dl>
    </div>
  );
}

function CsvIntake({
  projectId,
  onCreated,
}: {
  projectId: string;
  onCreated: (id?: string) => void;
}) {
  const [file, setFile] = useState<File | null>(null);
  const [table, setTable] = useState<CsvTable | null>(null);
  const [mapping, setMapping] = useState<CsvMapping>({
    text: "",
    source: "",
    rating: "",
    externalId: "",
    occurredAt: "",
  });
  const [job, setJob] = useState<ImportJob | null>(null);
  const [pollAttempt, setPollAttempt] = useState(0);
  const [history, setHistory] = useState<ImportJob[]>([]);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const createdRef = useRef(onCreated);
  useEffect(() => {
    createdRef.current = onCreated;
  }, [onCreated]);
  const issues = useMemo(
    () => (table ? validateCsvRows(table, mapping) : []),
    [table, mapping],
  );
  useEffect(() => {
    void projectApi
      .imports(projectId)
      .then(setHistory)
      .catch(() => undefined);
  }, [projectId, job]);
  useEffect(() => {
    if (!job || ["completed", "failed"].includes(job.status)) return;
    const timer = window.setTimeout(
      async () => {
        try {
          setJob(await projectApi.importJob(projectId, job.id));
          setError("");
          setPollAttempt(0);
        } catch (e) {
          setError(
            e instanceof Error ? e.message : "Не удалось обновить импорт.",
          );
          setPollAttempt((value) => value + 1);
        }
      },
      Math.min(10_000, 1200 * 2 ** pollAttempt),
    );
    return () => window.clearTimeout(timer);
  }, [job, projectId, pollAttempt]);
  useEffect(() => {
    if (job && ["completed", "failed"].includes(job.status))
      createdRef.current();
  }, [job]);
  async function selectFile(next: File | null) {
    setFile(next);
    setTable(null);
    setError("");
    setJob(null);
    if (!next) return;
    if (next.size > 10 * 1024 * 1024) {
      setFile(null);
      setError("CSV не должен превышать 10 МиБ.");
      return;
    }
    try {
      let decoded: string;
      try {
        decoded = new TextDecoder("utf-8", { fatal: true }).decode(
          await next.arrayBuffer(),
        );
      } catch {
        throw new Error("Файл должен быть сохранён в UTF-8.");
      }
      const parsed = parseCsv(decoded);
      setTable(parsed);
      const find = (terms: string[]) =>
        parsed.headers.find((header) =>
          terms.some((term) => header.toLocaleLowerCase().includes(term)),
        ) || "";
      setMapping({
        text: find(["текст", "отзыв", "text", "review"]),
        source: find(["источник", "source"]),
        rating: find(["оценка", "rating"]),
        externalId: find(["id", "идентификатор"]),
        occurredAt: find(["дата", "date"]),
      });
    } catch (e) {
      setError(e instanceof Error ? e.message : "Не удалось прочитать CSV.");
    }
  }
  async function importFile() {
    if (!file || !table || !mapping.text) return;
    setBusy(true);
    setError("");
    try {
      setJob(
        await projectApi.importCsv(projectId, file, {
          text: mapping.text,
          ...(mapping.source && { source: mapping.source }),
          ...(mapping.rating && { rating: mapping.rating }),
          ...(mapping.externalId && { externalId: mapping.externalId }),
          ...(mapping.occurredAt && { occurredAt: mapping.occurredAt }),
        }),
      );
    } catch (e) {
      setError(e instanceof Error ? e.message : "Не удалось запустить импорт.");
    } finally {
      setBusy(false);
    }
  }
  const template = "Текст,Источник,Оценка,ID,Дата\n";
  return (
    <div className="intake-body">
      <p className="intake-hint">
        CSV в UTF-8. Поддерживаются запятая, точка с запятой и кавычки с
        переносами строк.
      </p>
      <a
        className="intake-template"
        href={`data:text/csv;charset=utf-8,${encodeURIComponent(template)}`}
        download="contextiq-template.csv"
      >
        Скачать пустой шаблон CSV
      </a>
      <label className="intake-field">
        Файл CSV
        <input
          type="file"
          accept=".csv,text/csv"
          onChange={(e) => void selectFile(e.target.files?.[0] ?? null)}
        />
      </label>
      {error && (
        <p role="alert" className="intake-error">
          {error}
        </p>
      )}
      {table && (
        <>
          <h3>Сопоставление колонок</h3>
          <div className="intake-grid">
            {(
              [
                ["text", "Текст отзыва"],
                ["source", "Источник"],
                ["rating", "Оценка"],
                ["externalId", "Внешний ID"],
                ["occurredAt", "Дата"],
              ] as const
            ).map(([field, label]) => (
              <label className="intake-field" key={field}>
                {label}
                <select
                  value={mapping[field]}
                  onChange={(e) =>
                    setMapping((current) => ({
                      ...current,
                      [field]: e.target.value,
                    }))
                  }
                >
                  <option value="">Не использовать</option>
                  {table.headers.map((header) => (
                    <option key={header} value={header}>
                      {header}
                    </option>
                  ))}
                </select>
              </label>
            ))}
          </div>
          <div className="intake-preview">
            <strong>Предпросмотр · {table.rows.length} строк</strong>
            <table>
              <thead>
                <tr>
                  {table.headers.map((h) => (
                    <th key={h}>{h}</th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {table.rows.slice(0, 5).map((row, i) => (
                  <tr key={i}>
                    {table.headers.map((_, j) => (
                      <td key={j}>{row[j]}</td>
                    ))}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          {issues.length > 0 && (
            <div className="intake-validation">
              <strong>Проверка строк: {issues.length} замечаний</strong>
              <ul>
                {issues.slice(0, 8).map((issue, i) => (
                  <li key={i}>
                    Строка {issue.row}: {issue.message}
                  </li>
                ))}
              </ul>
              {issues.length > 8 && (
                <span>И ещё {issues.length - 8} замечаний</span>
              )}
            </div>
          )}
          <button
            className="intake-primary"
            type="button"
            disabled={busy || !mapping.text}
            onClick={() => void importFile()}
          >
            {busy ? "Запускаем импорт…" : "Импортировать CSV"}
          </button>
        </>
      )}
      {job && (
        <div
          className={`intake-status ${job.status === "failed" ? "is-error" : ""}`}
          role="status"
        >
          <strong>
            {job.status === "completed"
              ? "Импорт завершён"
              : job.status === "failed"
                ? "Импорт завершился с ошибкой"
                : `Импорт ${job.status === "queued" ? "в очереди" : "выполняется"}`}
          </strong>
          <span>
            Обработано {job.processed} из {job.total} · добавлено {job.accepted}{" "}
            · дубликатов {job.duplicates} · ошибок {job.failed}
          </span>
          {job.errors.length > 0 && (
            <>
              <ul>
                {job.errors.map((entry, i) => (
                  <li key={i}>
                    Строка {entry.row}: {entry.message}
                  </li>
                ))}
              </ul>
              <a
                download="contextiq-import-errors.json"
                href={`data:application/json;charset=utf-8,${encodeURIComponent(JSON.stringify(job.errors, null, 2))}`}
              >
                Скачать полный отчёт об ошибках
              </a>
            </>
          )}
        </div>
      )}
      <section className="intake-history">
        <h3>История импорта</h3>
        {history.length ? (
          history.map((entry) => (
            <button
              className="intake-history-row"
              type="button"
              key={entry.id}
              onClick={() => {
                setError("");
                setJob(entry);
              }}
            >
              <span>{entry.fileName}</span>
              <span>
                {entry.status === "completed"
                  ? "Завершён"
                  : entry.status === "failed"
                    ? "Ошибка"
                    : "В работе"}{" "}
                · {entry.accepted} добавлено · {entry.failed} ошибок
              </span>
            </button>
          ))
        ) : (
          <p className="intake-hint">Импортов пока нет.</p>
        )}
      </section>
    </div>
  );
}
