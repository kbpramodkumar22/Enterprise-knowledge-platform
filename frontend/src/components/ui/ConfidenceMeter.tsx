export function ConfidenceMeter({
  score,
  label,
}: {
  score: number;
  label?: string;
}) {
  const pct = Math.round(Math.max(0, Math.min(1, score)) * 100);
  const color =
    pct >= 85
      ? "var(--status-success)"
      : pct >= 60
      ? "var(--accent-primary)"
      : "var(--status-warning)";

  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 4, minWidth: 110 }}>
      {label && (
        <div style={{ display: "flex", justifyContent: "space-between", fontSize: 12 }}>
          <span style={{ color: "var(--text-secondary)" }}>{label}</span>
          <span className="mono" style={{ fontWeight: 600 }}>
            {pct}%
          </span>
        </div>
      )}
      <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
        <div
          style={{
            flex: 1,
            height: 6,
            borderRadius: 999,
            background: "var(--bg-subtle)",
            overflow: "hidden",
          }}
        >
          <div
            style={{
              width: `${pct}%`,
              height: "100%",
              background: color,
              borderRadius: 999,
              transition: "width 0.2s ease",
            }}
          />
        </div>
        {!label && (
          <span className="mono" style={{ fontSize: 12, fontWeight: 600, minWidth: 34 }}>
            {pct}%
          </span>
        )}
      </div>
    </div>
  );
}
