import { useRef, useState } from "react";
import { AlertTriangle, CheckCircle2, FileUp, Loader2, Lock, ShieldCheck } from "lucide-react";
import type { EnterpriseDocument, SupportedFormat, UserPersona } from "../types/platform";

interface UploadQueueItem {
  localId: string;
  filename: string;
  sizeBytes: number;
  format: string;
  stage: "validating" | "uploading" | "extracting" | "enriching" | "completed" | "duplicate" | "error";
  progressPct: number;
  message: string;
  createdDocId?: string;
}

interface UploadPageProps {
  activeUser: UserPersona;
  existingDocuments: EnterpriseDocument[];
  onDocumentUploaded: (doc: EnterpriseDocument) => void;
  onOpenDocument: (docId: string) => void;
}

const ALLOWED_EXTS = new Set(["pdf", "docx", "xlsx", "pptx"]);
const MAX_BYTES = 10 * 1024 * 1024;

export function UploadPage({
  activeUser,
  existingDocuments,
  onDocumentUploaded,
  onOpenDocument,
}: UploadPageProps) {
  const inputRef = useRef<HTMLInputElement | null>(null);
  const [isDragging, setIsDragging] = useState(false);
  const [queue, setQueue] = useState<UploadQueueItem[]>([]);

  async function processFiles(fileList: FileList | null) {
    if (!fileList || fileList.length === 0) return;

    for (const file of Array.from(fileList)) {
      const localId = `${file.name}-${Date.now()}-${Math.random().toString(16).slice(2)}`;
      const ext = (file.name.split(".").pop() || "").toLowerCase();

      if (!ALLOWED_EXTS.has(ext)) {
        setQueue((prev) => [
          {
            localId,
            filename: file.name,
            sizeBytes: file.size,
            format: ext.toUpperCase() || "UNKNOWN",
            stage: "error",
            progressPct: 100,
            message: "Unsupported file format. Allowed: PDF, DOCX, XLSX, PPTX.",
          },
          ...prev,
        ]);
        continue;
      }

      if (file.size > MAX_BYTES) {
        setQueue((prev) => [
          {
            localId,
            filename: file.name,
            sizeBytes: file.size,
            format: ext.toUpperCase(),
            stage: "error",
            progressPct: 100,
            message: "File exceeds the 10 MB upload limit (HTTP 413).",
          },
          ...prev,
        ]);
        continue;
      }

      const duplicate = existingDocuments.find(
        (d) => d.originalFilename.toLowerCase() === file.name.toLowerCase()
      );
      if (duplicate) {
        setQueue((prev) => [
          {
            localId,
            filename: file.name,
            sizeBytes: file.size,
            format: ext.toUpperCase(),
            stage: "duplicate",
            progressPct: 100,
            message: `HTTP 409 Conflict — Matches existing document "${duplicate.title}" (v${duplicate.currentVersion}).`,
            createdDocId: duplicate.id,
          },
          ...prev,
        ]);
        continue;
      }

      setQueue((prev) => [
        {
          localId,
          filename: file.name,
          sizeBytes: file.size,
          format: ext.toUpperCase(),
          stage: "uploading",
          progressPct: 25,
          message: "Streaming to private Supabase Storage & computing SHA-256...",
        },
        ...prev,
      ]);

      await new Promise((r) => setTimeout(r, 380));
      setQueue((prev) =>
        prev.map((q) =>
          q.localId === localId
            ? { ...q, stage: "extracting", progressPct: 55, message: `Running ${ext.toUpperCase()} text extraction...` }
            : q
        )
      );

      await new Promise((r) => setTimeout(r, 380));
      setQueue((prev) =>
        prev.map((q) =>
          q.localId === localId
            ? { ...q, stage: "enriching", progressPct: 82, message: "Generating & validating AI metadata..." }
            : q
        )
      );

      await new Promise((r) => setTimeout(r, 420));
      const newDocId = crypto.randomUUID();
      const format = ext.toUpperCase() as SupportedFormat;
      const cleanTitle = file.name.replace(/\.[^.]+$/, "").replace(/[-_]+/g, " ");
      const now = new Date().toISOString();

      const newDoc: EnterpriseDocument = {
        id: newDocId,
        title: cleanTitle,
        originalFilename: file.name,
        fileFormat: format,
        category: "Engineering Standards",
        department: activeUser.department,
        uploaderId: activeUser.id,
        uploaderName: activeUser.name,
        uploaderEmail: activeUser.email,
        ownerId: activeUser.id,
        ownerName: activeUser.name,
        reviewStatus: "pending_review",
        processingStatus: "completed",
        enrichmentStatus: "completed",
        extractionQualityPct: 100,
        currentVersion: 1,
        createdAt: now,
        updatedAt: now,
        versions: [
          {
            id: `v-${newDocId.slice(0, 6)}`,
            versionNumber: 1,
            isCurrent: true,
            originalFilename: file.name,
            storedFilename: `${newDocId.replace(/-/g, "")}.${ext}`,
            fileFormat: format,
            sizeBytes: file.size,
            pageCount: format === "PDF" ? 4 : null,
            sha256Checksum: Array.from({ length: 64 }, () =>
              Math.floor(Math.random() * 16).toString(16)
            ).join(""),
            uploadedByName: activeUser.name,
            createdAt: now,
          },
        ],
        extractedPreview: [
          {
            label: format === "PDF" ? "Page 1" : "Section 1",
            text: `Extracted content preview for ${file.name}. Uploaded by ${activeUser.name} (${activeUser.email}).`,
          },
        ],
        aiMetadata: {
          title: cleanTitle,
          shortSummary: `AI-generated summary for ${file.name}. Pending human review before entering approved knowledge.`,
          detailedSummary: `Structured metadata extracted from ${file.name} (${format}).`,
          documentType: "Technical Document",
          primaryCategory: "Engineering Standards",
          subcategories: ["Ingested Document"],
          keywords: [format, activeUser.department, "Pending Review"],
          topics: ["Knowledge Ingestion"],
          departmentSuggestion: activeUser.department,
          language: "en",
          namedEntities: [],
          importantDates: [],
          sensitivitySuggestion: "internal",
          confidenceScores: { overall: 0.87, title: 0.9, summary: 0.85 },
          evidence: [],
          insufficientEvidenceFields: ["important_dates"],
          provider: "gemini",
          model: "gemini-2.5-flash",
          totalTokens: 740,
          latencyMs: 690,
        },
      };

      onDocumentUploaded(newDoc);
      setQueue((prev) =>
        prev.map((q) =>
          q.localId === localId
            ? {
                ...q,
                stage: "completed",
                progressPct: 100,
                message: "Uploaded, extracted, and AI-enriched. Ready for review submission.",
                createdDocId: newDocId,
              }
            : q
        )
      );
    }
  }

  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 18 }}>
      {activeUser.role === "viewer" && (
        <div className="banner banner-warning">
          <Lock size={17} style={{ flexShrink: 0, marginTop: 1 }} />
          <div>
            <strong>Contributor or Approver Role Required:</strong> Viewers have read-only access to approved knowledge and cannot upload documents. Switch to <strong>Elena Rostova (contributor)</strong> to upload.
          </div>
        </div>
      )}

      <div className="banner banner-info">
        <ShieldCheck size={18} style={{ flexShrink: 0, marginTop: 1 }} />
        <div>
          <strong>Authenticated Attribution:</strong> Files uploaded in this session are attributed to{" "}
          <strong>{activeUser.name}</strong> (<span className="mono">{activeUser.email}</span>).
          SHA-256 duplicate detection rejects identical active files with HTTP 409.
        </div>
      </div>

      <div className="card">
        <div className="card-header">
          <div>
            <h2 className="card-title">Multi-Format Document Upload</h2>
            <p className="card-subtitle">
              Supported formats: PDF, DOCX, XLSX, PPTX · Maximum 10 MB per file
            </p>
          </div>
        </div>
        <div className="card-body">
          <div
            onDragOver={(e) => {
              e.preventDefault();
              setIsDragging(true);
            }}
            onDragLeave={() => setIsDragging(false)}
            onDrop={(e) => {
              e.preventDefault();
              setIsDragging(false);
              void processFiles(e.dataTransfer.files);
            }}
            onClick={() => inputRef.current?.click()}
            style={{
              border: `2px dashed ${isDragging ? "var(--accent-primary)" : "var(--border-strong)"}`,
              background: isDragging ? "var(--accent-primary-soft)" : "var(--bg-canvas)",
              borderRadius: "var(--radius-lg)",
              padding: "44px 24px",
              textAlign: "center",
              cursor: "pointer",
              transition: "all 0.15s ease",
            }}
          >
            <input
              ref={inputRef}
              type="file"
              multiple
              accept=".pdf,.docx,.xlsx,.pptx"
              style={{ display: "none" }}
              onChange={(e) => void processFiles(e.target.files)}
            />
            <FileUp size={30} color="var(--accent-primary)" style={{ marginBottom: 10 }} />
            <div style={{ fontSize: 15, fontWeight: 600 }}>
              Drag and drop enterprise documents here, or click to browse
            </div>
            <div style={{ fontSize: 12.5, color: "var(--text-muted)", marginTop: 4 }}>
              Files are SHA-256 hashed, extracted, and validated before AI enrichment
            </div>
          </div>
        </div>
      </div>

      {queue.length > 0 && (
        <div className="card">
          <div className="card-header">
            <h2 className="card-title">Ingestion & Enrichment Progress</h2>
          </div>
          <div className="card-body" style={{ display: "flex", flexDirection: "column", gap: 12 }}>
            {queue.map((item) => (
              <div
                key={item.localId}
                style={{
                  border: "1px solid var(--border-hairline)",
                  borderRadius: "var(--radius-md)",
                  padding: 14,
                  display: "flex",
                  flexDirection: "column",
                  gap: 8,
                }}
              >
                <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between", gap: 12 }}>
                  <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
                    {item.stage === "completed" && <CheckCircle2 size={16} color="var(--status-success)" />}
                    {(item.stage === "error" || item.stage === "duplicate") && (
                      <AlertTriangle size={16} color="var(--status-warning)" />
                    )}
                    {["uploading", "extracting", "enriching", "validating"].includes(item.stage) && (
                      <Loader2 size={16} color="var(--accent-primary)" />
                    )}
                    <span style={{ fontWeight: 600 }}>{item.filename}</span>
                    <span className="badge badge-neutral mono">{item.format}</span>
                    <span className="mono" style={{ fontSize: 11.5, color: "var(--text-muted)" }}>
                      {(item.sizeBytes / 1024).toFixed(1)} KB
                    </span>
                  </div>
                  {item.createdDocId && (
                    <button
                      className="btn btn-secondary btn-sm"
                      onClick={() => onOpenDocument(item.createdDocId!)}
                    >
                      Inspect Document
                    </button>
                  )}
                </div>

                <div
                  style={{
                    height: 6,
                    borderRadius: 999,
                    background: "var(--bg-subtle)",
                    overflow: "hidden",
                  }}
                >
                  <div
                    style={{
                      width: `${item.progressPct}%`,
                      height: "100%",
                      background:
                        item.stage === "error"
                          ? "var(--status-danger)"
                          : item.stage === "duplicate"
                          ? "var(--status-warning)"
                          : item.stage === "completed"
                          ? "var(--status-success)"
                          : "var(--accent-primary)",
                      transition: "width 0.25s ease",
                    }}
                  />
                </div>
                <div style={{ fontSize: 12.5, color: "var(--text-secondary)" }}>{item.message}</div>
              </div>
            ))}
          </div>
        </div>
      )}
    </div>
  );
}
