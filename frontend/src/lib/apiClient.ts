const API_BASE_URL =
  (import.meta.env.VITE_API_BASE_URL as string | undefined)?.replace(/\/+$/, "") || "/api";

export interface HealthResponse {
  status: string;
  application: string;
}

export interface AuthMeResponse {
  user_id: string;
  email: string | null;
  raw_role: string | null;
  product_role: "contributor" | "approver" | "viewer";
  can_contribute: boolean;
  can_approve: boolean;
  is_viewer: boolean;
}

export interface WorkspaceDocumentItem {
  document_id: string;
  review_status: string;
  is_approved_knowledge: boolean;
  reviewed_by: string | null;
  reviewed_at: string | null;
  review_notes: string | null;
  uploader_id: string | null;
  document_owner_id: string | null;
  title: string | null;
  document_type: string | null;
  department: string | null;
  created_at: string | null;
  updated_at: string | null;
}

export interface WorkspaceDocumentsResponse {
  role: string;
  count: number;
  documents: WorkspaceDocumentItem[];
}

export interface UploadResponse {
  status: string;
  original_filename: string;
  stored_filename: string;
  size_bytes: number;
}

export class ApiClientError extends Error {
  status: number;
  detail: unknown;

  constructor(status: number, message: string, detail?: unknown) {
    super(message);
    this.status = status;
    this.detail = detail;
  }
}

async function requestJson<T>(
  path: string,
  options: RequestInit = {},
  accessToken?: string | null
): Promise<T> {
  const headers = new Headers(options.headers);
  if (accessToken) {
    headers.set("Authorization", `Bearer ${accessToken}`);
  }
  if (!(options.body instanceof FormData) && !headers.has("Content-Type")) {
    headers.set("Content-Type", "application/json");
  }

  const response = await fetch(`${API_BASE_URL}${path}`, {
    ...options,
    headers,
  });

  const payload = await response.json().catch(() => null);
  if (!response.ok) {
    const message =
      (payload && typeof payload.detail === "string" && payload.detail) ||
      (payload && payload.detail?.message) ||
      `HTTP ${response.status}`;
    throw new ApiClientError(response.status, message, payload?.detail);
  }
  return payload as T;
}

export const platformApi = {
  checkHealth(): Promise<HealthResponse> {
    return requestJson<HealthResponse>("/health");
  },

  uploadDocument(file: File, accessToken: string): Promise<UploadResponse> {
    const formData = new FormData();
    formData.append("file", file);
    return requestJson<UploadResponse>(
      "/documents/upload",
      { method: "POST", body: formData },
      accessToken
    );
  },

  triggerEnrichment(documentId: string, accessToken: string, asyncMode = false) {
    return requestJson(
      `/documents/${documentId}/enrich?async_mode=${asyncMode}`,
      { method: "POST" },
      accessToken
    );
  },

  retryEnrichment(documentId: string, accessToken: string) {
    return requestJson(`/documents/${documentId}/enrich/retry`, { method: "POST" }, accessToken);
  },

  getEnrichedMetadata(documentId: string, accessToken: string) {
    return requestJson(`/documents/${documentId}/metadata`, {}, accessToken);
  },

  submitForReview(documentId: string, notes: string | undefined, accessToken: string) {
    return requestJson(
      `/documents/${documentId}/submit-review`,
      { method: "POST", body: JSON.stringify({ notes }) },
      accessToken
    );
  },

  approveDocument(documentId: string, reviewNotes: string | undefined, accessToken: string) {
    return requestJson(
      `/documents/${documentId}/approve`,
      { method: "POST", body: JSON.stringify({ review_notes: reviewNotes }) },
      accessToken
    );
  },

  rejectDocument(documentId: string, reviewNotes: string, accessToken: string) {
    return requestJson(
      `/documents/${documentId}/reject`,
      { method: "POST", body: JSON.stringify({ review_notes: reviewNotes }) },
      accessToken
    );
  },

  listApprovedDocuments(accessToken: string) {
    return requestJson("/documents/approved", {}, accessToken);
  },

  getAuthMe(accessToken: string): Promise<AuthMeResponse> {
    return requestJson<AuthMeResponse>("/auth/me", {}, accessToken);
  },

  listWorkspaceDocuments(accessToken: string): Promise<WorkspaceDocumentsResponse> {
    return requestJson<WorkspaceDocumentsResponse>("/documents/workspace", {}, accessToken);
  },

  listAuditLogs(accessToken: string) {
    return requestJson("/documents/audit-logs", {}, accessToken);
  },
};
