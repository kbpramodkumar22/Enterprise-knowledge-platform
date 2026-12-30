import type {
  EnrichmentStatus,
  ReviewStatus,
  SensitivitySuggestion,
} from "../../types/platform";

export function ReviewStatusBadge({ status }: { status: ReviewStatus }) {
  const map: Record<ReviewStatus, { label: string; cls: string }> = {
    approved: { label: "Approved", cls: "badge-success" },
    in_review: { label: "In Review", cls: "badge-info" },
    pending_review: { label: "Pending Review", cls: "badge-warning" },
    rejected: { label: "Rejected", cls: "badge-danger" },
    archived: { label: "Archived", cls: "badge-neutral" },
  };
  const { label, cls } = map[status];
  return <span className={`badge ${cls}`}>{label}</span>;
}

export function EnrichmentStatusBadge({ status }: { status: EnrichmentStatus }) {
  const map: Record<EnrichmentStatus, { label: string; cls: string }> = {
    completed: { label: "AI Enriched", cls: "badge-success" },
    processing: { label: "Processing", cls: "badge-info" },
    queued: { label: "Queued", cls: "badge-info" },
    pending: { label: "Pending", cls: "badge-neutral" },
    skipped_low_quality: { label: "Skipped (Low Quality)", cls: "badge-warning" },
    failed: { label: "Failed", cls: "badge-danger" },
  };
  const { label, cls } = map[status];
  return <span className={`badge ${cls}`}>{label}</span>;
}

export function SensitivityBadge({ level }: { level: SensitivitySuggestion }) {
  const map: Record<SensitivitySuggestion, { label: string; cls: string }> = {
    public: { label: "Public (Advisory)", cls: "badge-success" },
    internal: { label: "Internal (Advisory)", cls: "badge-info" },
    confidential: { label: "Confidential (Advisory)", cls: "badge-warning" },
    restricted: { label: "Restricted (Advisory)", cls: "badge-danger" },
    unknown: { label: "Unknown (Advisory)", cls: "badge-neutral" },
  };
  const { label, cls } = map[level];
  return <span className={`badge ${cls}`}>{label}</span>;
}
