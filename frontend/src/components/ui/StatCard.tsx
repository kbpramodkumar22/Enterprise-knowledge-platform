import type { ReactNode } from "react";
import { motion } from "framer-motion";

export function StatCard({
  label,
  value,
  hint,
  icon,
}: {
  label: string;
  value: string | number;
  hint: string;
  icon: ReactNode;
}) {
  return (
    <motion.div
      className="card card-3d"
      whileHover={{ y: -3, scale: 1.01 }}
      transition={{ duration: 0.18 }}
    >
      <div className="card-body" style={{ display: "flex", flexDirection: "column", gap: 10 }}>
        <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between" }}>
          <span style={{ fontSize: 12.5, fontWeight: 500, color: "var(--text-muted)" }}>
            {label}
          </span>
          <span
            style={{
              width: 30,
              height: 30,
              borderRadius: 8,
              background: "rgba(34, 211, 238, 0.1)",
              border: "1px solid rgba(56, 189, 248, 0.25)",
              display: "flex",
              alignItems: "center",
              justifyContent: "center",
            }}
          >
            {icon}
          </span>
        </div>
        <div
          style={{
            fontSize: 28,
            fontWeight: 700,
            letterSpacing: "-0.02em",
            lineHeight: 1.1,
            color: "#ffffff",
          }}
        >
          {value}
        </div>
        <div style={{ fontSize: 12, color: "var(--accent-cyan)" }}>{hint}</div>
      </div>
    </motion.div>
  );
}
