import { useRef, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Copy, Download, Link2, Pause, Play, RefreshCw, X } from "lucide-react";
import { collectionApi } from "../../api/collection";
import { Button } from "../../components/ui/button";
import "./collection.css";

type Action = "create" | "pause" | "resume" | "rotate";
const statuses = { disabled: "Не включена", active: "Принимает отзывы", paused: "На паузе" };
const dateFormat = new Intl.DateTimeFormat("ru-RU", { dateStyle: "medium", timeStyle: "short" });

export function CollectionPanel({ projectId }: { projectId: string }) {
  const queryClient = useQueryClient();
  const key = ["collection-link", projectId];
  const state = useQuery({
    queryKey: key,
    queryFn: ({ signal }) => collectionApi.get(projectId, signal),
    refetchInterval: 10000,
  });
  const rotateDialog = useRef<HTMLDialogElement>(null);
  const address = useRef<HTMLInputElement>(null);
  const [copy, setCopy] = useState<{ url: string; message: string }>();
  const manage = useMutation({
    mutationFn: (action: Action) => {
      if (action === "create") return collectionApi.create(projectId);
      if (action === "rotate") return collectionApi.rotate(projectId);
      return collectionApi.setEnabled(projectId, action === "resume");
    },
    onMutate: async () => queryClient.cancelQueries({ queryKey: key }),
    onSuccess: (data, action) => {
      queryClient.setQueryData(key, data);
      if (action === "rotate") rotateDialog.current?.close();
    },
  });
  const data = state.data;
  const url = data?.path ? new URL(data.path, window.location.origin).href : "";
  const qr = useQuery({
    queryKey: ["collection-qr", url],
    queryFn: async () => {
      const { toDataURL } = await import("qrcode");
      return toDataURL(url, { width: 224, margin: 4, errorCorrectionLevel: "M" });
    },
    enabled: !!url,
    staleTime: Infinity,
    gcTime: 0,
  });
  const isLocal = /^(localhost|.+\.localhost|127\..*|\[::1\]|0\.0\.0\.0)$/i.test(window.location.hostname);
  const copyLink = async () => {
    try {
      await navigator.clipboard.writeText(url);
      setCopy({ url, message: "Ссылка скопирована" });
    } catch {
      address.current?.select();
      setCopy({ url, message: "Адрес выделен. Скопируйте его через меню или клавиатуру." });
    }
  };
  return (
    <div className="cq-page cq-collection">
      <div className="cq-page-heading"><h1>Сбор отзывов</h1></div>
      {state.isPending && <p role="status">Загружаем форму…</p>}
      {state.error && !data && (
        <div className="cq-panel cq-collection-card">
          <p className="cq-error" role="alert">{state.error.message}</p>
          <Button className="cq-secondary" onClick={() => void state.refetch()}>Повторить</Button>
        </div>
      )}
      {data && (
        <section className="cq-panel cq-collection-card">
          <header>
            <div>
              <h2>Публичная форма</h2>
              <p>Клиенты могут оставить отзыв без регистрации.</p>
            </div>
            <span className={`cq-channel-status cq-channel-${data.status}`}>{statuses[data.status]}</span>
          </header>
          {data.status === "disabled" ? (
            <Button className="cq-primary" disabled={manage.isPending} onClick={() => manage.mutate("create")}>
              <Link2 size={16} /> {manage.isPending ? "Создаём…" : "Создать ссылку"}
            </Button>
          ) : (
            <>
                  <dl className="cq-channel-stats">
                    <div><dt>Принято отзывов</dt><dd>{data.receivedCount}</dd></div>
                    <div><dt>Последний отзыв</dt><dd>{data.lastReceivedAt ? dateFormat.format(new Date(data.lastReceivedAt)) : "Пока нет"}</dd></div>
                  </dl>
              <div className="cq-channel-grid">
                <div className="cq-channel-address">
                  <label htmlFor="cq-form-address">Ссылка для клиентов</label>
                  <div>
                    <input ref={address} id="cq-form-address" value={url} readOnly />
                    <Button className="cq-secondary" onClick={() => void copyLink()}>
                      <Copy size={16} /> Копировать
                    </Button>
                  </div>
                  {copy?.url === url && <p role="status">{copy.message}</p>}
                  {isLocal && <p>Локальная ссылка и QR-код работают только на этом устройстве.</p>}
                  <a className="cq-preview" href={url} target="_blank" rel="noreferrer">Открыть форму ↗</a>
                </div>
                <div className="cq-channel-qr">
                  {qr.data && (
                    <>
                      <img src={qr.data} alt="QR-код для формы отзывов" width={168} height={168} />
                      <a className="cq-secondary cq-download" href={qr.data} download="contextiq-feedback-qr.png">
                        <Download size={16} /> Скачать QR
                      </a>
                    </>
                  )}
                  {qr.error && <p role="alert">Не удалось создать QR-код. Ссылка доступна выше.</p>}
                </div>
              </div>
              <footer>
                <Button className="cq-secondary" disabled={manage.isPending}
                  onClick={() => manage.mutate(data.status === "active" ? "pause" : "resume")}>
                  {data.status === "active" ? <><Pause size={16} /> Приостановить</> : <><Play size={16} /> Возобновить</>}
                </Button>
                <Button className="cq-secondary" disabled={manage.isPending}
                  onClick={() => { manage.reset(); rotateDialog.current?.showModal(); }}>
                  <RefreshCw size={16} /> Сменить адрес
                </Button>
              </footer>
            </>
          )}
          {manage.error && manage.variables !== "rotate" && <p className="cq-error" role="alert">{manage.error.message}</p>}
        </section>
      )}
      <dialog ref={rotateDialog} className="cq-filter-dialog" aria-labelledby="cq-rotate-title">
        <header>
          <h2 id="cq-rotate-title">Сменить адрес формы?</h2>
          <button className="cq-close" aria-label="Закрыть" onClick={() => rotateDialog.current?.close()}><X /></button>
        </header>
        <p>Прежняя ссылка и QR-код сразу перестанут работать. Поделитесь с клиентами новым адресом.</p>
        {manage.error && <p className="cq-error" role="alert">{manage.error.message}</p>}
        <footer>
          <Button className="cq-secondary" onClick={() => rotateDialog.current?.close()}>Отмена</Button>
          <Button className="cq-primary" disabled={manage.isPending} onClick={() => manage.mutate("rotate")}>
            {manage.isPending ? "Меняем…" : "Сменить адрес"}
          </Button>
        </footer>
      </dialog>
    </div>
  );
}
