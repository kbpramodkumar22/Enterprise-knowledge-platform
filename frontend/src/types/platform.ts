export type NavTab =
  | "dashboard"
  | "documents"
  | "upload"
  | "approvals"
  | "assistant"
  | "audit"
  | "settings";

export type ReviewStatus =
  | "pending_review"
  | "in_review"
  | "approved"
  | "rejected"
  | "archived";

export type ProcessingStatus =
  | "uploaded"
  | "queued"
  | "processing"
  | "completed"
  | "failed";

export type EnrichmentStatus =
  | "pending"
  | "queued"
  | "processing"
  | "completed"
  | "failed"
  | "skipped_low_quality";

export type SensitivitySuggestion =
  | "public"
  | "internal"
  | "confidential"
  | "restricted"
  | "unknown";

export type SupportedFormat = "PDF" | "DOCX" | "XLSX" | "PPTX";

export type ProductRole = "contributor" | "approver" | "viewer";

export interface UserPersona {
  id: string;
  name: string;
  email: string;
  role: ProductRole;
  backendRole: "uploader" | "reviewer" | "authenticated";
  department: string;
}

export interface NamedEntity {
  name: string;
  entityType: string;
  evidence?: string;
}

export interface ImportantDate {
  label: string;
  dateValue: string;
  evidence?: string;
}

export interface EvidenceReference {
  field: string;
  excerpt: string;
  location?: string;
}

export interface ConfidenceScores {
  overall: number;
  title?: number;
  summary?: number;
  classification?: number;
  entities?: number;
  sensitivity?: number;
}

export interface AIMetadata {
  title: string | null;
  shortSummary: string | null;
  detailedSummary: string | null;
  documentType: string | null;
  primaryCategory: string | null;
  subcategories: string[];
  keywords: string[];
  topics: string[];
  departmentSuggestion: string | null;
  language: string | null;
  namedEntities: NamedEntity[];
  importantDates: ImportantDate[];
  sensitivitySuggestion: SensitivitySuggestion;
  confidenceScores: ConfidenceScores;
  evidence: EvidenceReference[];
  insufficientEvidenceFields: string[];
  provider: "gemini" | "claude";
  model: string;
  totalTokens?: number;
  latencyMs?: number;
}

export interface DocumentVersionItem {
  id: string;
  versionNumber: number;
  isCurrent: boolean;
  supersedesVersionId?: string | null;
  originalFilename: string;
  storedFilename: string;
  fileFormat: SupportedFormat;
  sizeBytes: number;
  pageCount: number | null;
  sha256Checksum: string;
  uploadedByName: string;
  createdAt: string;
}

export interface ExtractedPagePreview {
  label: string;
  text: string;
}

export interface EnterpriseDocument {
  id: string;
  title: string;
  originalFilename: string;
  fileFormat: SupportedFormat;
  category: string;
  department: string;
  uploaderId: string;
  uploaderName: string;
  uploaderEmail: string;
  ownerId: string;
  ownerName: string;
  reviewStatus: ReviewStatus;
  reviewedByName?: string | null;
  reviewedAt?: string | null;
  reviewNotes?: string | null;
  processingStatus: ProcessingStatus;
  enrichmentStatus: EnrichmentStatus;
  extractionQualityPct: number | null;
  currentVersion: number;
  updatedAt: string;
  createdAt: string;
  versions: DocumentVersionItem[];
  extractedPreview: ExtractedPagePreview[];
  aiMetadata: AIMetadata | null;
}

export interface AuditLogEntry {
  id: string;
  documentId: string;
  documentTitle: string;
  actorName: string;
  actorEmail: string;
  action:
    | "document_created"
    | "version_uploaded"
    | "version_superseded"
    | "processing_completed"
    | "processing_failed"
    | "duplicate_detected"
    | "review_updated";
  previousState?: string;
  newState?: string;
  note?: string;
  createdAt: string;
}

export interface KnowledgeCitation {
  documentId: string;
  documentTitle: string;
  pageLabel: string;
  excerpt: string;
}

export interface AssistantMessage {
  id: string;
  role: "user" | "assistant";
  content: string;
  citations?: KnowledgeCitation[];
  timestamp: string;
}
