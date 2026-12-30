import { lazy, Suspense } from "react";
import { motion } from "framer-motion";
import { CheckCircle2, Cpu, FileSpreadsheet, FileText, Presentation, ShieldCheck, Sparkles, Upload } from "lucide-react";
import type { EnterpriseDocument } from "../../types/platform";

const HolographicCore3D = lazy(() => import("./HolographicCore3D"));

interface KnowledgeCoreStageProps {
  documents: EnterpriseDocument[];
  onFilterFormat?: (format: "PDF" | "DOCX" | "XLSX" | "PPTX") => void;
}

const FORMAT_CARDS: Array<{
  format: "PDF" | "DOCX" | "XLSX" | "PPTX";
  color: string;
  glow: string;
  icon: typeof FileText;
  posStyle: React.CSSProperties;
  delay: number;
}> = [
  {
    format: "PDF",
    color: "#fb7185",
    glow: "rgba(251, 113, 133, 0.3)",
    icon: FileText,
    posStyle: { top: 14, left: "8%" },
    delay: 0,
  },
  {
    format: "DOCX",
    color: "#38bdf8",
    glow: "rgba(56, 189, 248, 0.3)",
    icon: FileText,
    posStyle: { top: 8, right: "10%" },
    delay: 0.4,
  },
  {
    format: "XLSX",
    color: "#34d399",
    glow: "rgba(52, 211, 153, 0.3)",
    icon: FileSpreadsheet,
    posStyle: { bottom: 68, left: "5%" },
    delay: 0.8,
  },
  {
    format: "PPTX",
    color: "#fbbf24",
    glow: "rgba(251, 191, 36, 0.3)",
    icon: Presentation,
    posStyle: { bottom: 68, right: "6%" },
    delay: 1.2,
  },
];

const PIPELINE_STEPS = [
  { label: "Validation", icon: Upload },
  { label: "Extraction", icon: FileText },
  { label: "Duplicate Check", icon: Cpu },
  { label: "AI Enrichment", icon: Sparkles },
  { label: "Review & Approval", icon: ShieldCheck },
];

export function KnowledgeCoreStage({ documents, onFilterFormat }: KnowledgeCoreStageProps) {
  return (
    <div
      className="card card-3d"
      style={{
        background:
          "radial-gradient(circle at 50% 42%, rgba(34, 211, 238, 0.16), rgba(37, 99, 235, 0.08) 45%, rgba(8, 15, 36, 0.88) 85%)",
        padding: "16px 18px 14px",
        display: "flex",
        flexDirection: "column",
        justifyContent: "space-between",
        minHeight: 330,
      }}
    >
      <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
        <div>
          <div style={{ fontSize: 13.5, fontWeight: 700, color: "#ffffff", letterSpacing: "-0.01em" }}>
            AI Knowledge Core
          </div>
          <div style={{ fontSize: 11.5, color: "var(--text-muted)" }}>
            Multi-format neural ingestion &amp; metadata synthesis
          </div>
        </div>
        <span className="badge badge-info mono">WebGL · Live</span>
      </div>

      <div style={{ position: "relative", height: 225, margin: "4px 0" }}>
        <Suspense
          fallback={
            <div style={{ height: 225, display: "flex", alignItems: "center", justifyContent: "center", color: "var(--accent-cyan)" }}>
              Initializing 3D Core…
            </div>
          }
        >
          <HolographicCore3D height={225} />
        </Suspense>

        {/* Luminous 3D Core Pedestal */}
        <div
          aria-hidden="true"
          style={{
            position: "absolute",
            bottom: 10,
            left: "50%",
            transform: "translateX(-50%) rotateX(68deg)",
            width: 170,
            height: 64,
            borderRadius: "50%",
            background: "radial-gradient(circle, rgba(34,211,238,0.45), rgba(37,99,235,0.22) 60%, transparent 75%)",
            border: "1px solid rgba(56,189,248,0.45)",
            boxShadow: "0 0 28px rgba(34,211,238,0.35)",
            pointerEvents: "none",
          }}
        />

        {FORMAT_CARDS.map((item) => {
          const Icon = item.icon;
          const count = documents.filter((d) => d.fileFormat === item.format).length;
          return (
            <motion.button
              key={item.format}
              type="button"
              onClick={() => onFilterFormat?.(item.format)}
              animate={{ y: [0, -6, 0] }}
              transition={{ duration: 3.6, repeat: Infinity, delay: item.delay, ease: "easeInOut" }}
              whileHover={{ scale: 1.07 }}
              style={{
                position: "absolute",
                ...item.posStyle,
                display: "flex",
                alignItems: "center",
                gap: 7,
                padding: "6px 11px",
                borderRadius: 10,
                background: "rgba(9, 17, 38, 0.84)",
                backdropFilter: "blur(10px)",
                border: `1px solid ${item.glow}`,
                boxShadow: `0 0 16px ${item.glow}`,
                color: "#f8fafc",
                cursor: onFilterFormat ? "pointer" : "default",
                fontSize: 12,
                fontWeight: 600,
              }}
            >
              <Icon size={14} color={item.color} />
              <span className="mono">{item.format}</span>
              <span className="mono" style={{ fontSize: 11, color: "var(--text-muted)" }}>
                {count}
              </span>
            </motion.button>
          );
        })}
      </div>

      {/* 5-Stage Pipeline Strip */}
      <div
        style={{
          display: "flex",
          alignItems: "center",
          justifyContent: "space-between",
          gap: 6,
          padding: "8px 10px",
          borderRadius: 10,
          background: "rgba(5, 11, 26, 0.78)",
          border: "1px solid var(--border-hairline)",
          overflowX: "auto",
        }}
      >
        {PIPELINE_STEPS.map((step, idx) => {
          const Icon = step.icon;
          return (
            <div
              key={step.label}
              style={{
                display: "flex",
                alignItems: "center",
                gap: 5,
                fontSize: 11,
                color: idx === 3 ? "var(--accent-cyan)" : "var(--text-secondary)",
                whiteSpace: "nowrap",
              }}
            >
              <Icon size={12} color={idx === 4 ? "var(--status-success)" : "var(--accent-cyan)"} />
              <span>{step.label}</span>
              {idx < PIPELINE_STEPS.length - 1 && (
                <span style={{ color: "var(--text-faint)", marginLeft: 4 }}>›</span>
              )}
            </div>
          );
        })}
        <CheckCircle2 size={13} color="var(--status-success)" />
      </div>
    </div>
  );
}
