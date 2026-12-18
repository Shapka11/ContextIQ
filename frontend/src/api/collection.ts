import { http } from "./http";
import type { CollectionLink, PublicForm, PublicSubmission } from "../types/feedback";

const linkPath = (id: string) => `/api/v1/projects/${encodeURIComponent(id)}/collection-link`;
const formPath = (token: string) => `/api/v1/public/forms/${encodeURIComponent(token)}`;
const anonymous = {
  anonymous: true,
  credentials: "omit",
  referrerPolicy: "no-referrer",
} as const;

export const collectionApi = {
  get: (id: string, signal?: AbortSignal) => http<CollectionLink>(linkPath(id), { signal }),
  create: (id: string) => http<CollectionLink>(linkPath(id), { method: "POST" }),
  setEnabled: (id: string, enabled: boolean) =>
    http<CollectionLink>(linkPath(id), { method: "PATCH", body: JSON.stringify({ enabled }) }),
  rotate: (id: string) => http<CollectionLink>(`${linkPath(id)}/rotate`, { method: "POST" }),
};

export const publicFormApi = {
  get: (token: string, signal?: AbortSignal) =>
    http<PublicForm>(formPath(token), { ...anonymous, signal }),
  submit: (token: string, input: PublicSubmission) =>
    http<void>(formPath(token), {
      ...anonymous,
      method: "POST",
      body: JSON.stringify(input),
      emptyResponse: true,
    }),
};
