import { useState } from "react";
import { ArrowLeft, Lock, RefreshCw, Send, ShieldAlert, Sparkles } from "lucide-react";
import type { EnterpriseDocument, UserPersona } from "../types/platform";
import {
  EnrichmentStatusBadge,
  ReviewStatusBadge,
  SensitivityBadge,
} from "../components/ui/StatusBadge";
import { ConfidenceMeter } from "../components/ui/ConfidenceMeter";

interface DocumentDetailPageProps {
  document: EnterpriseDocument;
  activeUser: UserPersona;
  onBack: () => void;
  onSubmitForReview: (docId: string) => void;
  onTriggerEnrichment: (docId: string) => void;
}

export function DocumentDetailPage({
  document,
  activeUser,
  onBack,
  onSubmitForReview,
  onTriggerEnrichment,
}: DocumentDetailPageProps) {
  const [activeTab, setActiveTab] = useState<"metadata" | "extracted" | "versions">("metadata");
  const ai = document.aiMetadata;

  if (activeUser.role === "viewer" && document.reviewStatus !== "approved") {
    return (
      <div className="card">
        <div className="card-body" style={{ display: "flex", flexDirection: "column", gap: 14 }}>
          <div className="banner banner-danger">
            <Lock size={17} style={{ flexShrink: 0 }} />
            <span>
              <strong>Access Restricted:</strong> Viewers can only inspect approved enterprise knowledge.
            </span>
          </div>
          <div>
            <button className="btn btn-secondary btn-sm" onClick={onBack}>
              <ArrowLeft size={14} /> Back
            </button>
          </div>
        </div>
      </div>
    );
  }

  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 18 }}>
      <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between", flexWrap: "wrap", gap: 12 }}>
        <div style={{ display: "flex", alignItems: "center", gap: 12 }}>
          <button className="btn btn-secondary btn-sm" onClick={onBack}>
            <ArrowLeft size={14} /> Back
          </button>
          <div>
            <h2 style={{ margin: 0, fontSize: 18, fontWeight: 600 }}>{document.title}</h2>
            <div className="mono" style={{ fontSize: 12, color: "var(--text-muted)", marginTop: 2 }}>
              ID: {document.id} · {document.originalFilename} · v{document.currentVersion}
            </div>
          </div>
        </div>

        <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
          <ReviewStatusBadge status={document.reviewStatus} />
          <EnrichmentStatusBadge status={document.enrichmentStatus} />
          {activeUser.role !== "viewer" &&
            (document.reviewStatus === "pending_review" || document.reviewStatus === "rejected") && (
              <button
                className="btn btn-primary btn-sm"
                onClick={() => onSubmitForReview(document.id)}
              >
                <Send size={13} />{" "}
                {document.reviewStatus === "rejected"
                  ? "Resubmit Corrected Document"
                  : "Submit for Review"}
              </button>
            )}
          {activeUser.role !== "viewer" &&
            (document.enrichmentStatus === "pending" || document.enrichmentStatus === "failed") && (
              <button
                className="btn btn-secondary btn-sm"
                onClick={() => onTriggerEnrichment(document.id)}
              >
                <RefreshCw size={13} />{" "}
                {document.enrichmentStatus === "failed"
                  ? "Retry AI Enrichment"
                  : "Run AI Enrichment"}
              </button>
            )}
        </div>
      </div>

      {document.reviewStatus === "rejected" && (
        <div className="banner banner-danger">
          <ShieldAlert size={17} style={{ flexShrink: 0, marginTop: 1 }} />
          <div>
            <strong>Rejected by Reviewer ({document.reviewedByName || "Approver"}):</strong>{" "}
            {document.reviewNotes || "Please address reviewer feedback and resubmit."}
          </div>
        </div>
      )}

      {document.reviewStatus !== "approved" && (
        <div className="banner banner-warning">
          <ShieldAlert size={17} style={{ flexShrink: 0, marginTop: 1 }} />
          <div>
            <strong>Governance Gate:</strong> This document is currently{" "}
            <span className="mono">{document.reviewStatus}</span> and is{" "}
            <strong>excluded from the Knowledge Assistant</strong> until approved by an independent reviewer.
          </div>
        </div>
      )}

      <div style={{ display: "flex", gap: 6, borderBottom: "1px solid var(--border-hairline)", paddingBottom: 8 }}>
        {(
          [
            ["metadata", "AI Metadata & Confidence"],
            ["extracted", "Extracted Content"],
            ["versions", `Version History (${document.versions.length})`],
          ] as const
        ).map(([key, label]) => (
          <button
            key={key}
            className={`btn btn-sm ${activeTab === key ? "btn-primary" : "btn-secondary"}`}
            onClick={() => setActiveTab(key)}
          >
            {label}
          </button>
        ))}
      </div>

      {activeTab === "metadata" && (
        <div className="detail-grid">
          <div className="card">
            <div className="card-header">
              <div>
                <h3 className="card-title">AI-Generated Metadata Suggestions</h3>
                <p className="card-subtitle">
                  {ai ? `Provider: ${ai.provider} (${ai.model})` : "No AI metadata generated"}
                </p>
              </div>
              {ai && <SensitivityBadge level={ai.sensitivitySuggestion} />}
            </div>
            <div className="card-body" style={{ display: "flex", flexDirection: "column", gap: 14 }}>
              {ai ? (
                <>
                  <div>
                    <div style={{ fontSize: 11.5, fontWeight: 600, color: "var(--text-muted)", textTransform: "uppercase" }}>
                      Short Summary
                    </div>
                    <p style={{ margin: "4px 0 0" }}>{ai.shortSummary || "—"}</p>
                  </div>
                  <div>
                    <div style={{ fontSize: 11.5, fontWeight: 600, color: "var(--text-muted)", textTransform: "uppercase" }}>
                      Detailed Summary
                    </div>
                    <p style={{ margin: "4px 0 0", color: "var(--text-secondary)" }}>
                      {ai.detailedSummary || "—"}
                    </p>
                  </div>
                  <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: 12 }}>
                    <div>
                      <div style={{ fontSize: 11.5, color: "var(--text-muted)" }}>Document Type</div>
                      <div style={{ fontWeight: 500 }}>{ai.documentType || "—"}</div>
                    </div>
                    <div>
                      <div style={{ fontSize: 11.5, color: "var(--text-muted)" }}>Department Suggestion</div>
                      <div style={{ fontWeight: 500 }}>{ai.departmentSuggestion || "—"}</div>
                    </div>
                    <div>
                      <div style={{ fontSize: 11.5, color: "var(--text-muted)" }}>Primary Category</div>
                      <div style={{ fontWeight: 500 }}>{ai.primaryCategory || "—"}</div>
                    </div>
                    <div>
                      <div style={{ fontSize: 11.5, color: "var(--text-muted)" }}>Language</div>
                      <div className="mono" style={{ fontWeight: 500 }}>{ai.language || "—"}</div>
                    </div>
                  </div>
                  <div>
                    <div style={{ fontSize: 11.5, color: "var(--text-muted)", marginBottom: 6 }}>Keywords</div>
                    <div style={{ display: "flex", flexWrap: "wrap", gap: 6 }}>
                      {ai.keywords.map((kw) => (
                        <span key={kw} className="badge badge-neutral">
                          {kw}
                        </span>
                      ))}
                    </div>
                  </div>
                  {ai.evidence.length > 0 && (
                    <div>
                      <div style={{ fontSize: 11.5, color: "var(--text-muted)", marginBottom: 6 }}>
                        Supporting Evidence Excerpts
                      </div>
                      {ai.evidence.map((ev, idx) => (
                        <div
                          key={idx}
                          style={{
                            padding: "8px 10px",
                            background: "var(--bg-canvas)",
                            border: "1px solid var(--border-hairline)",
                            borderRadius: "var(--radius-sm)",
                            fontSize: 12.5,
                            marginBottom: 6,
                          }}
                        >
                          <span className="mono" style={{ fontWeight: 600 }}>{ev.field}</span>{" "}
                          {ev.location ? `(${ev.location})` : ""}: “{ev.excerpt}”
                        </div>
                      ))}
                    </div>
                  )}
                </>
              ) : (
                <div style={{ color: "var(--text-muted)", padding: "12px 0" }}>
                  <Sparkles size={16} style={{ verticalAlign: "middle", marginRight: 6 }} />
                  Enrichment was skipped or has not run yet (extraction quality: {document.extractionQualityPct ?? 0}%).
                </div>
              )}
            </div>
          </div>

          <div style={{ display: "flex", flexDirection: "column", gap: 18 }}>
            <div className="card">
              <div className="card-header">
                <h3 className="card-title">Confidence & Quality Indicators</h3>
              </div>
              <div className="card-body" style={{ display: "flex", flexDirection: "column", gap: 12 }}>
                <ConfidenceMeter
                  score={(document.extractionQualityPct ?? 0) / 100}
                  label="Text Extraction Quality"
                />
                {ai && (
                  <>
                    <ConfidenceMeter score={ai.confidenceScores.overall} label="Overall AI Confidence" />
                    {ai.confidenceScores.title !== undefined && (
                      <ConfidenceMeter score={ai.confidenceScores.title} label="Title Confidence" />
                    )}
                    {ai.confidenceScores.summary !== undefined && (
                      <ConfidenceMeter score={ai.confidenceScores.summary} label="Summary Confidence" />
                    )}
                    {ai.confidenceScores.classification !== undefined && (
                      <ConfidenceMeter
                        score={ai.confidenceScores.classification}
                        label="Classification Confidence"
                      />
                    )}
                  </>
                )}
              </div>
            </div>

            <div className="card">
              <div className="card-header">
                <h3 className="card-title">Ownership & Review Attribution</h3>
              </div>
              <div className="card-body" style={{ display: "flex", flexDirection: "column", gap: 10, fontSize: 13 }}>
                <div style={{ display: "flex", justifyContent: "space-between" }}>
                  <span style={{ color: "var(--text-muted)" }}>Uploader</span>
                  <span>{document.uploaderName}</span>
                </div>
                <div style={{ display: "flex", justifyContent: "space-between" }}>
                  <span style={{ color: "var(--text-muted)" }}>Document Owner</span>
                  <span>{document.ownerName}</span>
                </div>
                <div style={{ display: "flex", justifyContent: "space-between" }}>
                  <span style={{ color: "var(--text-muted)" }}>Reviewed By</span>
                  <span>{document.reviewedByName || "Not yet reviewed"}</span>
                </div>
                {document.reviewNotes && (
                  <div style={{ marginTop: 4, padding: 10, background: "var(--bg-canvas)", borderRadius: "var(--radius-sm)" }}>
                    <div style={{ fontSize: 11.5, color: "var(--text-muted)" }}>Reviewer Notes</div>
                    <div>{document.reviewNotes}</div>
                  </div>
                )}
              </div>
            </div>
          </div>
        </div>
      )}

      {activeTab === "extracted" && (
        <div className="card">
          <div className="card-header">
            <h3 className="card-title">Extracted Document Content</h3>
          </div>
          <div className="card-body" style={{ display: "flex", flexDirection: "column", gap: 14 }}>
            {document.extractedPreview.map((chunk, i) => (
              <div
                key={i}
                style={{
                  border: "1px solid var(--border-hairline)",
                  borderRadius: "var(--radius-md)",
                  padding: 14,
                  background: "var(--bg-canvas)",
                }}
              >
                <div className="mono" style={{ fontSize: 11.5, fontWeight: 600, color: "var(--accent-primary)", marginBottom: 6 }}>
                  {chunk.label}
                </div>
                <pre style={{ margin: 0, whiteSpace: "pre-wrap", fontFamily: "var(--font-sans)", fontSize: 13.5 }}>
                  {chunk.text}
                </pre>
              </div>
            ))}
          </div>
        </div>
      )}

      {activeTab === "versions" && (
        <div className="card">
          <div className="card-header">
            <h3 className="card-title">Immutable Version History</h3>
          </div>
          <div className="table-wrap">
            <table className="data-table">
              <thead>
                <tr>
                  <th>Version</th>
                  <th>Filename</th>
                  <th>SHA-256 Checksum</th>
                  <th>Size</th>
                  <th>Uploaded By</th>
                  <th>Date</th>
                </tr>
              </thead>
              <tbody>
                {document.versions.map((ver) => (
                  <tr key={ver.id}>
                    <td>
                      <span className={`badge ${ver.isCurrent ? "badge-success" : "badge-neutral"} mono`}>
                        v{ver.versionNumber} {ver.isCurrent ? "(current)" : ""}
                      </span>
                    </td>
                    <td>{ver.originalFilename}</td>
                    <td className="mono" style={{ fontSize: 11.5, color: "var(--text-secondary)" }}>
                      {ver.sha256Checksum.slice(0, 16)}…
                    </td>
                    <td className="mono" style={{ fontSize: 12 }}>
                      {(ver.sizeBytes / 1024).toFixed(1)} KB
                    </td>
                    <td>{ver.uploadedByName}</td>
                    <td className="mono" style={{ fontSize: 12, color: "var(--text-muted)" }}>
                      {new Date(ver.createdAt).toLocaleString()}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}
    </div>
  );
}
