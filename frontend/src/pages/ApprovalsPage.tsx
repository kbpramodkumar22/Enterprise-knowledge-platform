import { useState } from "react";
import { CheckCircle2, Lock, ShieldAlert, XCircle } from "lucide-react";
import type { EnterpriseDocument, UserPersona } from "../types/platform";
import { ReviewStatusBadge } from "../components/ui/StatusBadge";
import { ConfidenceMeter } from "../components/ui/ConfidenceMeter";
import { GovernanceShield3D } from "../components/3d/GovernanceShield3D";

interface ApprovalsPageProps {
  documents: EnterpriseDocument[];
  activeUser: UserPersona;
  onApprove: (docId: string, notes: string) => void;
  onReject: (docId: string, notes: string) => void;
  onOpenDocument: (docId: string) => void;
}

export function ApprovalsPage({
  documents,
  activeUser,
  onApprove,
  onReject,
  onOpenDocument,
}: ApprovalsPageProps) {
  const [notesByDoc, setNotesByDoc] = useState<Record<string, string>>({});
  const [errorByDoc, setErrorByDoc] = useState<Record<string, string>>({});

  const reviewQueue = documents.filter(
    (d) => d.reviewStatus === "in_review" || d.reviewStatus === "pending_review"
  );
  const hasReviewerRole = activeUser.role === "approver";

  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 18 }}>
      {!hasReviewerRole && (
        <div className="banner banner-warning">
          <Lock size={17} style={{ flexShrink: 0, marginTop: 1 }} />
          <div>
            <strong>Approver Role Required:</strong> Active persona{" "}
            <strong>{activeUser.name}</strong> has role{" "}
            <span className="mono">{activeUser.role}</span>. Approval and rejection require the{" "}
            <span className="mono">approver</span> role (backend RBAC HTTP 403). Switch persona to test approver actions.
          </div>
        </div>
      )}

      <div className="two-col-grid" style={{ alignItems: "start" }}>
        <div className="card card-3d">
          <div className="card-header">
            <div>
              <h2 className="card-title">Governance Centre · Reviewer Inbox</h2>
              <p className="card-subtitle">
                {reviewQueue.length} document(s) awaiting review · Separation of duties enforced
              </p>
            </div>
          </div>

          <div className="card-body" style={{ display: "flex", flexDirection: "column", gap: 16 }}>
            {reviewQueue.map((doc) => {
              const isSelfOwned =
                activeUser.id === doc.uploaderId || activeUser.id === doc.ownerId;
              const canDecide = hasReviewerRole && !isSelfOwned && doc.reviewStatus === "in_review";
              const notes = notesByDoc[doc.id] ?? "";

              return (
                <div
                  key={doc.id}
                  style={{
                    border: "1px solid var(--border-hairline)",
                    borderRadius: "var(--radius-md)",
                    background: "rgba(6, 13, 31, 0.72)",
                    padding: 16,
                    display: "flex",
                    flexDirection: "column",
                    gap: 12,
                  }}
                >
                  <div style={{ display: "flex", justifyContent: "space-between", alignItems: "flex-start", gap: 12, flexWrap: "wrap" }}>
                    <div>
                      <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
                        <button
                          onClick={() => onOpenDocument(doc.id)}
                          style={{
                            background: "none",
                            border: "none",
                            padding: 0,
                            fontSize: 15,
                            fontWeight: 600,
                            color: "var(--accent-cyan)",
                            cursor: "pointer",
                            textAlign: "left",
                          }}
                        >
                          {doc.title}
                        </button>
                        <ReviewStatusBadge status={doc.reviewStatus} />
                      </div>
                      <div style={{ fontSize: 12.5, color: "var(--text-secondary)", marginTop: 4 }}>
                        Uploader: <strong>{doc.uploaderName}</strong> · Owner:{" "}
                        <strong>{doc.ownerName}</strong> · {doc.department}
                      </div>
                    </div>
                    {doc.aiMetadata && (
                      <ConfidenceMeter score={doc.aiMetadata.confidenceScores.overall} />
                    )}
                  </div>

                  {doc.aiMetadata?.shortSummary && (
                    <div
                      style={{
                        fontSize: 13,
                        color: "var(--text-secondary)",
                        background: "rgba(15, 29, 58, 0.55)",
                        padding: 10,
                        borderRadius: "var(--radius-sm)",
                        border: "1px solid rgba(56, 189, 248, 0.1)",
                      }}
                    >
                      {doc.aiMetadata.shortSummary}
                    </div>
                  )}

                  {isSelfOwned && (
                    <div className="banner banner-danger" style={{ padding: "8px 12px" }}>
                      <ShieldAlert size={16} style={{ flexShrink: 0 }} />
                      <span>
                        <strong>Separation of Duties Blocked (HTTP 403):</strong> You are the uploader/owner of this document and cannot approve or reject it.
                      </span>
                    </div>
                  )}

                  {doc.reviewStatus === "pending_review" && (
                    <div style={{ fontSize: 12.5, color: "var(--text-muted)" }}>
                      This document is still <span className="mono">pending_review</span>. Open Document Details to submit it into <span className="mono">in_review</span> first.
                    </div>
                  )}

                  <div style={{ display: "flex", gap: 10, alignItems: "center", flexWrap: "wrap" }}>
                    <input
                      className="input"
                      style={{ flex: "1 1 240px" }}
                      placeholder="Reviewer comments (required for rejection)..."
                      value={notes}
                      onChange={(e) => {
                        setNotesByDoc((prev) => ({ ...prev, [doc.id]: e.target.value }));
                        setErrorByDoc((prev) => ({ ...prev, [doc.id]: "" }));
                      }}
                    />
                    <button
                      className="btn btn-success btn-sm"
                      disabled={!canDecide}
                      onClick={() => onApprove(doc.id, notes || "Approved after verification.")}
                    >
                      <CheckCircle2 size={14} /> Approve
                    </button>
                    <button
                      className="btn btn-danger btn-sm"
                      disabled={!canDecide}
                      onClick={() => {
                        if (!notes.trim()) {
                          setErrorByDoc((prev) => ({
                            ...prev,
                            [doc.id]: "Rejection requires non-empty review comments (HTTP 422).",
                          }));
                          return;
                        }
                        onReject(doc.id, notes.trim());
                      }}
                    >
                      <XCircle size={14} /> Reject
                    </button>
                  </div>

                  {errorByDoc[doc.id] && (
                    <div style={{ fontSize: 12, color: "var(--status-danger)" }}>
                      {errorByDoc[doc.id]}
                    </div>
                  )}
                </div>
              );
            })}

            {reviewQueue.length === 0 && (
              <div style={{ textAlign: "center", padding: 32, color: "var(--text-muted)" }}>
                No documents currently pending review.
              </div>
            )}
          </div>
        </div>

        <GovernanceShield3D />
      </div>
    </div>
  );
}
