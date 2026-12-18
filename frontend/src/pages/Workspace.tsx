import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  AlertTriangle,
  BarChart3,
  ChevronLeft,
  ChevronRight,
  Clock3,
  Inbox,
  LogOut,
  Link2,
  Menu,
  Plus,
  Search,
  Settings2,
  SlidersHorizontal,
  Star,
  Upload,
  X,
} from "lucide-react";
import { accountApi, projectApi } from "../api";
import { ApiError } from "../api/http";
import { sessionStore } from "../lib/session";
import type {
  AccountSession,
  Classification,
  FeedbackFilters,
  FeedbackItem,
  FeedbackPage,
  Project,
  WorkflowStatus,
} from "../types/api";
import { Button } from "../components/ui/button";
import { IntakePanel } from "../features/intake/IntakePanel";
import { CollectionPanel } from "../features/collection/CollectionPanel";
import { WorkspaceModal } from "./WorkspaceModal";
import "./workspace.css";
import { Report, AnalyticsHeader, Breakdown, stages } from "./Analytics";

const flags: Record<string, string> = {
  tone_positive: "Позитивные отзывы",
  tone_negative: "Негативные отзывы",
  tone_mixed: "Смешанные отзывы",
  tone_undetermined: "Тональность не определена",
  tone_neutral: "Нейтральные отзывы",
  processed: "Разобранные отзывы",
  classified: "С классификацией",
  negative_completed: "Строго негативные",
  urgent_open: "Срочные открытые",
  has_rating: "Отзывы с оценкой",
  high_rating_complaint: "Жалобы при 4–5 звёздах",
};

type Section = "overview" | "inbox" | "attention" | "collection";
const workspaceLinks = [
  { view: "overview", label: "Аналитика", Icon: BarChart3 },
  { view: "inbox", label: "Входящие", Icon: Inbox },
  { view: "attention", label: "Внимание", Icon: AlertTriangle },
  { view: "collection", label: "Сбор отзывов", Icon: Link2 },
] as const;
type IntakeMode = "text" | "voice" | "csv";
const statusNames: Record<WorkflowStatus, string> = {
  new: "Новый",
  in_progress: "В работе",
  waiting: "Ожидает",
  resolved: "Решён",
  closed: "Закрыт",
};
const sentiments: Record<string, string> = {
  positive: "Позитивный",
  negative: "Негативный",
  neutral: "Нейтральный",
  mixed: "Смешанный",
  very_positive: "Очень позитивный",
  very_negative: "Очень негативный",
  mostly_positive: "Скорее позитивный",
  mostly_negative: "Скорее негативный",
  undetermined: "Не определён",
};
const analysisLabels: Record<string, string> = {
  ...sentiments,
  possibleirony: "Возможная ирония",
  qualifiedpraise: "Сдержанная похвала",
  resolution: "Проблема решена",
  reservation: "Оговорка",
  disadvantage: "Недостаток",
  advantage: "Преимущество",
  praise: "Похвала",
  problem: "Проблема",
  complaint: "Жалоба",
  suggestion: "Предложение",
  thanks: "Благодарность",
  question: "Вопрос",
  comparison: "Сравнение",
};
const kindNames: Record<string, string> = {
  complaint: "Жалоба",
  suggestion: "Предложение",
  thanks: "Благодарность",
  question: "Вопрос",
  comparison: "Сравнение",
  other: "Другое",
};
function dateLabel(
  date: string,
  options: Intl.DateTimeFormatOptions = { day: "numeric", month: "short" },
) {
  return new Intl.DateTimeFormat("ru-RU", {
    ...options,
    timeZone: "UTC",
    ...(options.hour ? { timeZoneName: "short" } : {}),
  }).format(new Date(date));
}
function problem(error: unknown) {
  return error instanceof Error
    ? error.message
    : "Не удалось выполнить запрос.";
}
function isoToLocalDate(value: string | null) {
  return value ? new Date(value).toISOString().slice(0, 10) : "";
}
function exclusiveIsoToLocalDate(value: string | null) {
  return value
    ? new Date(Date.parse(value) - 86400000).toISOString().slice(0, 10)
    : "";
}
function userProjectKey(userId: string) {
  return `contextiq.lastProject.${userId}`;
}

function AuthScreen({
  onSuccess,
}: {
  onSuccess: (session: AccountSession) => void;
}) {
  const [signup, setSignup] = useState(false);
  const auth = useMutation({
    mutationFn: ({ email, password }: { email: string; password: string }) =>
      signup
        ? accountApi.register(email, password)
        : accountApi.login(email, password),
    onSuccess,
  });
  return (
    <main className="cq-auth">
      <div className="cq-cover">
        <Brand />
        <svg viewBox="0 0 760 540" aria-hidden="true">
          {Array.from({ length: 95 }, (_,i) => {
            const x = i * 8 + 4
            const span = 5 + 215 * Math.exp(-(((i-48)/25)**2)) * (.67+.23*Math.cos(i*.32)+.1*Math.sin(i*.97))
            const y = 270 + Math.sin(i*.105)*span*.55
            return <line key={i} x1={x} x2={x} y1={y-span} y2={y+span} stroke="currentColor" strokeWidth="3" />
          })}
        </svg>
        <span>Анализ текстовых и голосовых отзывов</span>
      </div>
      <section className="cq-auth-card">
        <h1>{signup ? "Создайте аккаунт" : "Войдите в ContextIQ"}</h1>
        <form
          onSubmit={(e) => {
            e.preventDefault();
            const f = new FormData(e.currentTarget);
            auth.mutate({
              email: String(f.get("email")),
              password: String(f.get("password")),
            });
          }}
        >
          <label>
            Электронная почта
            <input
              type="email"
              name="email"
              autoComplete="email"
              required
              maxLength={254}
            />
          </label>
          <label>
            Пароль
            <input
              type="password"
              name="password"
              autoComplete={signup ? "new-password" : "current-password"}
              minLength={8}
              maxLength={128}
              required
              placeholder={signup ? "Не менее 8 символов" : undefined}
            />
          </label>
          {auth.error && (
            <p role="alert" className="cq-error">
              {auth.error instanceof ApiError && auth.error.status === 409
                ? "Эта почта уже зарегистрирована"
                : auth.error instanceof ApiError && auth.error.status === 401
                  ? "Проверьте почту и пароль"
                  : problem(auth.error)}
            </p>
          )}
          <Button className="cq-primary" disabled={auth.isPending}>
            {auth.isPending
              ? "Подождите…"
              : signup
                ? "Зарегистрироваться"
                : "Войти"}
          </Button>
        </form>
        <button
          className="cq-text-button"
          onClick={() => {
            auth.reset();
            setSignup(!signup);
          }}
        >
          {signup ? "Уже есть аккаунт? Войти" : "Создать аккаунт"}
        </button>
      </section>
    </main>
  );
}
function Brand() {
  return (
    <Link to="/cabinet" className="cq-brand">
      <svg
        width="30"
        height="30"
        viewBox="0 0 32 32"
        aria-hidden="true"
        fill="none"
        stroke="currentColor"
        strokeWidth="3.2"
      >
        <path d="M27 8a13 13 0 1 0 0 16M8 16h3m2 -5v10m5 -15v20m5 -15v10m5 -7v4" />
      </svg>
      <span>
        Context<span>IQ</span>
      </span>
    </Link>
  );
}

export function Workspace() {
  const client = useQueryClient();
  const [account, setAccount] = useState(
    sessionStore.get() as ReturnType<typeof sessionStore.get> & {
      email?: string;
    },
  );
  const [auth, setAuth] = useState(!account?.email);
  useEffect(() => {
    const sync = () => {
      const current = sessionStore.get() as ReturnType<
        typeof sessionStore.get
      > & { email?: string };
      setAccount(current);
      if (!current?.email) setAuth(true);
    };
    window.addEventListener("session-change", sync);
    window.addEventListener("storage", sync);
    return () => {
      window.removeEventListener("session-change", sync);
      window.removeEventListener("storage", sync);
    };
  }, []);
  const [searchParams, setSearchParams] = useSearchParams();
  const section =
    workspaceLinks.find(({ view }) => view === searchParams.get("view"))
      ?.view ?? "overview";
  const mobileMenu = useRef<HTMLDialogElement>(null);
  const [creating, setCreating] = useState(false),
    [projectName, setProjectName] = useState(""),
    [intake, setIntake] = useState<IntakeMode | null>(null);
  const [selected, setSelected] = useState<string | null>(
    searchParams.get("feedback"),
  );
  const [search, setSearch] = useState(searchParams.get("q") ?? "");
  const searchTerm = searchParams.get("q") ?? "";
  const feedbackParam = searchParams.get("feedback");
  const projectId =
    searchParams.get("project") ||
    (account?.userId
      ? localStorage.getItem(userProjectKey(account.userId))
      : null) ||
    "";
  const projects = useQuery({
    queryKey: ["v1-projects", account?.userId],
    queryFn: projectApi.list,
    enabled: !!account?.token,
  });
  const available = projects.data ?? [];
  const project = available.find((p) => p.id === projectId) ?? available[0];
  const updateUrl = useCallback(
    (patch: Record<string, string | null>) => {
      setSearchParams(
        (current) => {
          const next = new URLSearchParams(current);
          Object.entries(patch).forEach(([k, v]) =>
            v ? next.set(k, v) : next.delete(k),
          );
          return next;
        },
        { replace: true },
      );
    },
    [setSearchParams],
  );
  useEffect(() => {
    if (!account?.token) {
      setAuth(true);
      return;
    }
    if (project?.id && project.id !== projectId) {
      localStorage.setItem(userProjectKey(account.userId), project.id);
      updateUrl({ project: project.id });
    }
  }, [project?.id, projectId, account?.token, account?.userId, updateUrl]);
  useEffect(() => {
    setSelected(feedbackParam);
  }, [feedbackParam]);
  useEffect(() => {
    setSearch(searchTerm);
  }, [searchTerm]);
  useEffect(() => {
    const t = setTimeout(() => {
      if (search !== searchTerm) updateUrl({ q: search || null, page: null });
    }, 250);
    return () => clearTimeout(t);
  }, [search, searchTerm, updateUrl]);
  const createProject = useMutation({
    mutationFn: () => projectApi.create(projectName.trim()),
    onSuccess: (p) => {
      client.setQueryData<Project[]>(
        ["v1-projects", account.userId],
        (projects) => [...(projects ?? []), p],
      );
      localStorage.setItem(userProjectKey(account.userId), p.id);
      setCreating(false);
      setProjectName("");
      setSearchParams({ project: p.id, view: "overview" });
      setIntake(null);
    },
  });
  const logout = useMutation({
    mutationFn: accountApi.logout,
    onSettled: () => {
      client.clear();
      sessionStore.clear();
      setAuth(true);
    },
  });
  const chooseProject = (id: string) => {
    localStorage.setItem(userProjectKey(account.userId), id);
    setSearchParams({ project: id, view: "overview" });
  };
  if (!account?.token)
    return (
      <AuthScreen
        onSuccess={(value) => {
          sessionStore.set(value);
          setAuth(false);
          void client.invalidateQueries({ queryKey: ["v1-projects"] });
        }}
      />
    );
  if (auth)
    return (
      <AuthScreen
        onSuccess={(value) => {
          sessionStore.set(value);
          setAuth(false);
          void client.invalidateQueries({ queryKey: ["v1-projects"] });
        }}
      />
    );
  if (projects.isPending)
    return (
      <div className="cq-loading" role="status">
        Загружаем проекты…
      </div>
    );
  if (projects.error)
    return (
      <div className="cq-error-page">
        <p role="alert">{problem(projects.error)}</p>
        <Button onClick={() => void projects.refetch()}>Повторить</Button>
      </div>
    );
  const goTo = (view: Section) => {
    mobileMenu.current?.close();
    updateUrl({
      view,
      feedback: null,
      ...(view === "attention" ? { flag: null, page: null } : {}),
      ...(view === "inbox" && section === "attention"
        ? { flag: null, page: null }
        : {}),
    });
  };
  const navigation = project && (
    <>
      <label className="cq-project-switch">
        <span>Проект</span>
        <select
          value={project.id}
          onChange={(event) => {
            mobileMenu.current?.close();
            chooseProject(event.target.value);
          }}
          aria-label="Выбрать проект"
        >
          {available.map((item) => (
            <option key={item.id} value={item.id}>
              {item.name}
            </option>
          ))}
        </select>
        <button
          onClick={() => {
            mobileMenu.current?.close();
            setCreating(true);
          }}
        >
          <Plus size={16} /> Новый проект
        </button>
      </label>
      <nav className="cq-workspace-nav" aria-label="Основная навигация">
        {workspaceLinks.map(({ view, label, Icon }) => (
          <button
            key={view}
            className={section === view ? "active" : ""}
            aria-current={section === view ? "page" : undefined}
            onClick={() => goTo(view)}
          >
            <Icon size={18} aria-hidden="true" /> {label}
          </button>
        ))}
      </nav>
    </>
  );
  return (
    <div className="cq-shell">
      {project && (
        <aside className="cq-sidebar">
          <Brand />
          {navigation}
          <div className="cq-side-bottom">
            <div className="cq-account">
              <b>{account.email}</b>
            </div>
            <button
              className="cq-icon-btn"
              aria-label="Выйти"
              onClick={() => logout.mutate()}
            >
              <LogOut size={17} />
            </button>
          </div>
        </aside>
      )}
      <main className={project ? "cq-main" : "cq-main cq-main-empty"} id="main">
        {project && (
          <>
            <header className="cq-mobile-head">
              <Brand />
              <button
                className="cq-icon-btn"
                aria-label="Меню проекта"
                onClick={() => mobileMenu.current?.showModal()}
              >
                <span>{project.name}</span>
                <Menu size={22} aria-hidden="true" />
              </button>
            </header>
            <dialog
              ref={mobileMenu}
              className="cq-filter-dialog cq-mobile-nav"
              aria-labelledby="cq-menu-title"
            >
              <header>
                <h2 id="cq-menu-title">Рабочее пространство</h2>
                <button
                  className="cq-close"
                  aria-label="Закрыть меню"
                  onClick={() => mobileMenu.current?.close()}
                >
                  <X />
                </button>
              </header>
              {navigation}
              <Button className="cq-secondary" onClick={() => logout.mutate()}>
                <LogOut size={16} /> Выйти
              </Button>
            </dialog>
          </>
        )}
        {!project ? (
          <div className="cq-project-empty">
            <Brand />
            <h1>Создайте первый проект</h1>
            <p>
              Добавьте проект, чтобы собирать отзывы и видеть, какие обращения
              требуют ответа.
            </p>
            <Button className="cq-primary" onClick={() => setCreating(true)}>
              <Plus size={17} />
              Создать проект
            </Button>
          </div>
        ) : (
          <>
            {section === "overview" ? (
              <Overview
                project={project}
                params={searchParams}
                updateUrl={updateUrl}
                onNavigate={(filters) => {
                  window.scrollTo({ top: 0, behavior: "instant" });
                  const next = new URLSearchParams();
                  next.set("project", project.id);
                  next.set("view", "inbox");
                  for (const k of [
                    "period",
                    "mode",
                    "modelFormat",
                    "start",
                    "end",
                  ]) {
                    const value = searchParams.get(k);
                    if (value) next.set(k, value);
                  }
                  Object.entries(filters).forEach(([k, v]) => {
                    if (v != null && v !== "") next.set(k, String(v));
                  });
                  setSearchParams(next);
                }}
                onIntake={setIntake}
                onCollection={() => goTo("collection")}
              />
            ) : section === "collection" ? (
              <CollectionPanel key={project.id} projectId={project.id} />
            ) : (
              <InboxPage
                key={project.id}
                project={project}
                attention={section === "attention"}
                params={searchParams}
                updateUrl={updateUrl}
                selected={selected}
                onSelect={(id) => updateUrl({ feedback: id })}
                search={search}
                setSearch={setSearch}
                onIntake={setIntake}
                onCollection={() => goTo("collection")}
              />
            )}
          </>
        )}
      </main>
      {creating && (
        <WorkspaceModal
          label="Как называется проект?"
          onClose={() => setCreating(false)}
        >
          <section className="cq-modal">
            <button
              className="cq-close"
              aria-label="Закрыть"
              onClick={() => setCreating(false)}
            >
              <X />
            </button>
            <span className="cq-eyebrow">НОВЫЙ ПРОЕКТ</span>
            <h2 id="create-title">Как называется проект?</h2>
            <p>Например, название продукта или направления.</p>
            <form
              onSubmit={(e) => {
                e.preventDefault();
                createProject.mutate();
              }}
            >
              <label>
                Название
                <input
                  autoFocus
                  value={projectName}
                  onChange={(e) => setProjectName(e.target.value)}
                  maxLength={100}
                  required
                  placeholder="Название проекта"
                />
              </label>
              {createProject.error && (
                <p role="alert" className="cq-error">
                  {createProject.error instanceof ApiError &&
                  createProject.error.status === 409
                    ? "Проект с таким названием уже существует."
                    : problem(createProject.error)}
                </p>
              )}
              <Button
                className="cq-primary"
                disabled={!projectName.trim() || createProject.isPending}
              >
                {createProject.isPending ? "Создаём…" : "Создать проект"}
              </Button>
            </form>
          </section>
        </WorkspaceModal>
      )}
      {intake && project && (
        <WorkspaceModal
          label={intake === "csv" ? "Импорт отзывов" : "Добавление отзыва"}
          onClose={() => setIntake(null)}
        >
          <section className="cq-intake-modal">
            <IntakePanel
              projectId={project.id}
              mode={intake}
              onCreated={(id) => {
                void client.invalidateQueries({
                  queryKey: ["feedback", project.id],
                });
                void client.invalidateQueries({
                  queryKey: ["analytics", project.id],
                });
                if (id) {
                  setIntake(null);
                  updateUrl({ view: "inbox", feedback: id });
                }
              }}
              onClose={() => setIntake(null)}
            />
          </section>
        </WorkspaceModal>
      )}
      {selected && project && (
        <FeedbackDrawer
          projectId={project.id}
          id={selected}
          onClose={() => updateUrl({ feedback: null })}
          onUpdated={() => {
            void client.invalidateQueries({
              queryKey: ["feedback", project.id],
            });
            void client.invalidateQueries({
              queryKey: ["analytics", project.id],
            });
          }}
        />
      )}
    </div>
  );
}

function Overview({
  project,
  params,
  onNavigate,
  updateUrl,
  onIntake,
  onCollection,
}: {
  project: Project;
  params: URLSearchParams;
  updateUrl: (patch: Record<string, string | null>) => void;
  onNavigate: (filters: FeedbackFilters & { feedback?: string }) => void;
  onIntake: (mode: IntakeMode) => void;
  onCollection: () => void;
}) {
  const period = params.get("period") || "30";
  const models = params.get("mode") === "models";
  const format = models ? params.get("modelFormat") || "" : "";
  const dateParam = (key: string) => {
    const value = params.get(key) || "";
    return /^\d{4}-\d{2}-\d{2}$/.test(value) &&
      Number.isFinite(Date.parse(value))
      ? value
      : "";
  };
  const from = dateParam("start"),
    to = dateParam("end");
  const today = new Date().toISOString().slice(0, 10);
  const filters = useMemo<FeedbackFilters>(() => {
    const day = 86400000;
    const range =
      period === "custom"
        ? {
            from: from ? new Date(from).toISOString() : undefined,
            to: to ? new Date(Date.parse(to) + day).toISOString() : undefined,
          }
        : {
            from: new Date(
              Date.parse(today) -
                ((["7", "30", "90"].includes(period) ? Number(period) : 30) -
                  1) *
                  day,
            ).toISOString(),
            to: new Date(Date.parse(today) + day).toISOString(),
          };
    return { ...range, format: format || undefined };
  }, [period, from, to, today, format]);
  const invalidRange = period === "custom" && !!from && !!to && from > to;
  const query = useQuery({
    queryKey: ["analytics", project.id, filters],
    queryFn: () => projectApi.analytics(project.id, filters),
    refetchInterval: 10000,
    enabled: !invalidRange,
  });
  const data = query.data;
  return (
    <div className="cq-page iq">
      <AnalyticsHeader
        period={period}
        change={(p) => updateUrl({ period: p })}
        models={models}
        tab={(m) => updateUrl({ mode: m ? "models" : null })}
      />
      {models && (
        <div className="iq-formats" role="group" aria-label="Формат отзывов">
          {Object.entries({ "": "Все", text: "Текст", voice: "Голос" }).map(
            ([v, title]) => (
              <button
                key={v}
                aria-pressed={format === v}
                onClick={() => updateUrl({ modelFormat: v || null })}
              >
                {title}
              </button>
            ),
          )}
        </div>
      )}
      {period === "custom" && (
        <div className="cq-custom-range">
          <label>
            С
            <input
              type="date"
              value={from}
              onChange={(e) => updateUrl({ start: e.target.value })}
            />
          </label>
          <label>
            По
            <input
              type="date"
              value={to}
              onChange={(e) => updateUrl({ end: e.target.value })}
            />
          </label>
        </div>
      )}
      {invalidRange ? (
        <div className="cq-panel cq-loading" role="alert">
          Укажите корректный период: дата начала не может быть позже даты
          окончания.
        </div>
      ) : query.isPending ? (
        <div className="cq-panel cq-loading" role="status">
          Загружаем аналитику…
        </div>
      ) : query.error ? (
        <ErrorPanel error={query.error} retry={() => void query.refetch()} />
      ) : data?.total.value === 0 ? (
        project.count === 0 && !format && period === "30" ? (
          <EmptyProject onCollection={onCollection} onIntake={onIntake} />
        ) : (
          <div className="cq-empty-list">
            <h2>
              {format === "voice"
                ? "Голосовых отзывов нет"
                : format === "text"
                  ? "Текстовых отзывов нет"
                  : "За этот период нет отзывов"}
            </h2>
            <p>Выберите другой период{format ? " или формат" : ""}.</p>
          </div>
        )
      ) : (
        data && (
          <Report
            data={data}
            open={onNavigate}
            models={models}
            range={filters}
            source={sourceName}
          />
        )
      )}
    </div>
  );
}
function EmptyProject({
  onCollection,
  onIntake,
}: {
  onCollection: () => void;
  onIntake: (mode: IntakeMode) => void;
}) {
  return (
    <div className="cq-empty-overview cq-panel">
      <h2>Пока нет отзывов</h2>
      <p>Создайте ссылку один раз и отправьте её клиентам.</p>
      <div>
        <Button className="cq-primary" onClick={onCollection}>
          <Link2 size={16} /> Создать ссылку
        </Button>
        <Button className="cq-secondary" onClick={() => onIntake("text")}>
          Добавить вручную
        </Button>
        <Button className="cq-secondary" onClick={() => onIntake("csv")}>
          Импортировать историю
        </Button>
      </div>
    </div>
  );
}

function InboxPage({
  project,
  attention,
  params,
  updateUrl,
  selected,
  onSelect,
  search,
  setSearch,
  onIntake,
  onCollection,
}: {
  project: Project;
  attention: boolean;
  params: URLSearchParams;
  updateUrl: (p: Record<string, string | null>) => void;
  selected: string | null;
  onSelect: (id: string) => void;
  search: string;
  setSearch: (s: string) => void;
  onIntake: (m: IntakeMode) => void;
  onCollection: () => void;
}) {
  const filters: FeedbackFilters = {
    format: params.get("format") || undefined,
    processingStatus: params.get("processingStatus") || undefined,
    textEmotion: params.get("textEmotion") || undefined,
    q: params.get("q") || undefined,
    from: params.get("from") || undefined,
    to: params.get("to") || undefined,
    source: params.get("source") || undefined,
    sentiment: params.get("sentiment") || undefined,
    kind: params.get("kind") || undefined,
    priority: params.get("priority") || undefined,
    status: params.get("status") || undefined,
    flag: attention ? "urgent_open" : params.get("flag") || undefined,
    topic: params.get("topic") || undefined,
    rating: params.get("rating") || undefined,
    sort: params.get("sort") || "occurredAt_desc",
    page: Number(params.get("page") || 1),
    pageSize: 25,
  };
  const result = useQuery({
    queryKey: ["feedback", project.id, filters],
    queryFn: ({ signal }) => projectApi.feedback(project.id, filters, signal),
    refetchInterval: 5000,
    refetchOnWindowFocus: "always",
  });
  const selectionKey = JSON.stringify(filters);
  const [visible, setVisible] = useState<{
    key: string;
    data: FeedbackPage;
    held?: boolean;
  }>();
  const previous = visible?.key === selectionKey ? visible.data : undefined;
  const latest = result.data;
  const newRows =
    latest &&
    previous &&
    latest !== previous &&
    (latest.total > previous.total ||
      latest.items.some(
        (item) => !previous.items.some((row) => row.id === item.id),
      ));
  const held = visible?.key === selectionKey && visible.held;
  const holdRows = newRows && (held || !!selected || window.scrollY > 64);
  if (holdRows && previous && !held) {
    setVisible({ key: selectionKey, data: previous, held: true });
  } else if (latest && latest !== previous && !holdRows) {
    setVisible({ key: selectionKey, data: latest });
  }
  const displayed = holdRows ? previous : latest;
  const items = displayed?.items ?? [],
    total = displayed?.total ?? 0,
    page = filters.page ?? 1;
  const filterCount = [
    "format",
    "processingStatus",
    "textEmotion",
    "from",
    "to",
    "source",
    "sentiment",
    "kind",
    "priority",
    "status",
    "flag",
    "topic",
    "rating",
  ].filter((key) => (key === "flag" && attention) || params.has(key)).length;
  const hasFilters = !!filterCount || params.has("q");
  const filterDialog = useRef<HTMLDialogElement>(null);
  const clearFilters = () => {
    setSearch("");
    updateUrl({
      view: "inbox",
      q: null,
      format: null,
      processingStatus: null,
      textEmotion: null,
      from: null,
      to: null,
      source: null,
      sentiment: null,
      kind: null,
      priority: null,
      status: null,
      flag: null,
      topic: null,
      rating: null,
      page: null,
    });
  };
  const setFilter = (key: string, value: string | null) =>
    updateUrl({ [key]: value, page: null });
  const searchInput = useRef<HTMLInputElement>(null);
  useEffect(() => {
    const shortcut = (event: KeyboardEvent) => {
      if ((event.metaKey || event.ctrlKey) && event.key.toLowerCase() === "k") {
        event.preventDefault();
        searchInput.current?.focus();
      }
    };
    window.addEventListener("keydown", shortcut);
    return () => window.removeEventListener("keydown", shortcut);
  }, []);
  return (
    <div className="cq-page cq-inbox-page">
      <div className="cq-page-heading">
        <div>
          <h1>{attention ? "Требуют внимания" : "Входящие"}</h1>
          <p>
            {!displayed ? "Загрузка…" : attention
              ? "Срочные открытые обращения"
              : new Intl.NumberFormat("ru-RU").format(total) +
                (hasFilters ? " по текущему отбору" : " в очереди")}
          </p>
        </div>
        {(hasFilters || total > 0) && (
          <div className="cq-heading-actions">
            <Button className="cq-secondary" onClick={() => onIntake("csv")}>
              <Upload size={16} />
              Импорт CSV
            </Button>
            <Button className="cq-primary" onClick={() => onIntake("text")}>
              <Plus size={17} />
              Добавить отзыв
            </Button>
          </div>
        )}
      </div>
      <div className="cq-filters cq-panel">
        <label className="cq-search">
          <Search size={17} />
          <input
            aria-label="Поиск по тексту"
            ref={searchInput}
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            placeholder="Поиск в отзывах"
          />
          <kbd>⌘/Ctrl K</kbd>
        </label>
        <Button
          className="cq-secondary"
          onClick={() => filterDialog.current?.showModal()}
        >
          <SlidersHorizontal size={16} />
          Фильтры{filterCount ? ` (${filterCount})` : ""}
        </Button>
        <select
          aria-label="Сортировка"
          value={filters.sort}
          onChange={(e) => setFilter("sort", e.target.value)}
        >
          <option value="occurredAt_desc">Сначала новые</option>
          <option value="occurredAt_asc">Сначала старые</option>
          <option value="priority_desc">По приоритету</option>
          <option value="rating_desc">Оценка: сначала высокая</option>
          <option value="rating_asc">Оценка: сначала низкая</option>
        </select>
      </div>
      <dialog
        ref={filterDialog}
        aria-labelledby="cq-filter-title"
        className="cq-filter-dialog"
      >
        <header>
          <h2 id="cq-filter-title">Фильтры</h2>
          <button
            className="cq-close"
            aria-label="Закрыть фильтры"
            onClick={() => filterDialog.current?.close()}
          >
            <X />
          </button>
        </header>
        <div className="cq-filter-fields">
          <select
            aria-label="Статус"
            value={params.get("status") ?? ""}
            onChange={(e) => setFilter("status", e.target.value || null)}
          >
            <option value="">Все статусы</option>
            {Object.entries(statusNames).map(([v, n]) => (
              <option value={v} key={v}>
                {n}
              </option>
            ))}
          </select>
          <select
            aria-label="Тональность"
            value={params.get("sentiment") ?? ""}
            onChange={(e) => setFilter("sentiment", e.target.value || null)}
          >
            <option value="">Все тональности</option>
            {Object.entries(sentiments).map(([v, n]) => (
              <option value={v} key={v}>
                {n}
              </option>
            ))}
          </select>
          <select
            aria-label="Тип"
            value={params.get("kind") ?? ""}
            onChange={(e) => setFilter("kind", e.target.value || null)}
          >
            <option value="">Все типы</option>
            {Object.entries(kindNames).map(([v, n]) => (
              <option value={v} key={v}>
                {n}
              </option>
            ))}
          </select>
          <select
            aria-label="Приоритет"
            value={params.get("priority") ?? ""}
            onChange={(e) => setFilter("priority", e.target.value || null)}
          >
            <option value="">Любой приоритет</option>
            <option value="high">Высокий</option>
            <option value="normal">Обычный</option>
          </select>
          <select
            aria-label="Оценка"
            value={params.get("rating") ?? ""}
            onChange={(e) => setFilter("rating", e.target.value || null)}
          >
            <option value="">Любая оценка</option>
            {[5, 4, 3, 2, 1].map((rating) => (
              <option value={rating} key={rating}>
                {rating} звёзд
              </option>
            ))}
          </select>
          <label className="cq-date-filter">
            С
            <input
              aria-label="Дата с"
              type="date"
              value={isoToLocalDate(params.get("from"))}
              onChange={(e) =>
                setFilter(
                  "from",
                  e.target.value
                    ? new Date(`${e.target.value}T00:00:00Z`).toISOString()
                    : null,
                )
              }
            />
          </label>
          <label className="cq-date-filter">
            По
            <input
              aria-label="Дата по"
              type="date"
              value={
                params.get("to")
                  ? exclusiveIsoToLocalDate(params.get("to"))
                  : ""
              }
              onChange={(e) => {
                const date = e.target.value
                  ? new Date(`${e.target.value}T00:00:00Z`)
                  : null;
                date?.setUTCDate(date.getUTCDate() + 1);
                setFilter("to", date?.toISOString() ?? null);
              }}
            />
          </label>
          <input
            className="cq-topic-filter"
            aria-label="Фильтр по теме"
            value={params.get("topic") ?? ""}
            onChange={(e) => setFilter("topic", e.target.value || null)}
            placeholder="Тема"
          />
          <input
            className="cq-source-filter"
            aria-label="Источник отзыва"
            list="cq-source-options"
            value={params.get("source") ?? ""}
            onChange={(e) => setFilter("source", e.target.value || null)}
            placeholder="Источник"
          />
          <datalist id="cq-source-options">
            <option value="manual">Вручную</option>
            <option value="public_form">Публичная форма</option>
            <option value="site">Сайт</option>
            <option value="support">Поддержка</option>
            <option value="other">Другое</option>
          </datalist>
          <select
            aria-label="Признак"
            value={attention ? "urgent_open" : (params.get("flag") ?? "")}
            onChange={(e) => {
              if (attention && e.target.value !== "urgent_open")
                updateUrl({
                  view: "inbox",
                  flag: e.target.value || null,
                  page: null,
                });
              else setFilter("flag", e.target.value || null);
            }}
          >
            <option value="">Все признаки</option>
            {Object.entries(flags).map(([v, n]) => (
              <option key={v} value={v}>
                {n}
              </option>
            ))}
          </select>
          <select
            aria-label="Формат"
            value={params.get("format") || ""}
            onChange={(e) => setFilter("format", e.target.value)}
          >
            <option value="">Все форматы</option>
            <option value="text">Текст</option>
            <option value="voice">Голос</option>
          </select>
          <select
            aria-label="Обработка"
            value={params.get("processingStatus") || ""}
            onChange={(e) => setFilter("processingStatus", e.target.value)}
          >
            <option value="">Любая стадия</option>
            {Object.entries(stages).map(([v, n]) => (
              <option key={v} value={v}>
                {n}
              </option>
            ))}
          </select>
          {filters.textEmotion && (
            <button onClick={() => setFilter("textEmotion", null)}>
              {filters.textEmotion} ×
            </button>
          )}
        </div>
        <footer>
          <Button className="cq-secondary" onClick={clearFilters}>
            Сбросить фильтры
          </Button>
          <Button
            className="cq-primary"
            onClick={() => filterDialog.current?.close()}
          >
            Готово
          </Button>
        </footer>
      </dialog>
      {holdRows && latest && (
        <div className="cq-new-feedback" role="status">
          <Button
            className="cq-primary"
            onClick={() => {
              setVisible({ key: selectionKey, data: latest });
              window.scrollTo({ top: 0, behavior: "instant" });
            }}
          >
            Новые отзывы
          </Button>
        </div>
      )}
      {(
        [
          "flag",
          "topic",
          "textEmotion",
          "kind",
          "format",
          "processingStatus",
          "source",
          "rating",
        ] as const
      ).map((key) => {
        const value = filters[key];
        if (!value || (attention && key === "flag")) return null;
        const title = {
          flag: flags[value],
          topic: "Тема · " + value,
          textEmotion: "Эмоция · " + value,
          kind: kindNames[value],
          format: value === "text" ? "Текст" : "Голос",
          processingStatus: stages[value],
          source: sourceName(value),
          rating: value + " ★",
        }[key];
        return (
          <div className="cq-filter-context" key={key}>
            <span>{title || value}</span>
            <button onClick={() => setFilter(key, null)}>
              Сбросить фильтр <X size={13} />
            </button>
          </div>
        );
      })}
      {result.isPending ? (
        <div className="cq-panel cq-loading">Загружаем отзывы…</div>
      ) : result.error && !result.data ? (
        <ErrorPanel error={result.error} retry={() => void result.refetch()} />
      ) : items.length === 0 && !hasFilters ? (
        <EmptyProject onIntake={onIntake} onCollection={onCollection} />
      ) : items.length === 0 ? (
        <div className="cq-empty-list cq-panel">
          <div className="cq-empty-icon">
            <Inbox />
          </div>
          <h2>Ничего не найдено</h2>
          <p>Измените условия поиска или фильтры.</p>
          <Button className="cq-secondary" onClick={clearFilters}>
            Сбросить фильтры
          </Button>
        </div>
      ) : (
        <>
          <div className="cq-table-wrap cq-panel">
            <table className="cq-stream">
              <thead>
                <tr>
                  <th>Отзыв</th><th>Тональность</th><th>Приоритет</th><th>Статус</th>
                </tr>
              </thead>
              <tbody>
                {items.map((item) => (
                  <tr
                    key={item.id}
                    tabIndex={0}
                    aria-label={`Открыть отзыв: ${item.text.slice(0, 80)}`}
                    onClick={(e) => {
                      e.currentTarget.focus({ preventScroll: true });
                      onSelect(item.id);
                    }}
                    onKeyDown={(e) => {
                      if (e.key === "Enter" || e.key === " ") {
                        e.preventDefault();
                        onSelect(item.id);
                      }
                    }}
                    className={selected === item.id ? "selected" : ""}
                  >
                    <td className="cq-snippet">
                      <span>{item.text || "Отзыв обрабатывается…"}</span>
                      <small>
                        <time dateTime={item.occurredAt} title={dateLabel(item.occurredAt,{dateStyle:"long",timeStyle:"short"})}>
                          {dateLabel(item.occurredAt,{day:"numeric",month:"short"})}
                        </time>
                        <span>{sourceName(item.source)}</span>
                        {item.format==="voice" && <span>Голос</span>}
                        {!!item.rating && <span className="cq-rating"><Star size={12} fill="currentColor"/>{item.rating}</span>}
                        {item.processingStatus !== "completed" && <span><Clock3 size={12}/> {processingName(item.processingStatus)}</span>}
                        {item.classification?.kinds.map(k=><span key={k}>{kindNames[k] ?? k}</span>)}
                        {[...new Set(item.analysis?.aspects?.map(a=>a.name))].map(name=><span key={name}>{name}</span>)}
                      </small>
                    </td>
                    <td><Sentiment value={item.classification?.sentiment} /></td>
                    <td><Priority item={item}/></td>
                    <td><span className={`cq-status cq-status-${item.workflowStatus}`}>{statusNames[item.workflowStatus]}</span></td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <div className="cq-pagination">
            <span>
              {total
                ? `${(page - 1) * 25 + 1}–${Math.min(page * 25, total)} из ${total}`
                : "0 отзывов"}
            </span>
            <button
              disabled={page <= 1}
              onClick={() => setFilter("page", String(page - 1))}
              aria-label="Предыдущая страница"
            >
              <ChevronLeft />
            </button>
            <span>Страница {page}</span>
            <button
              disabled={page * 25 >= total}
              onClick={() => setFilter("page", String(page + 1))}
              aria-label="Следующая страница"
            >
              <ChevronRight />
            </button>
          </div>
        </>
      )}
    </div>
  );
}
function Priority({ item }: { item: FeedbackItem }) {
  if (
    item.processingStatus === "queued" ||
    item.processingStatus === "processing"
  )
    return (
      <span className="cq-priority pending">
        <Clock3 size={13} />
        {processingName(item.processingStatus)}
      </span>
    );
  if (item.processingStatus === "failed")
    return (
      <span className="cq-priority failed">
        <AlertTriangle size={13} />
        Ошибка
      </span>
    );
  return (
    <span
      className={`cq-priority ${item.classification?.priority === "high" && item.workflowStatus !== "resolved" && item.workflowStatus !== "closed" ? "high" : "normal"}`}
    >
      {item.classification?.priority === "high" ? "Срочный" : "Обычный"}
    </span>
  );
}
function Sentiment({ value }: { value: string | undefined }) {
  return (
    <span className={`cq-sentiment ${value ? `sent-${value}` : ""}`}>
      {value ? (sentiments[value] ?? value) : "—"}
    </span>
  );
}
function processingName(v: string) {
  return v === "queued"
    ? "В очереди"
    : v === "processing"
      ? "Анализируется"
      : "Не обработан";
}
function sourceName(v: string) {
  if (v === "public_form") return "Публичная форма";
  return (
    (
      {
        manual: "Вручную",
        site: "Сайт",
        support: "Поддержка",
        other: "Другое",
      } as Record<string, string>
    )[v] ?? v
  );
}
function ErrorPanel({ error, retry }: { error: unknown; retry: () => void }) {
  return (
    <div className="cq-panel cq-load-error" role="alert">
      <AlertTriangle />
      <div>
        <b>Не удалось загрузить данные</b>
        <p>{problem(error)}</p>
        <button onClick={retry}>Повторить запрос</button>
      </div>
    </div>
  );
}

function FeedbackDrawer({
  projectId,
  id,
  onClose,
  onUpdated,
}: {
  projectId: string;
  id: string;
  onClose: () => void;
  onUpdated: () => void;
}) {
  const query = useQuery({
    queryKey: ["feedback-detail", projectId, id],
    queryFn: () => projectApi.detail(projectId, id),
    refetchInterval: (q) => {
      const s = q.state.data?.processingStatus;
      return s === "queued" || s === "processing" ? 3000 : false;
    },
  });
  const [edit, setEdit] = useState(false),
    [sentiment, setSentiment] = useState("negative"),
    [kinds, setKinds] = useState<Classification["kinds"]>([]),
    [priority, setPriority] = useState("normal");
  const mutation = useMutation({
    mutationFn: ({ status }: { status: WorkflowStatus }) =>
      projectApi.updateStatus(projectId, id, status),
    onSuccess: () => {
      onUpdated();
      void query.refetch();
    },
  });
  const correction = useMutation({
    mutationFn: () =>
      projectApi.correct(projectId, id, {
        sentiment: sentiment as Classification["sentiment"],
        kinds,
        priority: priority as Classification["priority"],
      }),
    onSuccess: () => {
      onUpdated();
      void query.refetch();
      setEdit(false);
    },
  });
  const root = useRef<HTMLDivElement>(null),
    returnFocus = useRef<HTMLElement | null>(null);
  const closeRef = useRef(onClose);
  closeRef.current = onClose;
  useEffect(() => {
    returnFocus.current = document.activeElement as HTMLElement;
    root.current?.focus();
    const key = (e: KeyboardEvent) => {
      if (e.key === "Escape") {
        e.preventDefault();
        closeRef.current();
      }
      if (e.key === "Tab" && root.current) {
        const focusable = root.current.querySelectorAll<HTMLElement>(
          'button:not(:disabled),select:not(:disabled),input:not(:disabled),summary,[tabindex="0"]',
        );
        if (!focusable.length) return;
        const first = focusable[0],
          last = focusable[focusable.length - 1];
        if (e.shiftKey && document.activeElement === first) {
          e.preventDefault();
          last.focus();
        } else if (!e.shiftKey && document.activeElement === last) {
          e.preventDefault();
          first.focus();
        }
      }
    };
    window.addEventListener("keydown", key);
    document.body.style.overflow = "hidden";
    return () => {
      window.removeEventListener("keydown", key);
      document.body.style.overflow = "";
      returnFocus.current?.focus({ preventScroll: true });
    };
  }, []);
  const item = query.data;
  return (
    <div
      className="cq-drawer-shade"
      onMouseDown={(e) => {
        if (e.target === e.currentTarget) onClose();
      }}
    >
      <section
        className="cq-drawer"
        role="dialog"
        aria-modal="true"
        aria-label="Карточка отзыва"
        tabIndex={-1}
        ref={root}
      >
        <header>
          <div>
            
            <h2>Отзыв</h2>
          </div>
          <button
            className="cq-close"
            aria-label="Закрыть карточку"
            onClick={onClose}
          >
            <X />
          </button>
        </header>
        {query.isPending ? (
          <div className="cq-loading">Загружаем отзыв…</div>
        ) : query.error ? (
          <ErrorPanel error={query.error} retry={() => void query.refetch()} />
        ) : (
          item && (
            <>
              <section className="cq-drawer-section cq-original">
                <h3>
                  {item.format === "voice" ? "Расшифровка" : "Исходный отзыв"}
                </h3>
                <blockquote>
                  {item.text || "Текст появится после завершения обработки."}
                </blockquote>
                {item.rating && (
                  <div className="cq-rating cq-large">
                    <Star size={17} fill="currentColor" />
                    {item.rating} из 5
                  </div>
                )}
              </section>
              <div className="cq-drawer-meta">
                <Priority item={item} />
                <span className={`cq-status cq-status-${item.workflowStatus}`}>
                  {statusNames[item.workflowStatus]}
                </span>
                <span>{sourceName(item.source)}</span>
                <span>
                  {dateLabel(item.occurredAt, {
                    day: "numeric",
                    month: "long",
                    year: "numeric",
                    hour: "2-digit",
                    minute: "2-digit",
                  })}
                </span>
                {item.workflowStatus === "new" && (
                  <Button
                    className="cq-primary"
                    disabled={mutation.isPending}
                    onClick={() => mutation.mutate({ status: "in_progress" })}
                  >
                    Взять в работу
                  </Button>
                )}
              </div>
              {item.processingStatus === "failed" && (
                <div className="cq-alert">
                  <AlertTriangle size={17} />
                  <div>
                    <b>Не удалось обработать отзыв</b>
                    <p>{item.error || "Повторите попытку позже."}</p>
                  </div>
                </div>
              )}
              {item.classification && (
                <section className="cq-drawer-section">
                  <h3>
                    Тональность и тип
                    {item.corrections.length ? " · исправлено оператором" : ""}
                  </h3>
                  <div className="cq-analysis-tags">
                    <Sentiment value={item.classification.sentiment} />
                    <span className="cq-kind">
                      {item.classification.kinds
                        .map((k) => kindNames[k] ?? k)
                        .join(" · ") || "Тип не определён"}
                    </span>
                  </div>
                  {item.analysis?.priorityReason && (
                    <div className="cq-reason">
                      <AlertTriangle size={16} />
                      <div>
                        <b>
                          {item.corrections.length
                            ? "Обоснование исходного прогноза"
                            : "Почему требует внимания"}
                        </b>
                        <p>{item.analysis.priorityReason}</p>
                      </div>
                    </div>
                  )}
                  {!!item.analysis?.aspects?.length && (
                    <div className="cq-aspects">
                      <h4>Аспекты и цитаты</h4>
                      {item.analysis.aspects.map((a, i) => (
                        <div key={`${a.name}-${i}`}>
                          <b>{a.name}</b>
                          <span>
                            {analysisLabels[a.sentiment.toLowerCase()] ??
                              a.sentiment}
                          </span>
                          {a.quote && <blockquote>«{a.quote}»</blockquote>}
                        </div>
                      ))}
                    </div>
                  )}
                  {!!item.analysis?.evidence?.length && (
                    <div className="cq-aspects">
                      <h4>Основания анализа</h4>
                      {item.analysis.evidence.map((e, i) => (
                        <div key={i}>
                          <b>
                            {analysisLabels[e.category.toLowerCase()] ??
                              e.category}
                          </b>
                          <blockquote>«{e.quote}»</blockquote>
                        </div>
                      ))}
                    </div>
                  )}
                </section>
              )}
              {item.analysis && (
                <Breakdown
                  analysis={item.analysis}
                  voice={item.format === "voice"}
                />
              )}
              {!!item.corrections?.length && (
                <section className="cq-drawer-section cq-correction-history">
                  <h3>История исправлений</h3>
                  {item.analysis && (
                    <details className="cq-original-classification">
                      <summary>До исправлений</summary>
                      <p>
                        {sentiments[item.analysis.sentiment] ??
                          item.analysis.sentiment}
                        {" · "}
                        {item.analysis.kinds
                          .map((kind) => kindNames[kind] ?? kind)
                          .join(", ") || "Тип не определён"}
                        {" · Приоритет: "}
                        {item.analysis.priority === "high"
                          ? "Высокий"
                          : "Обычный"}
                      </p>
                    </details>
                  )}
                  <ul>
                    {item.corrections.map((entry) => (
                      <li key={entry.id}>
                        <span>
                          {sentiments[entry.sentiment] ?? entry.sentiment}
                          {" · "}
                          {entry.kinds
                            .map((kind) => kindNames[kind] ?? kind)
                            .join(", ") || "Тип не определён"}
                          {" · Приоритет: "}
                          {entry.priority === "high" ? "Высокий" : "Обычный"}
                        </span>
                        <small>
                          {dateLabel(entry.createdAt, {
                            day: "numeric",
                            month: "long",
                            year: "numeric",
                            hour: "2-digit",
                            minute: "2-digit",
                          })}
                          {" · Автор "}
                          {entry.authorId.slice(0, 8)}
                        </small>
                      </li>
                    ))}
                  </ul>
                </section>
              )}
              <section className="cq-drawer-section">
                <div className="cq-section-title">
                  <h3>Рабочий статус</h3>
                  <select
                    value={item.workflowStatus}
                    onChange={(e) =>
                      mutation.mutate({
                        status: e.target.value as WorkflowStatus,
                      })
                    }
                    disabled={mutation.isPending}
                    aria-label="Изменить статус обращения"
                  >
                    {Object.entries(statusNames).map(([v, n]) => (
                      <option key={v} value={v}>
                        {n}
                      </option>
                    ))}
                  </select>
                </div>
                {mutation.error && (
                  <p role="alert" className="cq-error">
                    {problem(mutation.error)}
                  </p>
                )}
              </section>
              {item.processingStatus === "completed" && (
                <section className="cq-drawer-section">
                  <button
                    className="cq-text-button cq-correction-toggle"
                    onClick={() => {
                      setSentiment(
                        item.classification?.sentiment ?? "negative",
                      );
                      setKinds(item.classification?.kinds ?? []);
                      setPriority(item.classification?.priority ?? "normal");
                      setEdit(!edit);
                    }}
                  >
                    <Settings2 size={16} />
                    Исправить классификацию
                  </button>
                  {edit && (
                    <form
                      className="cq-correction"
                      onSubmit={(e) => {
                        e.preventDefault();
                        correction.mutate();
                      }}
                    >
                      <label>
                        Тональность
                        <select
                          value={sentiment}
                          onChange={(e) => setSentiment(e.target.value)}
                        >
                          {Object.entries(sentiments).map(([v, n]) => (
                            <option value={v} key={v}>
                              {n}
                            </option>
                          ))}
                        </select>
                      </label>
                      <fieldset className="cq-kind-checkboxes">
                        <legend>Тип обращения</legend>
                        {Object.entries(kindNames).map(([value, name]) => (
                          <label key={value}>
                            <input
                              type="checkbox"
                              checked={kinds.includes(
                                value as Classification["kinds"][number],
                              )}
                              onChange={() =>
                                setKinds((current) =>
                                  current.includes(
                                    value as Classification["kinds"][number],
                                  )
                                    ? current.filter((entry) => entry !== value)
                                    : [
                                        ...current,
                                        value as Classification["kinds"][number],
                                      ],
                                )
                              }
                            />
                            {name}
                          </label>
                        ))}
                      </fieldset>
                      <label>
                        Приоритет
                        <select
                          value={priority}
                          onChange={(e) => setPriority(e.target.value)}
                        >
                          <option value="normal">Обычный</option>
                          <option value="high">Высокий</option>
                        </select>
                      </label>
                      {correction.error && (
                        <p role="alert" className="cq-error">
                          {problem(correction.error)}
                        </p>
                      )}
                      <Button
                        className="cq-primary"
                        disabled={correction.isPending || kinds.length === 0}
                      >
                        {correction.isPending
                          ? "Сохраняем…"
                          : "Сохранить исправление"}
                      </Button>
                    </form>
                  )}
                </section>
              )}
              <div className="cq-drawer-foot">
                <span>
                  Источник: {sourceName(item.source)} ·{" "}
                  {item.format === "voice" ? "Голос" : "Текст"}
                </span>
                <span>ID {item.id.slice(0, 8)}</span>
              </div>
            </>
          )
        )}
      </section>
    </div>
  );
}
