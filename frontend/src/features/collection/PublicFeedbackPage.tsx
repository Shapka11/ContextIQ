import { useRef, useState, type FormEvent } from "react";
import { useMutation, useQuery } from "@tanstack/react-query";
import { useParams } from "react-router-dom";
import { Check, Star } from "lucide-react";
import { publicFormApi } from "../../api/collection";
import { ApiError } from "../../api/http";
import { Button } from "../../components/ui/button";
import type { PublicSubmission } from "../../types/feedback";
import "../../pages/workspace.css";
import "./collection.css";

function submissionId() {
  // getRandomValues also works over HTTP when a form is served on a local network.
  const bytes = crypto.getRandomValues(new Uint8Array(16));
  bytes[6] = (bytes[6] & 15) | 64;
  bytes[8] = (bytes[8] & 63) | 128;
  const hex = Array.from(bytes, (byte) => byte.toString(16).padStart(2, "0")).join("");
  return [hex.slice(0, 8), hex.slice(8, 12), hex.slice(12, 16), hex.slice(16, 20), hex.slice(20)].join("-");
}

export default function PublicFeedbackPage() {
  const { token = "" } = useParams();
  return <PublicFeedbackForm key={token} token={token} />;
}

function PublicFeedbackForm({ token }: { token: string }) {
  const form = useQuery({
    queryKey: ["public-feedback-form", token],
    queryFn: ({ signal }) => publicFormApi.get(token, signal),
    retry: false,
    gcTime: 0,
    refetchOnWindowFocus: false,
  });
  const [text, setText] = useState("");
  const [rating, setRating] = useState<number | null>(null);
  const previous = useRef<PublicSubmission | null>(null);
  const send = useMutation({
    mutationFn: (input: PublicSubmission) => publicFormApi.submit(token, input),
  });
  const unavailable = [form.error, send.error].some(
    (error) => error instanceof ApiError && error.status === 404,
  );
  const submit = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    const normalized = text.trim();
    if (!normalized || send.isPending) return;
    const existing = previous.current;
    const input = existing?.text === normalized && existing.rating === rating
      ? existing
      : { text: normalized, rating, submissionId: submissionId() };
    previous.current = input;
    send.mutate(input);
  };
  const restart = () => {
    previous.current = null;
    setRating(null);
    setText("");
    send.reset();
  };
  return (
    <main className="cq-public">
      <div className="cq-public-inner">
        <div className="cq-brand cq-public-brand">Context<span>IQ</span></div>
        {unavailable ? (
          <section className="cq-public-card">
            <h1>Форма недоступна</h1>
            <p>Запросите у компании действующую ссылку.</p>
            {text && <textarea aria-label="Ваш отзыв" value={text} readOnly />}
          </section>
        ) : form.isPending ? (
          <p role="status">Открываем форму…</p>
        ) : form.error ? (
          <section className="cq-public-card">
            <h1>Не удалось открыть форму</h1>
            <p role="alert">{form.error.message}</p>
            <Button className="cq-secondary" onClick={() => void form.refetch()}>Повторить</Button>
          </section>
        ) : send.isSuccess ? (
          <section className="cq-public-card">
            <div className="cq-confirmation" role="status">
              <Check aria-hidden="true" />
              <h1>Отзыв принят</h1>
              <p>Спасибо! Ваш отзыв передан команде «{form.data.name}».</p>
            </div>
            <Button className="cq-secondary" onClick={restart}>Оставить ещё отзыв</Button>
          </section>
        ) : (
          <section className="cq-public-card">
            <h1>Оставить отзыв</h1>
            <p className="cq-public-project">{form.data.name}</p>
            <form onSubmit={submit}>
              <fieldset disabled={send.isPending}>
                <legend>Оценка <span>· необязательно</span></legend>
                <div className="cq-stars">
                  {[1, 2, 3, 4, 5].map((value) => (
                    <button key={value} type="button" aria-label={`Оценка ${value} из 5`}
                      aria-pressed={rating === value} onClick={() => setRating(value)}>
                      <Star fill={rating && rating >= value ? "currentColor" : "none"} aria-hidden="true" />
                    </button>
                  ))}
                </div>
                {rating !== null && (
                  <button className="cq-clear-rating" type="button" onClick={() => setRating(null)}>Сбросить оценку</button>
                )}
              </fieldset>
              <label>
                Ваш отзыв
                <textarea value={text} onChange={(event) => setText(event.target.value)} maxLength={8000}
                  required disabled={send.isPending} placeholder="Расскажите о своём опыте" rows={5} />
              </label>
              {send.error && <p className="cq-error" role="alert">{send.error.message}</p>}
              <Button className="cq-primary" type="submit" disabled={!text.trim() || send.isPending}>
                {send.isPending ? "Отправляем…" : "Отправить"}
              </Button>
            </form>
          </section>
        )}
      </div>
    </main>
  );
}
