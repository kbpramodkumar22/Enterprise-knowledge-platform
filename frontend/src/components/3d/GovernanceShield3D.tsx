import { motion } from "framer-motion";
import { CheckCircle2, Lock, ShieldCheck, Sparkles } from "lucide-react";

const GOVERNANCE_TIERS = [
  { label: "Validation", icon: CheckCircle2 },
  { label: "AI Enrichment", icon: Sparkles },
  { label: "Review & Approval", icon: Lock },
  { label: "Audit & Compliance", icon: ShieldCheck },
];

export function GovernanceShield3D() {
  return (
    <div
      className="card card-3d"
      style={{
        padding: 20,
        display: "flex",
        flexDirection: "column",
        alignItems: "center",
        justifyContent: "space-between",
        gap: 16,
        background:
          "radial-gradient(circle at 50% 28%, rgba(56, 189, 248, 0.16), rgba(139, 92, 246, 0.08) 55%, rgba(8, 15, 36, 0.9) 100%)",
      }}
    >
      <div style={{ textAlign: "center" }}>
        <div style={{ fontSize: 13.5, fontWeight: 700, color: "#ffffff" }}>
          Zero-Trust Governance Core
        </div>
        <div style={{ fontSize: 11.5, color: "var(--text-muted)" }}>
          RBAC · Separation of Duties · Append-Only Audit
        </div>
      </div>

      <motion.div
        animate={{ y: [0, -6, 0] }}
        transition={{ duration: 4, repeat: Infinity, ease: "easeInOut" }}
        style={{
          width: 96,
          height: 96,
          borderRadius: 24,
          background: "linear-gradient(145deg, rgba(34, 211, 238, 0.22), rgba(37, 99, 235, 0.28))",
          border: "1px solid rgba(56, 189, 248, 0.55)",
          boxShadow: "0 0 36px rgba(34, 211, 238, 0.35), inset 0 1px 0 rgba(255,255,255,0.2)",
          display: "flex",
          alignItems: "center",
          justifyContent: "center",
          transform: "rotateX(10deg)",
        }}
      >
        <ShieldCheck size={44} color="#22d3ee" />
      </motion.div>

      <div style={{ width: "100%", display: "flex", flexDirection: "column", gap: 7 }}>
        {GOVERNANCE_TIERS.map((tier) => {
          const Icon = tier.icon;
          return (
            <div
              key={tier.label}
              style={{
                display: "flex",
                alignItems: "center",
                justifyContent: "space-between",
                padding: "8px 12px",
                borderRadius: 10,
                background: "rgba(6, 13, 31, 0.85)",
                border: "1px solid rgba(56, 189, 248, 0.22)",
                fontSize: 12.5,
                fontWeight: 500,
              }}
            >
              <span style={{ display: "flex", alignItems: "center", gap: 8 }}>
                <Icon size={14} color="var(--accent-cyan)" />
                {tier.label}
              </span>
              <CheckCircle2 size={14} color="var(--status-success)" />
            </div>
          );
        })}
      </div>

      <div style={{ display: "flex", flexWrap: "wrap", gap: 6, justifyContent: "center" }}>
        {["ISO 27001", "SOC 2", "RBAC", "Audit Ready"].map((tag) => (
          <span key={tag} className="badge badge-info mono" style={{ fontSize: 10.5 }}>
            {tag}
          </span>
        ))}
      </div>
    </div>
  );
}
