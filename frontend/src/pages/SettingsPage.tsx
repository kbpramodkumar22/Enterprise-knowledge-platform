import { useState } from "react";
import { Activity, Database, KeyRound, Shield } from "lucide-react";
import { platformApi } from "../lib/apiClient";
import { isSupabaseClientConfigured } from "../lib/supabase";
import type { UserPersona } from "../types/platform";

interface SettingsPageProps {
  activeUser: UserPersona;
  personas: UserPersona[];
  onSelectPersona: (id: string) => void;
}

export function SettingsPage({
  activeUser,
  personas,
  onSelectPersona,
}: SettingsPageProps) {
  const [healthStatus, setHealthStatus] = useState<string>("Not checked");

  async function handleHealthCheck() {
    setHealthStatus("Checking /api/health...");
    try {
      const res = await platformApi.checkHealth();
      setHealthStatus(`Connected (${res.status} — ${res.application})`);
    } catch (err) {
      setHealthStatus(
        `Backend unreachable from browser (${err instanceof Error ? err.message : "offline"})`
      );
    }
  }

  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 18 }}>
      <div className="card">
        <div className="card-header">
          <div>
            <h2 className="card-title">Platform Integration & Security Posture</h2>
            <p className="card-subtitle">
              Connected to FastAPI backend and Supabase Auth without exposing server credentials
            </p>
          </div>
          <button className="btn btn-secondary btn-sm" onClick={() => void handleHealthCheck()}>
            <Activity size={14} /> Check FastAPI Health
          </button>
        </div>
        <div className="card-body" style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(260px, 1fr))", gap: 16 }}>
          <div style={{ padding: 14, border: "1px solid var(--border-hairline)", borderRadius: "var(--radius-md)" }}>
            <div style={{ display: "flex", alignItems: "center", gap: 8, fontWeight: 600, marginBottom: 6 }}>
              <Database size={16} color="var(--accent-primary)" /> FastAPI Backend
            </div>
            <div className="mono" style={{ fontSize: 12, color: "var(--text-secondary)" }}>
              Status: {healthStatus}
            </div>
          </div>

          <div style={{ padding: 14, border: "1px solid var(--border-hairline)", borderRadius: "var(--radius-md)" }}>
            <div style={{ display: "flex", alignItems: "center", gap: 8, fontWeight: 600, marginBottom: 6 }}>
              <KeyRound size={16} color="var(--status-success)" /> Supabase Auth (Client)
            </div>
            <div className="mono" style={{ fontSize: 12, color: "var(--text-secondary)" }}>
              {isSupabaseClientConfigured
                ? "Configured via VITE_SUPABASE_URL + VITE_SUPABASE_ANON_KEY"
                : "Demo Mode (set VITE_SUPABASE_URL & VITE_SUPABASE_ANON_KEY in .env.local)"}
            </div>
          </div>

          <div style={{ padding: 14, border: "1px solid var(--border-hairline)", borderRadius: "var(--radius-md)" }}>
            <div style={{ display: "flex", alignItems: "center", gap: 8, fontWeight: 600, marginBottom: 6 }}>
              <Shield size={16} color="var(--accent-indigo)" /> Credential Isolation
            </div>
            <div style={{ fontSize: 12.5, color: "var(--text-secondary)" }}>
              <span className="mono">SUPABASE_SERVICE_ROLE_KEY</span>,{" "}
              <span className="mono">GEMINI_API_KEY</span>, and{" "}
              <span className="mono">ANTHROPIC_API_KEY</span> remain strictly server-side.
            </div>
          </div>
        </div>
      </div>

      <div className="card">
        <div className="card-header">
          <div>
            <h2 className="card-title">Demo Persona & RBAC Simulation</h2>
            <p className="card-subtitle">
              Switch active identity to verify uploader vs. reviewer separation-of-duties rules
            </p>
          </div>
        </div>
        <div className="card-body" style={{ display: "flex", flexDirection: "column", gap: 10 }}>
          {personas.map((p) => (
            <label
              key={p.id}
              style={{
                display: "flex",
                alignItems: "center",
                justifyContent: "space-between",
                padding: 12,
                borderRadius: "var(--radius-md)",
                border: `1px solid ${p.id === activeUser.id ? "var(--accent-cyan)" : "var(--border-hairline)"}`,
                background: p.id === activeUser.id ? "var(--accent-primary-soft)" : "rgba(6, 13, 31, 0.72)",
                cursor: "pointer",
              }}
            >
              <div style={{ display: "flex", alignItems: "center", gap: 10 }}>
                <input
                  type="radio"
                  name="persona"
                  checked={p.id === activeUser.id}
                  onChange={() => onSelectPersona(p.id)}
                />
                <div>
                  <div style={{ fontWeight: 600 }}>{p.name}</div>
                  <div className="mono" style={{ fontSize: 12, color: "var(--text-muted)" }}>
                    {p.email} · {p.department}
                  </div>
                </div>
              </div>
              <span className="badge badge-info mono">{p.role}</span>
            </label>
          ))}
        </div>
      </div>
    </div>
  );
}
