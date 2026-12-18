import { http } from "./http";
import type {
  AccountSession,
  Classification,
  CreateFeedback,
  FeedbackAccepted,
  FeedbackFilters,
  FeedbackItem,
  FeedbackPage,
  ImportColumns,
  ImportJob,
  Project,
  ProjectAnalytics,
  WorkflowStatus,
} from "../types/api";

function query(filters: FeedbackFilters = {}) {
  const parameters = new URLSearchParams();
  Object.entries(filters).forEach(([key, value]) => {
    if (value !== undefined && value !== null && value !== "")
      parameters.set(key, String(value));
  });
  return parameters.size ? `?${parameters}` : "";
}
const base = (id: string) => `/api/v1/projects/${encodeURIComponent(id)}`;
export const accountApi = {
  login: (email: string, password: string) =>
    http<AccountSession>("/api/accounts/login", {
      method: "POST",
      body: JSON.stringify({ email, password }),
    }),
  register: (email: string, password: string) =>
    http<AccountSession>("/api/accounts/register", {
      method: "POST",
      body: JSON.stringify({ email, password }),
    }),
  logout: () => http<void>("/api/accounts/logout", { method: "POST" }),
};
export const projectApi = {
  list: () => http<Project[]>("/api/v1/projects"),
  create: (name: string) =>
    http<Project>("/api/v1/projects", {
      method: "POST",
      body: JSON.stringify({ name }),
    }),
  feedback: (id: string, filters: FeedbackFilters = {}, signal?: AbortSignal) =>
    http<FeedbackPage>(`${base(id)}/feedback${query(filters)}`, { signal }),
  detail: (id: string, feedbackId: string) =>
    http<FeedbackItem>(`${base(id)}/feedback/${feedbackId}`),
  add: (id: string, input: CreateFeedback) =>
    http<FeedbackAccepted>(`${base(id)}/feedback`, {
      method: "POST",
      body: JSON.stringify(input),
    }),
  voice: (
    id: string,
    file: Blob,
    metadata: Omit<CreateFeedback, "text"> = {},
  ) => {
    const body = new FormData();
    body.append("file", file, "review.wav");
    Object.entries(metadata).forEach(([key, value]) => {
      if (value !== undefined && value !== null)
        body.append(
          key,
          typeof value === "object" ? JSON.stringify(value) : String(value),
        );
    });
    return http<FeedbackAccepted>(`${base(id)}/feedback/voice`, {
      method: "POST",
      body,
    });
  },
  updateStatus: (
    id: string,
    feedbackId: string,
    workflowStatus: WorkflowStatus,
  ) =>
    http<FeedbackItem>(`${base(id)}/feedback/${feedbackId}`, {
      method: "PATCH",
      body: JSON.stringify({ workflowStatus }),
    }),
  correct: (id: string, feedbackId: string, input: Classification) =>
    http<FeedbackItem>(`${base(id)}/feedback/${feedbackId}/corrections`, {
      method: "POST",
      body: JSON.stringify(input),
    }),
  analytics: (id: string, filters: FeedbackFilters = {}) =>
    http<ProjectAnalytics>(`${base(id)}/analytics${query(filters)}`),
  importCsv: (id: string, file: File, columns: ImportColumns) => {
    const body = new FormData();
    body.append("file", file);
    body.append("columns", JSON.stringify(columns));
    return http<ImportJob>(`${base(id)}/imports`, { method: "POST", body });
  },
  importJob: (id: string, jobId: string) =>
    http<ImportJob>(`${base(id)}/imports/${jobId}`),
  imports: (id: string) => http<ImportJob[]>(`${base(id)}/imports`),
};
