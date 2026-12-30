import { useMemo, useState } from "react";
import type { AuditLogEntry } from "../types/platform";

interface AuditLogsPageProps {
  auditLogs: AuditLogEntry[];
  onOpenDocument: (docId: string) => void;
}

export function AuditLogsPage({ auditLogs, onOpenDocument }: AuditLogsPageProps) {
  const [actionFilter, setActionFilter] = useState<string>("all");

  const actions = useMemo(
    () => Array.from(new Set(auditLogs.map((l) => l.action))).sort(),
    [auditLogs]
  );

  const filtered = useMemo(
    () =>
      actionFilter === "all"
        ? auditLogs
        : auditLogs.filter((l) => l.action === actionFilter),
    [auditLogs, actionFilter]
  );

  return (
    <div className="card">
      <div className="card-header">
        <div>
          <h2 className="card-title">Immutable Governance & Audit History</h2>
          <p className="card-subtitle">
            Append-only PostgreSQL event stream (<span className="mono">document_audit_logs</span>)
          </p>
        </div>
        <select
          className="select"
          style={{ width: 210 }}
          value={actionFilter}
          onChange={(e) => setActionFilter(e.target.value)}
        >
          <option value="all">All Event Types</option>
          {actions.map((act) => (
            <option key={act} value={act}>
              {act}
            </option>
          ))}
        </select>
      </div>

      <div className="table-wrap">
        <table className="data-table">
          <thead>
            <tr>
              <th>Timestamp</th>
              <th>Action</th>
              <th>Document</th>
              <th>Actor</th>
              <th>State Transition</th>
              <th>Notes</th>
            </tr>
          </thead>
          <tbody>
            {filtered.map((entry) => (
              <tr
                key={entry.id}
                className="clickable"
                onClick={() => onOpenDocument(entry.documentId)}
              >
                <td className="mono" style={{ fontSize: 12, color: "var(--text-muted)", whiteSpace: "nowrap" }}>
                  {new Date(entry.createdAt).toLocaleString()}
                </td>
                <td>
                  <span className="badge badge-neutral mono">{entry.action}</span>
                </td>
                <td style={{ fontWeight: 500 }}>{entry.documentTitle}</td>
                <td>
                  <div>{entry.actorName}</div>
                  <div className="mono" style={{ fontSize: 11, color: "var(--text-muted)" }}>
                    {entry.actorEmail}
                  </div>
                </td>
                <td className="mono" style={{ fontSize: 12 }}>
                  {entry.previousState || "—"} → {entry.newState || "—"}
                </td>
                <td style={{ color: "var(--text-secondary)", maxWidth: 280 }}>
                  {entry.note || "—"}
                </td>
              </tr>
            ))}
            {filtered.length === 0 && (
              <tr>
                <td colSpan={6} style={{ textAlign: "center", padding: 32, color: "var(--text-muted)" }}>
                  No audit events match the selected filter.
                </td>
              </tr>
            )}
          </tbody>
        </table>
      </div>
    </div>
  );
}
