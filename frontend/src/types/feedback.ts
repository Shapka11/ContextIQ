export type Sentiment =
  | "positive"
  | "negative"
  | "neutral"
  | "mixed"
  | "very_positive"
  | "very_negative"
  | "mostly_positive"
  | "mostly_negative"
  | "undetermined";
export type FeedbackKind =
  "complaint" | "suggestion" | "thanks" | "question" | "comparison" | "other";
export type Priority = "normal" | "high";
export type WorkflowStatus =
  "new" | "in_progress" | "waiting" | "resolved" | "closed";
export type ProcessingStatus = "queued" | "processing" | "completed" | "failed";
export interface Project {
  id: string;
  name: string;
  count: number;
}
export interface AccountSession {
  userId: string;
  email: string;
  token: string;
  expiresAt: string;
}
export interface ReviewAnalysis {
  text: string;
  sentiment: Sentiment;
  kinds: FeedbackKind[];
  priority: Priority;
  priorityReason: string | null;
  emotion: string | null;
  modelVersion: string | null;
  evidence?: { category: string; quote: string }[] | null;
  aspects?: { name: string; sentiment: string; quote: string }[] | null;
  emotionScores?: Record<string, number> | null;
  spectrum?: Record<string, number> | null;
  cues?: string[] | null;
  textEmotions?: string[] | null;
  signal?: unknown;
}
export interface Classification {
  sentiment: Sentiment;
  kinds: FeedbackKind[];
  priority: Priority;
}
export interface ClassificationCorrection extends Classification {
  id: string;
  authorId: string;
  createdAt: string;
}
export interface FeedbackItem {
  id: string;
  projectId: string;
  text: string;
  source: string;
  format: "text" | "voice";
  rating: number | null;
  externalId: string | null;
  occurredAt: string;
  createdAt: string;
  metadata: Record<string, unknown> | null;
  processingStatus: ProcessingStatus;
  workflowStatus: WorkflowStatus;
  error: string | null;
  analysis: ReviewAnalysis | null;
  classification: Classification | null;
  corrections: ClassificationCorrection[];
}
export interface CreateFeedback {
  text: string;
  source?: string;
  rating?: number | null;
  externalId?: string | null;
  occurredAt?: string | null;
  metadata?: Record<string, unknown> | null;
}
export interface FeedbackAccepted {
  id: string;
  processingStatus: ProcessingStatus;
}
export interface FeedbackFilters {
  q?: string;
  format?: string;
  processingStatus?: string;
  textEmotion?: string;
  from?: string;
  to?: string;
  source?: string;
  sentiment?: string;
  kind?: string;
  priority?: string;
  status?: string;
  flag?: string;
  topic?: string;
  rating?: string;
  sort?: string;
  page?: number;
  pageSize?: number;
}
export interface FeedbackPage {
  items: FeedbackItem[];
  total: number;
  page: number;
  pageSize: number;
}
export interface AnalyticsMetric {
  value: number | null;
  filters: FeedbackFilters;
}
export interface ProjectAnalytics {
  total: AnalyticsMetric;
  negativeShare: AnalyticsMetric;
  averageRating: AnalyticsMetric;
  urgentOpen: AnalyticsMetric;
  highRatingComplaints: AnalyticsMetric;
  daily: {
    date: string;
    total: number;
    negative: number;
    negativeTone: number;
    filters: FeedbackFilters;
  }[];
  classified: AnalyticsMetric;
  processed: AnalyticsMetric;
  negativeTone: AnalyticsMetric & { denominator: number };
  rated: AnalyticsMetric;
  processingStatuses: CountGroup[];
  sentiments: CountGroup[];
  kinds: CountGroup[];
  sources: CountGroup[];
  formats: CountGroup[];
  ratings: CountGroup[];
  latest: Preview[];
  urgent: Preview[];
  models: ModelSummary;
  topics: { name: string; count: number; filters: FeedbackFilters }[];
}
export interface ImportColumns {
  text: string;
  source?: string;
  rating?: string;
  externalId?: string;
  occurredAt?: string;
}
export interface ImportError {
  row: number;
  message: string;
}
export interface ImportJob {
  id: string;
  projectId: string;
  fileName: string;
  status: ProcessingStatus;
  total: number;
  processed: number;
  accepted: number;
  duplicates: number;
  failed: number;
  errors: ImportError[];
  createdAt: string;
}

export interface CollectionLink {
  status: "disabled" | "active" | "paused";
  path: string | null;
  lastReceivedAt: string | null;
  receivedCount: number;
}

export interface PublicForm {
  name: string;
}

export interface PublicSubmission {
  text: string;
  rating: number | null;
  submissionId: string;
}

export interface CountGroup {
  name: string;
  count: number;
  filters: FeedbackFilters;
}
export interface Preview {
  id: string;
  text: string;
  occurredAt: string;
  source: string;
  format: string;
  sentiment: string | null;
  priorityReason: string | null;
  priorityCorrected: boolean;
  processingStatus: string;
}
type Observation = { name: string; count: number };
type ModelGroup<T> = {
  prediction?: "text" | "text_audio" | "unspecified";
  modelVersion: string | null;
  format: string;
  available: number;
  labels: T[];
};
export interface ModelSummary {
  versions: { name: string | null; count: number; formats: Observation[] }[];
  textEmotions: {
    withoutLabels?: number;
    available: number;
    labels: CountGroup[];
  };
  dominantEmotion: { available: number; groups: ModelGroup<Observation>[] };
  spectrum: {
    available: number;
    groups: ModelGroup<Observation & { mean: number }>[];
  };
  correctionCount: number;
  correctedReviews: number;
}
