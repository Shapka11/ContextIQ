import { useEffect, useState } from "react";
import { NavLink, Outlet, useLocation, Link } from "react-router-dom";
import { Fingerprint, Moon, Sun, UserRound } from "lucide-react";
import { motion } from "motion/react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Brand } from "./Brand";
import { healthApi } from "../../api";
import { useSession } from "../../hooks/useSession";
const links = [
  {
    to: "/cabinet",
    label: "Рабочее пространство",
    short: "Работа",
    icon: UserRound,
  },
];
export function AppLayout() {
  const location = useLocation();
  useEffect(() => {
    window.scrollTo({ top: 0, behavior: "instant" });
  }, [location.pathname]);
  const token = useSession();
  const client = useQueryClient();
  const [light, setLight] = useState(
    () => localStorage.getItem("contextiq.theme") === "light",
  );
  useEffect(() => {
    document.documentElement.dataset.theme = light ? "light" : "dark";
    localStorage.setItem("contextiq.theme", light ? "light" : "dark");
  }, [light]);
  useEffect(() => {
    if (!token) client.clear();
  }, [token, client]);
  const health = useQuery({
    queryKey: ["health"],
    queryFn: ({ signal }) => healthApi.get(signal),
    retry: false,
    refetchInterval: 60_000,
  });
  return (
    <div className="app-shell">
      <a href="#main" className="skip-link">
        К содержимому
      </a>
      <aside className="sidebar">
        <Brand />
        <div className="sidebar-caption">КОНТЕКСТ ОБРАТНОЙ СВЯЗИ</div>
        <nav aria-label="Основная навигация">
          {links.map(({ to, label, icon: Icon }) => (
            <NavLink
              key={to}
              to={to}
              className={({ isActive }) =>
                `nav-item ${isActive ? "active" : ""}`
              }
            >
              <Icon size={20} />
              {label}
            </NavLink>
          ))}
        </nav>
        <div className="sidebar-footer">
          <span className="avatar">
            <Fingerprint size={20} />
          </span>
          <div>
            <strong>ContextIQ</strong>
            <small>Рабочее пространство</small>
          </div>
          <span className="status-dot" />
        </div>
      </aside>
      <div className="app-body">
        <header className="topbar">
          <div className="breadcrumb">
            <Link to="/cabinet">Рабочее пространство</Link> <span>/</span>{" "}
            <strong>
              {links.find((l) => l.to === location.pathname)?.label ??
                "ContextIQ"}
            </strong>
          </div>
          <Brand />
          <div className="topbar-right">
            <span className={`connection ${health.isError ? "offline" : ""}`}>
              <span className="status-dot" />
              {health.isPending
                ? "Подключаемся"
                : health.isError
                  ? "Сервис недоступен"
                  : "Анализ доступен"}
            </span>
            <button
              className="icon-button"
              onClick={() => setLight(!light)}
              aria-label={light ? "Тёмная тема" : "Светлая тема"}
            >
              {light ? <Moon size={19} /> : <Sun size={19} />}
            </button>
            <Link
              to="/cabinet"
              className="avatar small"
              aria-label="Рабочее пространство"
            >
              C
            </Link>
          </div>
        </header>
        {!token && (
          <div className="demo-banner">
            Сессия недоступна или истекла.{" "}
            <Link to="/">Начать новую сессию →</Link>
          </div>
        )}
        <main id="main" className="main-content">
          <motion.div
            key={location.pathname}
            initial={{ opacity: 0, y: 8 }}
            animate={{ opacity: 1, y: 0 }}
            exit={{ opacity: 0 }}
            transition={{ duration: 0.18 }}
          >
            <Outlet />
          </motion.div>
          <footer className="page-footer">
            <span>
              ContextIQ <span className="muted">· В твоём ритме</span>
            </span>
            <span>
              <Fingerprint size={13} /> Личное остаётся личным
            </span>
          </footer>
        </main>
        <nav className="mobile-nav" aria-label="Мобильная навигация">
          {links.map(({ to, short, icon: Icon }) => (
            <NavLink key={to} to={to}>
              <Icon size={20} />
              <span>{short}</span>
            </NavLink>
          ))}
        </nav>
      </div>
    </div>
  );
}
