import { useMemo, useState } from "react";
import { Lock, Network, Search, Sparkles, Upload } from "lucide-react";
import type {
  EnterpriseDocument,
  NavTab,
  ReviewStatus,
  SupportedFormat,
  UserPersona,
} from "../types/platform";
import {
  EnrichmentStatusBadge,
  ReviewStatusBadge,
  SensitivityBadge,
} from "../components/ui/StatusBadge";
import { ConfidenceMeter } from "../components/ui/ConfidenceMeter";
import { filterDocumentsForRole } from "../lib/roleVisibility";

interface DocumentsPageProps {
  documents: EnterpriseDocument[];
  activeUser: UserPersona;
  onOpenDocument: (docId: string) => void;
  onNavigate: (tab: NavTab) => void;
}

export function DocumentsPage({
  documents,
  activeUser,
  onOpenDocument,
  onNavigate,
}: DocumentsPageProps) {
  const [query, setQuery] = useState("");
  const [statusFilter, setStatusFilter] = useState<ReviewStatus | "all">("all");
  const [formatFilter, setFormatFilter] = useState<SupportedFormat | "all">("all");
  const [categoryFilter, setCategoryFilter] = useState<string>("all");

  // Role-scoped documents matching backend RBAC (Viewer sees approved only; Contributor sees own + approved; Approver sees governance + own)
  const roleScopedDocs = useMemo(
    () => filterDocumentsForRole(documents, activeUser),
    [documents, activeUser]
  );

  const categories = useMemo(
    () => Array.from(new Set(roleScopedDocs.map((d) => d.category))).sort(),
    [roleScopedDocs]
  );

  const filtered = useMemo(() => {
    const q = query.trim().toLowerCase();
    return roleScopedDocs.filter((doc) => {
      if (statusFilter !== "all" && doc.reviewStatus !== statusFilter) return false;
      if (formatFilter !== "all" && doc.fileFormat !== formatFilter) return false;
      if (categoryFilter !== "all" && doc.category !== categoryFilter) return false;
      if (!q) return true;
      return (
        doc.title.toLowerCase().includes(q) ||
        doc.originalFilename.toLowerCase().includes(q) ||
        doc.ownerName.toLowerCase().includes(q) ||
        doc.department.toLowerCase().includes(q) ||
        (doc.aiMetadata?.keywords.some((k) => k.toLowerCase().includes(q)) ?? false)
      );
    });
  }, [roleScopedDocs, query, statusFilter, formatFilter, categoryFilter]);

  const spotlightDoc = filtered[0] ?? roleScopedDocs[0] ?? null;
  const totalKeywords = useMemo(
    () => new Set(roleScopedDocs.flatMap((d) => d.aiMetadata?.keywords ?? [])).size,
    [roleScopedDocs]
  );

  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 18 }}>
      {activeUser.role === "viewer" && (
        <div className="banner banner-success">
          <Lock size={17} style={{ flexShrink: 0, marginTop: 1 }} />
          <div>
            <strong>Viewer Access Scope:</strong> Displaying{" "}
            <strong>approved enterprise knowledge only</strong> ({roleScopedDocs.length} document(s)).
            Rejected, pending, and in-review documents are excluded by governance policy.
          </div>
        </div>
      )}

      {/* AI Knowledge Workspace Strip */}
      <div className="two-col-grid">
        <div className="card card-3d">
          <div className="card-header">
            <div>
              <h2 className="card-title">AI Knowledge Workspace · Domain Pillars</h2>
              <p className="card-subtitle">
                Filter enterprise knowledge by domain or inspect extracted concepts
              </p>
            </div>
            <span className="badge badge-info mono">
              <Network size={12} /> {totalKeywords} Concepts
            </span>
          </div>
          <div className="card-body" style={{ display: "flex", flexWrap: "wrap", gap: 8 }}>
            <button
              className={`btn btn-sm ${categoryFilter === "all" ? "btn-primary" : "btn-secondary"}`}
              onClick={() => setCategoryFilter("all")}
            >
              All Domains ({roleScopedDocs.length})
            </button>
            {categories.map((cat) => {
              const count = roleScopedDocs.filter((d) => d.category === cat).length;
              return (
                <button
                  key={cat}
                  className={`btn btn-sm ${categoryFilter === cat ? "btn-primary" : "btn-secondary"}`}
                  onClick={() => setCategoryFilter(cat)}
                >
                  {cat} ({count})
                </button>
              );
            })}
          </div>
        </div>

        {spotlightDoc && (
          <div className="card card-3d">
            <div className="card-header">
              <div>
                <h2 className="card-title" style={{ display: "flex", alignItems: "center", gap: 6 }}>
                  <Sparkles size={14} color="var(--accent-cyan)" /> AI Metadata Spotlight
                </h2>
                <p className="card-subtitle">{spotlightDoc.originalFilename}</p>
              </div>
              {spotlightDoc.aiMetadata && (
                <SensitivityBadge level={spotlightDoc.aiMetadata.sensitivitySuggestion} />
              )}
            </div>
            <div className="card-body" style={{ display: "flex", flexDirection: "column", gap: 10 }}>
              {spotlightDoc.aiMetadata ? (
                <>
                  <ConfidenceMeter
                    score={spotlightDoc.aiMetadata.confidenceScores.overall}
                    label="Extraction & AI Confidence"
                  />
                  <div style={{ display: "flex", flexWrap: "wrap", gap: 6 }}>
                    {spotlightDoc.aiMetadata.keywords.slice(0, 6).map((kw) => (
                      <span key={kw} className="badge badge-neutral">
                        {kw}
                      </span>
                    ))}
                  </div>
                </>
              ) : (
                <div style={{ fontSize: 12.5, color: "var(--text-muted)" }}>
                  Metadata enrichment skipped or pending.
                </div>
              )}
            </div>
          </div>
        )}
      </div>

      {/* Searchable & Filterable Document Library Table */}
      <div className="card card-3d">
        <div className="card-header" style={{ flexWrap: "wrap" }}>
          <div>
            <h2 className="card-title">Document Library</h2>
            <p className="card-subtitle">
              {filtered.length} of {roleScopedDocs.length} accessible documents
            </p>
          </div>
          {activeUser.role !== "viewer" && (
            <button className="btn btn-primary btn-sm" onClick={() => onNavigate("upload")}>
              <Upload size={14} /> Upload Documents
            </button>
          )}
        </div>

        <div
          className="card-body"
          style={{
            display: "flex",
            flexWrap: "wrap",
            gap: 10,
            borderBottom: "1px solid var(--border-hairline)",
            background: "rgba(6, 13, 31, 0.55)",
          }}
        >
          <div style={{ position: "relative", flex: "1 1 260px" }}>
            <Search
              size={15}
              style={{
                position: "absolute",
                left: 10,
                top: "50%",
                transform: "translateY(-50%)",
                color: "var(--text-muted)",
              }}
            />
            <input
              className="input"
              style={{ paddingLeft: 32 }}
              placeholder="Search by title, filename, owner, department, or keyword..."
              value={query}
              onChange={(e) => setQuery(e.target.value)}
            />
          </div>

          {activeUser.role !== "viewer" && (
            <select
              className="select"
              style={{ width: 170 }}
              value={statusFilter}
              onChange={(e) => setStatusFilter(e.target.value as ReviewStatus | "all")}
            >
              <option value="all">All Statuses</option>
              <option value="approved">Approved</option>
              <option value="in_review">In Review</option>
              <option value="pending_review">Pending Review</option>
              <option value="rejected">Rejected</option>
              <option value="archived">Archived</option>
            </select>
          )}

          <select
            className="select"
            style={{ width: 185 }}
            value={categoryFilter}
            onChange={(e) => setCategoryFilter(e.target.value)}
          >
            <option value="all">All Categories</option>
            {categories.map((cat) => (
              <option key={cat} value={cat}>
                {cat}
              </option>
            ))}
          </select>

          <select
            className="select"
            style={{ width: 130 }}
            value={formatFilter}
            onChange={(e) => setFormatFilter(e.target.value as SupportedFormat | "all")}
          >
            <option value="all">All Formats</option>
            <option value="PDF">PDF</option>
            <option value="DOCX">DOCX</option>
            <option value="XLSX">XLSX</option>
            <option value="PPTX">PPTX</option>
          </select>
        </div>

        <div className="table-wrap">
          <table className="data-table">
            <thead>
              <tr>
                <th>Document</th>
                <th>Category</th>
                <th>Status</th>
                <th>AI Enrichment</th>
                <th>Confidence</th>
                <th>Owner</th>
                <th>Version</th>
                <th>Updated</th>
              </tr>
            </thead>
            <tbody>
              {filtered.map((doc) => (
                <tr key={doc.id} className="clickable" onClick={() => onOpenDocument(doc.id)}>
                  <td>
                    <div style={{ fontWeight: 500 }}>{doc.title}</div>
                    <div className="mono" style={{ fontSize: 11.5, color: "var(--text-muted)" }}>
                      {doc.originalFilename}
                    </div>
                  </td>
                  <td style={{ color: "var(--text-secondary)" }}>{doc.category}</td>
                  <td>
                    <ReviewStatusBadge status={doc.reviewStatus} />
                  </td>
                  <td>
                    <EnrichmentStatusBadge status={doc.enrichmentStatus} />
                  </td>
                  <td>
                    {doc.aiMetadata ? (
                      <ConfidenceMeter score={doc.aiMetadata.confidenceScores.overall} />
                    ) : (
                      <span style={{ color: "var(--text-faint)", fontSize: 12 }}>—</span>
                    )}
                  </td>
                  <td style={{ color: "var(--text-secondary)" }}>{doc.ownerName}</td>
                  <td>
                    <span className="badge badge-neutral mono">v{doc.currentVersion}</span>
                  </td>
                  <td className="mono" style={{ fontSize: 12, color: "var(--text-muted)" }}>
                    {new Date(doc.updatedAt).toLocaleDateString()}
                  </td>
                </tr>
              ))}
              {filtered.length === 0 && (
                <tr>
                  <td colSpan={8} style={{ textAlign: "center", padding: 32, color: "var(--text-muted)" }}>
                    No documents match the current filters.
                  </td>
                </tr>
              )}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  );
}
