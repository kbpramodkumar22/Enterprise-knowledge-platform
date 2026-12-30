import {
  ArrowRight,
  CheckCircle2,
  Clock,
  FileText,
  Sparkles,
  Upload,
} from "lucide-react";
import type { AuditLogEntry, EnterpriseDocument, NavTab } from "../types/platform";
import { StatCard } from "../components/ui/StatCard";
import { EnrichmentStatusBadge, ReviewStatusBadge } from "../components/ui/StatusBadge";
import { ConfidenceMeter } from "../components/ui/ConfidenceMeter";
import { KnowledgeCoreStage } from "../components/3d/KnowledgeCoreStage";

interface DashboardPageProps {
  documents: EnterpriseDocument[];
  auditLogs: AuditLogEntry[];
  onOpenDocument: (docId: string) => void;
  onNavigate: (tab: NavTab) => void;
}

const INGESTION_BARS = [
  { day: "Dec 25", ingested: 22, enriched: 14, approved: 10 },
  { day: "Dec 26", ingested: 26, enriched: 18, approved: 14 },
  { day: "Dec 27", ingested: 30, enriched: 22, approved: 18 },
  { day: "Dec 28", ingested: 32, enriched: 26, approved: 24 },
  { day: "Dec 29", ingested: 34, enriched: 28, approved: 28 },
  { day: "Dec 30", ingested: 36, enriched: 32, approved: 32 },
];

export function DashboardPage({
  documents,
  auditLogs,
  onOpenDocument,
  onNavigate,
}: DashboardPageProps) {
  const approvedCount = documents.filter((d) => d.reviewStatus === "approved").length;
  const pendingCount = documents.filter(
    (d) => d.reviewStatus === "in_review" || d.reviewStatus === "pending_review"
  ).length;
  const rejectedCount = documents.filter((d) => d.reviewStatus === "rejected").length;
  const enrichedCount = documents.filter((d) => d.enrichmentStatus === "completed").length;

  const total = Math.max(documents.length, 1);
  const approvedPct = Math.round((approvedCount / total) * 100);
  const pendingPct = Math.round((pendingCount / total) * 100);
  const rejectedPct = Math.max(0, 100 - approvedPct - pendingPct);

  return (
    <>
      <div className="kpi-grid">
        <StatCard
          label="Total Documents"
          value={documents.length}
          hint="Multi-format ingestion active"
          icon={<FileText size={16} color="var(--accent-cyan)" />}
        />
        <StatCard
          label="Approved Knowledge"
          value={approvedCount}
          hint="Verified for Knowledge Assistant"
          icon={<CheckCircle2 size={16} color="var(--status-success)" />}
        />
        <StatCard
          label="Pending Approvals"
          value={pendingCount}
          hint="Separation-of-duties guarded"
          icon={<Clock size={16} color="var(--status-warning)" />}
        />
        <StatCard
          label="AI Enriched"
          value={enrichedCount}
          hint="Pydantic-validated metadata"
          icon={<Sparkles size={16} color="var(--accent-indigo)" />}
        />
      </div>

      {/* 3D Command Centre Row */}
      <div className="three-col-grid">
        {/* Left: 3D Knowledge Ingestion Activity */}
        <div className="card card-3d">
          <div className="card-header">
            <div>
              <h2 className="card-title">Knowledge Ingestion Activity</h2>
              <p className="card-subtitle">Ingested · Enriched (AI) · Approved</p>
            </div>
          </div>
          <div
            className="card-body"
            style={{
              display: "flex",
              flexDirection: "column",
              justifyContent: "space-between",
              height: 258,
            }}
          >
            <div style={{ display: "flex", gap: 14, fontSize: 11.5, color: "var(--text-secondary)" }}>
              <span style={{ display: "flex", alignItems: "center", gap: 5 }}>
                <span style={{ width: 8, height: 8, borderRadius: "50%", background: "#3b82f6" }} /> Ingested
              </span>
              <span style={{ display: "flex", alignItems: "center", gap: 5 }}>
                <span style={{ width: 8, height: 8, borderRadius: "50%", background: "#8b5cf6" }} /> Enriched (AI)
              </span>
              <span style={{ display: "flex", alignItems: "center", gap: 5 }}>
                <span style={{ width: 8, height: 8, borderRadius: "50%", background: "#22d3ee" }} /> Approved
              </span>
            </div>
            <div
              style={{
                display: "flex",
                alignItems: "flex-end",
                justifyContent: "space-between",
                gap: 10,
                height: 195,
              }}
            >
              {INGESTION_BARS.map((bar) => (
                <div
                  key={bar.day}
                  style={{
                    flex: 1,
                    display: "flex",
                    flexDirection: "column",
                    alignItems: "center",
                    gap: 8,
                    height: "100%",
                    justifyContent: "flex-end",
                  }}
                >
                  <div
                    style={{
                      width: "100%",
                      maxWidth: 28,
                      height: `${bar.ingested + bar.enriched + bar.approved}%`,
                      display: "flex",
                      flexDirection: "column",
                      borderRadius: "6px 6px 3px 3px",
                      overflow: "hidden",
                      boxShadow: "0 0 18px rgba(34, 211, 238, 0.25)",
                    }}
                  >
                    <div style={{ flex: bar.approved, background: "#22d3ee" }} />
                    <div style={{ flex: bar.enriched, background: "#8b5cf6" }} />
                    <div style={{ flex: bar.ingested, background: "#2563eb" }} />
                  </div>
                  <span className="mono" style={{ fontSize: 10.5, color: "var(--text-muted)" }}>
                    {bar.day}
                  </span>
                </div>
              ))}
            </div>
          </div>
        </div>

        {/* Center: 3D Holographic AI Knowledge Core */}
        <KnowledgeCoreStage
          documents={documents}
          onFilterFormat={() => onNavigate("documents")}
        />

        {/* Right: Approval & Review Trend Donut */}
        <div className="card card-3d">
          <div className="card-header">
            <div>
              <h2 className="card-title">Approval &amp; Review Trend</h2>
              <p className="card-subtitle">Governance distribution</p>
            </div>
            <button className="btn btn-secondary btn-sm" onClick={() => onNavigate("approvals")}>
              Inbox <ArrowRight size={13} />
            </button>
          </div>
          <div
            className="card-body"
            style={{
              display: "flex",
              flexDirection: "column",
              alignItems: "center",
              justifyContent: "center",
              gap: 16,
            }}
          >
            <div style={{ position: "relative", width: 146, height: 146 }}>
              <svg width="146" height="146" viewBox="0 0 146 146">
                <circle
                  cx="73"
                  cy="73"
                  r="54"
                  fill="none"
                  stroke="rgba(148,163,184,0.14)"
                  strokeWidth="15"
                />
                <circle
                  cx="73"
                  cy="73"
                  r="54"
                  fill="none"
                  stroke="#22d3ee"
                  strokeWidth="15"
                  strokeDasharray={`${(approvedPct / 100) * 339.3} 339.3`}
                  transform="rotate(-90 73 73)"
                />
                <circle
                  cx="73"
                  cy="73"
                  r="54"
                  fill="none"
                  stroke="#3b82f6"
                  strokeWidth="15"
                  strokeDasharray={`${(pendingPct / 100) * 339.3} 339.3`}
                  strokeDashoffset={-((approvedPct / 100) * 339.3)}
                  transform="rotate(-90 73 73)"
                />
              </svg>
              <div
                style={{
                  position: "absolute",
                  inset: 0,
                  display: "flex",
                  flexDirection: "column",
                  alignItems: "center",
                  justifyContent: "center",
                }}
              >
                <span style={{ fontSize: 24, fontWeight: 700, color: "#ffffff" }}>
                  {pendingCount}
                </span>
                <span style={{ fontSize: 11, color: "var(--text-muted)" }}>Pending</span>
              </div>
            </div>

            <div style={{ width: "100%", display: "flex", flexDirection: "column", gap: 6, fontSize: 12.5 }}>
              <div style={{ display: "flex", justifyContent: "space-between" }}>
                <span style={{ color: "#22d3ee" }}>● Approved</span>
                <span className="mono">{approvedPct}%</span>
              </div>
              <div style={{ display: "flex", justifyContent: "space-between" }}>
                <span style={{ color: "#3b82f6" }}>● In / Pending Review</span>
                <span className="mono">{pendingPct}%</span>
              </div>
              <div style={{ display: "flex", justifyContent: "space-between" }}>
                <span style={{ color: "#8b5cf6" }}>● Rejected</span>
                <span className="mono">{rejectedPct}%</span>
              </div>
            </div>
          </div>
        </div>
      </div>

      {/* Bottom Row: Recent Documents & Recent Activity */}
      <div className="two-col-grid">
        <div className="card card-3d">
          <div className="card-header">
            <div>
              <h2 className="card-title">Recent Documents</h2>
              <p className="card-subtitle">Click any row for immersive document intelligence</p>
            </div>
            <div style={{ display: "flex", gap: 8 }}>
              <button className="btn btn-secondary btn-sm" onClick={() => onNavigate("documents")}>
                Library
              </button>
              <button className="btn btn-primary btn-sm" onClick={() => onNavigate("upload")}>
                <Upload size={13} /> Upload
              </button>
            </div>
          </div>
          <div className="table-wrap">
            <table className="data-table">
              <thead>
                <tr>
                  <th>Document Title</th>
                  <th>Format</th>
                  <th>AI Enrichment</th>
                  <th>Confidence</th>
                  <th>Review Status</th>
                </tr>
              </thead>
              <tbody>
                {documents.slice(0, 5).map((doc) => (
                  <tr key={doc.id} className="clickable" onClick={() => onOpenDocument(doc.id)}>
                    <td>
                      <div style={{ fontWeight: 500 }}>{doc.title}</div>
                      <div style={{ fontSize: 11.5, color: "var(--text-muted)" }}>
                        {doc.department} · v{doc.currentVersion}
                      </div>
                    </td>
                    <td>
                      <span className="badge badge-neutral mono">{doc.fileFormat}</span>
                    </td>
                    <td>
                      <EnrichmentStatusBadge status={doc.enrichmentStatus} />
                    </td>
                    <td>
                      {doc.aiMetadata ? (
                        <ConfidenceMeter score={doc.aiMetadata.confidenceScores.overall} />
                      ) : (
                        <span style={{ color: "var(--text-faint)" }}>—</span>
                      )}
                    </td>
                    <td>
                      <ReviewStatusBadge status={doc.reviewStatus} />
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>

        <div className="card card-3d">
          <div className="card-header">
            <div>
              <h2 className="card-title">Recent Activity</h2>
              <p className="card-subtitle">Immutable governance &amp; AI timeline</p>
            </div>
            <button className="btn btn-secondary btn-sm" onClick={() => onNavigate("audit")}>
              View All <ArrowRight size={13} />
            </button>
          </div>
          <div className="card-body" style={{ display: "flex", flexDirection: "column", gap: 13 }}>
            {auditLogs.slice(0, 5).map((entry) => (
              <div
                key={entry.id}
                style={{
                  display: "flex",
                  justifyContent: "space-between",
                  gap: 12,
                  paddingBottom: 11,
                  borderBottom: "1px solid rgba(56, 189, 248, 0.1)",
                }}
              >
                <div>
                  <div style={{ fontSize: 13, fontWeight: 500, color: "#ffffff" }}>
                    {entry.documentTitle}
                  </div>
                  <div style={{ fontSize: 12, color: "var(--text-muted)", marginTop: 2 }}>
                    <span className="mono" style={{ color: "var(--accent-cyan)" }}>
                      {entry.action}
                    </span>{" "}
                    · {entry.actorName}
                    {entry.newState ? ` → ${entry.newState}` : ""}
                  </div>
                </div>
                <span className="mono" style={{ fontSize: 11, color: "var(--text-faint)", whiteSpace: "nowrap" }}>
                  {new Date(entry.createdAt).toLocaleDateString()}
                </span>
              </div>
            ))}
          </div>
        </div>
      </div>
    </>
  );
}
