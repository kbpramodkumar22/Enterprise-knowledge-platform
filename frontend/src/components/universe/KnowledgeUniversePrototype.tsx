import { lazy, Suspense, useCallback, useState } from "react";
import {
  AlertTriangle,
  ArrowRight,
  CheckCircle2,
  FileText,
  Lock,
  Search,
  ShieldCheck,
  Sparkles,
  Upload,
} from "lucide-react";
import type {
  AuditLogEntry,
  EnterpriseDocument,
  NavTab,
  UserPersona,
} from "../../types/platform";
import type { SpatialNodeSelection } from "./UniverseCanvas";
import { ReviewStatusBadge } from "../ui/StatusBadge";
import { filterDocumentsForRole, getWorkspaceLabel } from "../../lib/roleVisibility";

const UniverseCanvas = lazy(() => import("./UniverseCanvas"));

interface KnowledgeUniversePrototypeProps {
  documents: EnterpriseDocument[];
  auditLogs: AuditLogEntry[];
  activeUser: UserPersona;
  onSelectDocument: (docId: string) => void;
  onNavigateModule: (tab: NavTab) => void;
  resetSignal: number;
}

export function KnowledgeUniversePrototype({
  documents,
  auditLogs,
  activeUser,
  onSelectDocument,
  onNavigateModule,
  resetSignal,
}: KnowledgeUniversePrototypeProps) {
  const [hoveredNode, setHoveredNode] = useState<SpatialNodeSelection | null>(null);

  const handleHover = useCallback((node: SpatialNodeSelection | null) => {
    setHoveredNode(node);
  }, []);

  // Role-filtered view matching backend RBAC visibility rules
  const visibleDocuments = filterDocumentsForRole(documents, activeUser);
  const workspaceLabel = getWorkspaceLabel(activeUser.role);

  const approvedCount = documents.filter((d) => d.reviewStatus === "approved").length;
  const inReviewCount = documents.filter(
    (d) => d.reviewStatus === "in_review" || d.reviewStatus === "pending_review"
  ).length;
  const rejectedByMe = documents.filter(
    (d) => d.reviewStatus === "rejected" && d.uploaderId === activeUser.id
  );
  const enrichedCount = visibleDocuments.filter((d) => d.enrichmentStatus === "completed").length;
  const enrichedPct =
    visibleDocuments.length > 0
      ? Math.round((enrichedCount / visibleDocuments.length) * 100)
      : 0;

  const railStyle: React.CSSProperties = {
    background: "linear-gradient(160deg, rgba(10, 20, 46, 0.82), rgba(5, 11, 28, 0.9))",
    backdropFilter: "blur(18px)",
    border: "1px solid rgba(56, 189, 248, 0.24)",
    boxShadow: "0 12px 36px rgba(2, 6, 23, 0.65), inset 0 1px 0 rgba(255, 255, 255, 0.08)",
    borderRadius: 16,
    padding: 16,
    display: "flex",
    flexDirection: "column",
    gap: 14,
    maxHeight: "calc(100vh - 170px)",
    overflowY: "auto",
  };

  return (
    <div
      data-testid="knowledge-universe-prototype"
      style={{
        position: "relative",
        width: "100%",
        height: "calc(100vh - 62px)",
        overflow: "hidden",
        background:
          "radial-gradient(circle at 50% 42%, rgba(37, 99, 235, 0.22) 0%, #050b1d 58%, #02050d 100%)",
      }}
    >
      {/* Full-Viewport 3D Spatial Canvas */}
      <div style={{ position: "absolute", inset: 0 }}>
        <Suspense
          fallback={
            <div
              style={{
                height: "100%",
                display: "flex",
                alignItems: "center",
                justifyContent: "center",
                color: "var(--accent-cyan)",
              }}
            >
              Initializing 3D AI Knowledge Core…
            </div>
          }
        >
          <UniverseCanvas
            documents={visibleDocuments}
            onSelectDocument={onSelectDocument}
            onHoverNode={handleHover}
            resetSignal={resetSignal}
          />
        </Suspense>
      </div>

      {/* Integrated 3-Zone Spatial HUD (Left Operational Rail | Center Core | Right Governance Rail) */}
      <div
        className="universe-hud-grid"
        style={{
          position: "relative",
          zIndex: 10,
          height: "100%",
          padding: "16px 22px 90px",
          display: "grid",
          gridTemplateColumns: "310px minmax(360px, 1fr) 310px",
          gap: 18,
          alignItems: "stretch",
          pointerEvents: "none",
        }}
      >
        {/* Left Rail: Role & Ingestion Command */}
        <aside style={{ ...railStyle, pointerEvents: "auto" }}>
          <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
            <span className="mono" style={{ fontSize: 11, color: "var(--accent-cyan)", textTransform: "uppercase" }}>
              Active Role · {activeUser.role}
            </span>
            <span className="badge badge-info mono">{activeUser.department.split(" ")[0]}</span>
          </div>

          {activeUser.role === "contributor" && (
            <>
              <div style={{ fontSize: 13.5, fontWeight: 600, color: "#ffffff" }}>
                Contributor Workspace
              </div>
              <div style={{ fontSize: 12, color: "var(--text-secondary)", lineHeight: 1.5 }}>
                Upload PDF/DOCX/XLSX/PPTX, track AI enrichment, submit for review, and address rejection feedback.
              </div>
              <button className="btn btn-primary btn-sm" onClick={() => onNavigateModule("upload")}>
                <Upload size={14} /> Upload New Document
              </button>
              {rejectedByMe.length > 0 && (
                <div
                  className="banner banner-danger"
                  style={{ padding: "9px 11px", flexDirection: "column", gap: 6 }}
                >
                  <div style={{ display: "flex", alignItems: "center", gap: 6, fontWeight: 600, fontSize: 12 }}>
                    <AlertTriangle size={14} /> {rejectedByMe.length} Rejected Submission
                  </div>
                  <div style={{ fontSize: 11.5 }}>{rejectedByMe[0].reviewNotes}</div>
                  <button
                    className="btn btn-secondary btn-sm"
                    onClick={() => onSelectDocument(rejectedByMe[0].id)}
                  >
                    Inspect &amp; Resubmit <ArrowRight size={12} />
                  </button>
                </div>
              )}
            </>
          )}

          {activeUser.role === "approver" && (
            <>
              <div style={{ fontSize: 13.5, fontWeight: 600, color: "#ffffff" }}>
                Approver Command
              </div>
              <div style={{ fontSize: 12, color: "var(--text-secondary)", lineHeight: 1.5 }}>
                Inspect AI metadata, verify evidence excerpts, and approve/reject submissions (self-approval blocked).
              </div>
              <button className="btn btn-primary btn-sm" onClick={() => onNavigateModule("approvals")}>
                <ShieldCheck size={14} /> Open Review Queue ({inReviewCount})
              </button>
            </>
          )}

          {activeUser.role === "viewer" && (
            <>
              <div style={{ fontSize: 13.5, fontWeight: 600, color: "#ffffff" }}>
                Viewer Knowledge Scope
              </div>
              <div className="banner banner-success" style={{ padding: "8px 10px", fontSize: 12 }}>
                <Lock size={14} style={{ flexShrink: 0 }} />
                <span>
                  Approved Knowledge Only ({approvedCount} docs). Rejected &amp; unapproved files are hidden.
                </span>
              </div>
              <button className="btn btn-primary btn-sm" onClick={() => onNavigateModule("assistant")}>
                <Search size={14} /> Explore Knowledge Workspace
              </button>
            </>
          )}

          <div style={{ borderTop: "1px solid var(--border-hairline)", paddingTop: 12 }}>
            <div style={{ fontSize: 11.5, fontWeight: 600, color: "var(--text-muted)", marginBottom: 8 }}>
              Visible Documents ({visibleDocuments.length})
            </div>
            <div style={{ display: "flex", flexDirection: "column", gap: 7 }}>
              {visibleDocuments.slice(0, 4).map((doc) => (
                <button
                  key={doc.id}
                  type="button"
                  onClick={() => onSelectDocument(doc.id)}
                  style={{
                    display: "flex",
                    alignItems: "center",
                    justifyContent: "space-between",
                    gap: 8,
                    padding: "8px 10px",
                    borderRadius: 10,
                    background: "rgba(6, 13, 31, 0.72)",
                    border: "1px solid rgba(56, 189, 248, 0.16)",
                    color: "#f8fafc",
                    cursor: "pointer",
                    textAlign: "left",
                  }}
                >
                  <span style={{ display: "flex", alignItems: "center", gap: 7, minWidth: 0 }}>
                    <FileText size={13} color="var(--accent-cyan)" style={{ flexShrink: 0 }} />
                    <span style={{ fontSize: 12, fontWeight: 500, overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}>
                      {doc.title}
                    </span>
                  </span>
                  <ReviewStatusBadge status={doc.reviewStatus} />
                </button>
              ))}
            </div>
          </div>
        </aside>

        {/* Center Spatial Stage: Unobstructed 3D AI Core + Bottom Telemetry */}
        <div
          style={{
            display: "flex",
            flexDirection: "column",
            justifyContent: "space-between",
            alignItems: "center",
            height: "100%",
          }}
        >
          <div style={{ marginTop: 4 }}>
            {hoveredNode ? (
              <div
                style={{
                  padding: "7px 16px",
                  borderRadius: 999,
                  background: "rgba(6, 13, 31, 0.88)",
                  border: "1px solid rgba(34, 211, 238, 0.45)",
                  color: "#ffffff",
                  fontSize: 12.5,
                  pointerEvents: "auto",
                }}
              >
                <strong style={{ color: "var(--accent-cyan)" }}>{hoveredNode.label}</strong> —{" "}
                {hoveredNode.subtitle} (Click to open)
              </div>
            ) : (
              <div
                className="mono"
                style={{
                  padding: "5px 14px",
                  borderRadius: 999,
                  background: "rgba(6, 13, 31, 0.68)",
                  border: "1px solid rgba(56, 189, 248, 0.2)",
                  fontSize: 11,
                  color: "var(--text-muted)",
                }}
              >
                Drag to Orbit · Scroll to Zoom · Click Floating 3D Documents
              </div>
            )}
          </div>

          {/* Grounded Pedestal Metrics */}
          <div
            className="kpi-grid"
            style={{
              width: "100%",
              maxWidth: 560,
              display: "grid",
              gridTemplateColumns: "repeat(4, minmax(0, 1fr))",
              gap: 10,
              padding: "12px 18px",
              borderRadius: 16,
              background: "linear-gradient(180deg, rgba(11, 24, 54, 0.82), rgba(5, 11, 28, 0.94))",
              backdropFilter: "blur(16px)",
              border: "1px solid rgba(56, 189, 248, 0.34)",
              boxShadow: "0 0 28px rgba(34, 211, 238, 0.16)",
              textAlign: "center",
              pointerEvents: "auto",
            }}
          >
            <div className="card" style={{ background: "transparent", border: "none", boxShadow: "none" }}>
              <div style={{ fontSize: 11, color: "var(--text-muted)" }}>
                {activeUser.role === "viewer" ? "Approved Docs" : "Total Docs"}
              </div>
              <div style={{ fontSize: 20, fontWeight: 700, color: "#ffffff" }}>
                {visibleDocuments.length}
              </div>
            </div>
            <div className="card" style={{ background: "transparent", border: "none", boxShadow: "none" }}>
              <div style={{ fontSize: 11, color: "var(--text-muted)" }}>In Review</div>
              <div style={{ fontSize: 20, fontWeight: 700, color: "var(--status-warning)" }}>
                {activeUser.role === "viewer" ? 0 : inReviewCount}
              </div>
            </div>
            <div className="card" style={{ background: "transparent", border: "none", boxShadow: "none" }}>
              <div style={{ fontSize: 11, color: "var(--text-muted)" }}>Approved</div>
              <div style={{ fontSize: 20, fontWeight: 700, color: "var(--status-success)" }}>
                {approvedCount}
              </div>
            </div>
            <div className="card" style={{ background: "transparent", border: "none", boxShadow: "none" }}>
              <div style={{ fontSize: 11, color: "var(--text-muted)" }}>AI Enriched</div>
              <div style={{ fontSize: 20, fontWeight: 700, color: "var(--accent-cyan)" }}>
                {enrichedPct}%
              </div>
            </div>
          </div>
        </div>

        {/* Right Rail: AI Pipeline & Governance Pulse */}
        <aside style={{ ...railStyle, pointerEvents: "auto" }}>
          <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
            <span style={{ fontSize: 13.5, fontWeight: 600, color: "#ffffff" }}>
              AI &amp; Governance Pulse
            </span>
            <Sparkles size={15} color="var(--accent-cyan)" />
          </div>

          <div
            style={{
              padding: 10,
              borderRadius: 10,
              background: "rgba(6, 13, 31, 0.72)",
              border: "1px solid rgba(56, 189, 248, 0.16)",
              display: "flex",
              flexDirection: "column",
              gap: 6,
              fontSize: 12,
            }}
          >
            <div style={{ display: "flex", justifyContent: "space-between" }}>
              <span style={{ color: "var(--text-muted)" }}>Active LLM Providers</span>
              <span className="mono" style={{ color: "var(--accent-cyan)" }}>Gemini · Claude</span>
            </div>
            <div style={{ display: "flex", justifyContent: "space-between" }}>
              <span style={{ color: "var(--text-muted)" }}>Schema Validation</span>
              <span className="mono" style={{ color: "var(--status-success)" }}>Pydantic v2</span>
            </div>
            <div style={{ display: "flex", justifyContent: "space-between" }}>
              <span style={{ color: "var(--text-muted)" }}>Governance Guard</span>
              <span className="mono" style={{ color: "var(--status-success)" }}>RBAC + SoD</span>
            </div>
          </div>

          {activeUser.role !== "viewer" ? (
            <div>
              <div style={{ fontSize: 11.5, fontWeight: 600, color: "var(--text-muted)", marginBottom: 8 }}>
                Recent Audit Trail
              </div>
              <div style={{ display: "flex", flexDirection: "column", gap: 8 }}>
                {auditLogs.slice(0, 3).map((entry) => (
                  <div
                    key={entry.id}
                    style={{
                      padding: "8px 10px",
                      borderRadius: 10,
                      background: "rgba(6, 13, 31, 0.65)",
                      border: "1px solid rgba(56, 189, 248, 0.12)",
                      fontSize: 12,
                    }}
                  >
                    <div style={{ fontWeight: 500, color: "#ffffff" }}>{entry.documentTitle}</div>
                    <div className="mono" style={{ fontSize: 11, color: "var(--accent-cyan)", marginTop: 2 }}>
                      {entry.action} · {entry.actorName}
                    </div>
                  </div>
                ))}
              </div>
            </div>
          ) : (
            <div style={{ display: "flex", flexDirection: "column", gap: 8 }}>
              <div style={{ fontSize: 11.5, fontWeight: 600, color: "var(--text-muted)" }}>
                Approved Knowledge Highlights
              </div>
              {visibleDocuments.map((doc) => (
                <div
                  key={doc.id}
                  style={{
                    padding: "8px 10px",
                    borderRadius: 10,
                    background: "rgba(6, 13, 31, 0.65)",
                    border: "1px solid rgba(52, 211, 153, 0.2)",
                    fontSize: 12,
                    display: "flex",
                    alignItems: "center",
                    gap: 8,
                  }}
                >
                  <CheckCircle2 size={14} color="var(--status-success)" style={{ flexShrink: 0 }} />
                  <span>{doc.title}</span>
                </div>
              ))}
            </div>
          )}

          <div style={{ marginTop: "auto", display: "flex", gap: 8 }}>
            <button
              className="btn btn-secondary btn-sm"
              style={{ flex: 1 }}
              onClick={() => onNavigateModule("documents")}
            >
              Library
            </button>
            <button
              className="btn btn-primary btn-sm"
              style={{ flex: 1 }}
              onClick={() => onNavigateModule("assistant")}
            >
              Discover
            </button>
          </div>
        </aside>
      </div>
    </div>
  );
}
