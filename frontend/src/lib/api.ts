import axios, { AxiosInstance } from "axios";

const BASE_URL = process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000";

export const apiClient: AxiosInstance = axios.create({
  baseURL: `${BASE_URL}/api/v1`,
  timeout: 120_000,
});

apiClient.interceptors.request.use((config) => {
  if (typeof window !== "undefined") {
    const token = localStorage.getItem("docmindx_token");
    if (token) config.headers.Authorization = `Bearer ${token}`;
  }
  return config;
});

apiClient.interceptors.response.use(
  (r) => r,
  (err) => {
    if (err.response?.status === 401 && typeof window !== "undefined") {
      localStorage.removeItem("docmindx_token");
      window.location.href = "/login";
    }
    return Promise.reject(err);
  }
);

export const authApi = {
  login: (email: string, password: string) =>
    apiClient.post("/auth/login", { email, password }),
  register: (email: string, password: string, full_name?: string) =>
    apiClient.post("/auth/register", { email, password, full_name }),
  me: () => apiClient.get("/auth/me"),
};

export const documentsApi = {
  upload: (formData: FormData) =>
    apiClient.post("/documents/upload", formData, { headers: { "Content-Type": "multipart/form-data" } }),
  uploadBatch: (formData: FormData) =>
    apiClient.post("/documents/upload/batch", formData, { headers: { "Content-Type": "multipart/form-data" } }),
  list: (params?: Record<string, unknown>) => apiClient.get("/documents", { params }),
  get: (id: string) => apiClient.get(`/documents/${id}`),
  status: (id: string) => apiClient.get(`/documents/${id}/status`),
  reprocess: (id: string) => apiClient.post(`/documents/${id}/reprocess`),
  delete: (id: string) => apiClient.delete(`/documents/${id}`),
  correct: (id: string, data: unknown) => apiClient.post(`/documents/${id}/corrections`, data),
  links: (id: string) => apiClient.get(`/documents/${id}/links`),
};

export const qaApi = {
  ask: (question: string, document_ids?: string[], top_k = 5) =>
    apiClient.post("/qa", { question, document_ids, top_k }),
};

export const anomaliesApi = {
  list: (params?: Record<string, unknown>) => apiClient.get("/anomalies", { params }),
  review: (id: string, outcome: string) =>
    apiClient.post(`/anomalies/${id}/review`, null, { params: { outcome } }),
};

export const reportsApi = {
  generate: (data: unknown) => apiClient.post("/reports/generate", data),
};

export const analyticsApi = { dashboard: () => apiClient.get("/analytics/dashboard") };

export const evaluationApi = {
  metrics: () => apiClient.get("/evaluation/metrics"),
  alQueue: () => apiClient.get("/evaluation/active-learning-queue"),
};

// Types
export interface Document {
  id: string; filename: string; original_name: string; file_type: string;
  file_size_bytes: number; storage_url?: string; page_count: number;
  doc_type?: string; classification_confidence?: number; classification_model?: string;
  status: string; error_message?: string; ocr_engine?: string; created_at: string;
  fields: ExtractedField[]; tables: Table[]; anomalies: Anomaly[];
}
export interface ExtractedField {
  id: string; field_name: string; raw_value?: string; normalized_value?: string;
  confidence?: number; source_page?: number; source_bbox?: BBox;
  extraction_method?: string; is_corrected: boolean; corrected_value?: string;
}
export interface Table {
  id: string; table_index: number; page_number: number; bbox?: BBox;
  headers: string[]; rows: (string|null)[][]; num_rows: number; num_cols: number;
  confidence?: number; table_type?: string;
}
export interface Anomaly {
  id: string; anomaly_type: string; severity: string; risk_score?: number;
  confidence?: number; description?: string; evidence?: Record<string, unknown>;
  detection_method?: string; is_reviewed: boolean; review_outcome?: string;
}
export interface BBox { x0: number; y0: number; x1: number; y1: number; }
export interface EvidenceCard {
  document_id: string; document_name: string; page_number?: number;
  chunk_type: string; content: string; relevance_score: number;
}
