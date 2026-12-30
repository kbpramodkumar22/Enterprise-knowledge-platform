import { useEffect, useMemo, useState } from "react";
import { motion, AnimatePresence } from "framer-motion";
import {
  CheckSquare,
  FileText,
  History,
  Home,
  Lock,
  LogIn,
  LogOut,
  MessageSquareText,
  RotateCcw,
  Settings,
  Upload,
} from "lucide-react";
import {
  DEMO_PERSONAS,
  INITIAL_AUDIT_LOGS,
  INITIAL_DOCUMENTS,
} from "./data/mockEnterpriseData";
import type {
  AuditLogEntry,
  EnterpriseDocument,
  NavTab,
  UserPersona,
} from "./types/platform";
import { isSupabaseClientConfigured, supabaseClient } from "./lib/supabase";
import { platformApi, type AuthMeResponse } from "./lib/apiClient";
import {
  canUserAccessDocument,
  filterDocumentsForRole,
  getAllowedTabsForRole,
  getWorkspaceLabel,
} from "./lib/roleVisibility";
import { PKMonogram } from "./components/brand/PKMonogram";
import { KnowledgeUniversePrototype } from "./components/universe/KnowledgeUniversePrototype";
import { DocumentsPage } from "./pages/DocumentsPage";
import { UploadPage } from "./pages/UploadPage";
import { DocumentDetailPage } from "./pages/DocumentDetailPage";
import { ApprovalsPage } from "./pages/ApprovalsPage";
import { KnowledgeAssistantPage } from "./pages/KnowledgeAssistantPage";
import { AuditLogsPage } from "./pages/AuditLogsPage";
import { SettingsPage } from "./pages/SettingsPage";

const NAV_LABELS: Record<NavTab, string> = {
  dashboard: "AI Knowledge Universe",
  documents: "Document Library",
  upload: "Document Upload",
  approvals: "Governance Centre",
  assistant: "Knowledge Assistant",
  audit: "Audit History",
  settings: "Settings",
};

export function App() {
  const [activeTab, setActiveTab] = useState<NavTab>("dashboard");
  const [selectedDocId, setSelectedDocId] = useState<string | null>(null);
  const [documents, setDocuments] = useState<EnterpriseDocument[]>(INITIAL_DOCUMENTS);
  const [auditLogs, setAuditLogs] = useState<AuditLogEntry[]>(INITIAL_AUDIT_LOGS);
  const [activePersonaId, setActivePersonaId] = useState<string>(DEMO_PERSONAS[1].id);
  const [resetSignal, setResetSignal] = useState(0);
  const [authAccessToken, setAuthAccessToken] = useState<string | null>(null);
  const [verifiedAuthUser, setVerifiedAuthUser] = useState<AuthMeResponse | null>(null);
  const [showSignInModal, setShowSignInModal] = useState(false);
  const [signInEmail, setSignInEmail] = useState("");
  const [signInPassword, setSignInPassword] = useState("");
  const [signInError, setSignInError] = useState<string | null>(null);
  const [signingIn, setSigningIn] = useState(false);

  useEffect(() => {
    if (!supabaseClient) return;
    let mounted = true;

    const syncSession = async (token: string | null) => {
      if (!mounted) return;
      setAuthAccessToken(token);
      if (!token) {
        setVerifiedAuthUser(null);
        return;
      }
      try {
        const me = await platformApi.getAuthMe(token);
        if (mounted) {
          setVerifiedAuthUser(me);
        }
      } catch {
        if (mounted) {
          setVerifiedAuthUser(null);
        }
      }
    };

    supabaseClient.auth.getSession().then(({ data }) => {
      syncSession(data.session?.access_token ?? null);
    });

    const { data: sub } = supabaseClient.auth.onAuthStateChange((_event, session) => {
      syncSession(session?.access_token ?? null);
    });

    return () => {
      mounted = false;
      sub.subscription.unsubscribe();
    };
  }, []);

  const activeUser: UserPersona = useMemo(() => {
    if (verifiedAuthUser) {
      return {
        id: verifiedAuthUser.user_id,
        name: verifiedAuthUser.email?.split("@")[0] ?? "Authenticated User",
        email: verifiedAuthUser.email ?? "authenticated@enterprise.local",
        role: verifiedAuthUser.product_role,
        backendRole:
          verifiedAuthUser.product_role === "approver"
            ? "reviewer"
            : verifiedAuthUser.product_role === "viewer"
              ? "authenticated"
              : "uploader",
        department: "Enterprise Governance",
      };
    }
    return DEMO_PERSONAS.find((p) => p.id === activePersonaId) ?? DEMO_PERSONAS[0];
  }, [verifiedAuthUser, activePersonaId]);

  const allowedTabs = useMemo(
    () => getAllowedTabsForRole(activeUser.role),
    [activeUser.role]
  );

  const effectiveTab: NavTab = allowedTabs.includes(activeTab)
    ? activeTab
    : "dashboard";

  const roleVisibleDocuments = useMemo(
    () => filterDocumentsForRole(documents, activeUser),
    [documents, activeUser]
  );

  const selectedDocument = useMemo(() => {
    const found = documents.find((d) => d.id === selectedDocId) ?? null;
    if (!found) return null;
    return canUserAccessDocument(found, activeUser) ? found : null;
  }, [documents, selectedDocId, activeUser]);

  const pendingApprovalsCount = useMemo(
    () =>
      documents.filter(
        (d) => d.reviewStatus === "in_review" || d.reviewStatus === "pending_review"
      ).length,
    [documents]
  );

  function openDocument(docId: string) {
    const target = documents.find((d) => d.id === docId);
    if (target && !canUserAccessDocument(target, activeUser)) {
      return;
    }
    setSelectedDocId(docId);
  }

  function handleNavigate(tab: NavTab) {
    setSelectedDocId(null);
    setActiveTab(allowedTabs.includes(tab) ? tab : "dashboard");
  }

  async function handleSignInSubmit(e: React.FormEvent) {
    e.preventDefault();
    if (!supabaseClient) return;
    setSigningIn(true);
    setSignInError(null);
    const { error } = await supabaseClient.auth.signInWithPassword({
      email: signInEmail.trim(),
      password: signInPassword,
    });
    setSigningIn(false);
    if (error) {
      setSignInError(error.message);
      return;
    }
    setShowSignInModal(false);
    setSignInPassword("");
  }

  async function handleSignOut() {
    if (!supabaseClient) return;
    await supabaseClient.auth.signOut();
    setVerifiedAuthUser(null);
    setAuthAccessToken(null);
  }

  function appendAudit(entry: Omit<AuditLogEntry, "id" | "createdAt">) {
    setAuditLogs((prev) => [
      {
        ...entry,
        id: `aud-${Date.now()}-${Math.random().toString(16).slice(2, 6)}`,
        createdAt: new Date().toISOString(),
      },
      ...prev,
    ]);
  }

  function handleDocumentUploaded(doc: EnterpriseDocument) {
    setDocuments((prev) => [doc, ...prev]);
    appendAudit({
      documentId: doc.id,
      documentTitle: doc.title,
      actorName: activeUser.name,
      actorEmail: activeUser.email,
      action: "document_created",
      newState: "pending_review (v1)",
      note: `Uploaded ${doc.originalFilename}`,
    });
  }

  function handleSubmitForReview(docId: string) {
    const target = documents.find((d) => d.id === docId);
    if (!target) return;
    const prevStatus = target.reviewStatus;
    const now = new Date().toISOString();

    setDocuments((prev) =>
      prev.map((d) =>
        d.id === docId ? { ...d, reviewStatus: "in_review", updatedAt: now } : d
      )
    );
    appendAudit({
      documentId: docId,
      documentTitle: target.title,
      actorName: activeUser.name,
      actorEmail: activeUser.email,
      action: "review_updated",
      previousState: prevStatus,
      newState: "in_review",
      note: "Submitted for governance review.",
    });
  }

  function handleApprove(docId: string, notes: string) {
    const target = documents.find((d) => d.id === docId);
    if (!target) return;
    const now = new Date().toISOString();

    setDocuments((prev) =>
      prev.map((d) =>
        d.id === docId
          ? {
              ...d,
              reviewStatus: "approved",
              reviewedByName: activeUser.name,
              reviewedAt: now,
              reviewNotes: notes,
              updatedAt: now,
            }
          : d
      )
    );
    appendAudit({
      documentId: docId,
      documentTitle: target.title,
      actorName: activeUser.name,
      actorEmail: activeUser.email,
      action: "review_updated",
      previousState: target.reviewStatus,
      newState: "approved",
      note: notes,
    });
  }

  function handleReject(docId: string, notes: string) {
    const target = documents.find((d) => d.id === docId);
    if (!target) return;
    const now = new Date().toISOString();

    setDocuments((prev) =>
      prev.map((d) =>
        d.id === docId
          ? {
              ...d,
              reviewStatus: "rejected",
              reviewedByName: activeUser.name,
              reviewedAt: now,
              reviewNotes: notes,
              updatedAt: now,
            }
          : d
      )
    );
    appendAudit({
      documentId: docId,
      documentTitle: target.title,
      actorName: activeUser.name,
      actorEmail: activeUser.email,
      action: "review_updated",
      previousState: target.reviewStatus,
      newState: "rejected",
      note: notes,
    });
  }

  function handleTriggerEnrichment(docId: string) {
    const target = documents.find((d) => d.id === docId);
    if (!target) return;
    const now = new Date().toISOString();
    setDocuments((prev) =>
      prev.map((d) =>
        d.id === docId
          ? { ...d, enrichmentStatus: "completed", updatedAt: now }
          : d
      )
    );
    appendAudit({
      documentId: docId,
      documentTitle: target.title,
      actorName: activeUser.name,
      actorEmail: activeUser.email,
      action: "processing_completed",
      newState: "enrichment: completed",
      note: "AI metadata enrichment completed and validated.",
    });
  }

  const isUniverseHome = !selectedDocument && effectiveTab === "dashboard";
  const viewKey = selectedDocument ? `doc-${selectedDocument.id}` : effectiveTab;
  const workspaceLabel = getWorkspaceLabel(activeUser.role);

  return (
    <div style={{ minHeight: "100vh", display: "flex", flexDirection: "column", position: "relative" }}>
      {/* Unified Spatial Topbar */}
      <header className="topbar" style={{ zIndex: 40 }}>
        <div style={{ display: "flex", alignItems: "center", gap: 11 }}>
          <PKMonogram size={34} />
          <div>
            <div style={{ fontSize: 13.5, fontWeight: 700, color: "#ffffff", letterSpacing: "0.02em" }}>
              PRAMOD KUMAR
            </div>
            <div style={{ fontSize: 10.5, color: "var(--text-muted)" }}>
              Founder &amp; Product Creator
            </div>
          </div>
        </div>

        <div style={{ textAlign: "center" }}>
          <h1 className="topbar-title" style={{ margin: 0 }}>
            {selectedDocument ? "Document Details" : NAV_LABELS[effectiveTab]}
          </h1>
          <div className="mono" style={{ fontSize: 10, color: "var(--accent-cyan)", letterSpacing: "0.1em" }}>
            {workspaceLabel.toUpperCase()} · ENTERPRISE AI KNOWLEDGE PLATFORM
          </div>
        </div>

        <div className="topbar-actions">
          {isUniverseHome && (
            <button
              className="btn btn-secondary btn-sm"
              onClick={() => setResetSignal((n) => n + 1)}
            >
              <RotateCcw size={13} /> Reset Camera
            </button>
          )}
          {verifiedAuthUser && authAccessToken ? (
            <>
              <span className="badge badge-info mono" style={{ display: "inline-flex", alignItems: "center", gap: 6 }}>
                <Lock size={11} /> Verified JWT · {activeUser.role}
              </span>
              <button className="btn btn-secondary btn-sm" onClick={handleSignOut}>
                <LogOut size={13} /> Sign Out
              </button>
            </>
          ) : (
            <>
              <select
                aria-label="Active Session Persona"
                className="persona-select"
                style={{ width: 205 }}
                value={activePersonaId}
                onChange={(e) => setActivePersonaId(e.target.value)}
              >
                {DEMO_PERSONAS.map((p) => (
                  <option key={p.id} value={p.id}>
                    {p.name} ({p.role})
                  </option>
                ))}
              </select>
              {isSupabaseClientConfigured && (
                <button
                  className="btn btn-secondary btn-sm"
                  onClick={() => setShowSignInModal(true)}
                >
                  <LogIn size={13} /> Sign In
                </button>
              )}
            </>
          )}
        </div>
      </header>

      {/* Main Content Area: Full-bleed 3D Universe on Home, or Glass Workspace for modules */}
      {isUniverseHome ? (
        <KnowledgeUniversePrototype
          documents={documents}
          auditLogs={auditLogs}
          activeUser={activeUser}
          onSelectDocument={openDocument}
          onNavigateModule={handleNavigate}
          resetSignal={resetSignal}
        />
      ) : (
        <main className="page-content" style={{ paddingBottom: 104 }}>
          <AnimatePresence mode="wait">
            <motion.div
              key={viewKey}
              initial={{ opacity: 0, y: 10 }}
              animate={{ opacity: 1, y: 0 }}
              exit={{ opacity: 0, y: -6 }}
              transition={{ duration: 0.18 }}
              style={{ display: "flex", flexDirection: "column", gap: 20 }}
            >
              {selectedDocument ? (
                <DocumentDetailPage
                  document={selectedDocument}
                  activeUser={activeUser}
                  onBack={() => setSelectedDocId(null)}
                  onSubmitForReview={handleSubmitForReview}
                  onTriggerEnrichment={handleTriggerEnrichment}
                />
              ) : effectiveTab === "documents" ? (
                <DocumentsPage
                  documents={documents}
                  activeUser={activeUser}
                  onOpenDocument={openDocument}
                  onNavigate={handleNavigate}
                />
              ) : effectiveTab === "upload" ? (
                <UploadPage
                  activeUser={activeUser}
                  existingDocuments={documents}
                  onDocumentUploaded={handleDocumentUploaded}
                  onOpenDocument={openDocument}
                />
              ) : effectiveTab === "approvals" ? (
                <ApprovalsPage
                  documents={documents}
                  activeUser={activeUser}
                  onApprove={handleApprove}
                  onReject={handleReject}
                  onOpenDocument={openDocument}
                />
              ) : effectiveTab === "assistant" ? (
                <KnowledgeAssistantPage
                  documents={documents}
                  onOpenDocument={openDocument}
                />
              ) : effectiveTab === "audit" ? (
                <AuditLogsPage auditLogs={auditLogs} onOpenDocument={openDocument} />
              ) : (
                <SettingsPage
                  activeUser={activeUser}
                  personas={DEMO_PERSONAS}
                  onSelectPersona={setActivePersonaId}
                />
              )}
            </motion.div>
          </AnimatePresence>
        </main>
      )}

      {/* Role-Specific Spatial Navigation Dock */}
      <nav
        aria-label="Spatial Navigation Dock"
        className="spatial-dock"
        style={{
          position: "fixed",
          bottom: 16,
          left: "50%",
          transform: "translateX(-50%)",
          zIndex: 50,
          display: "flex",
          alignItems: "center",
          gap: 6,
          padding: "8px 14px",
          borderRadius: 18,
          background: "rgba(6, 13, 31, 0.88)",
          backdropFilter: "blur(20px)",
          border: "1px solid rgba(56, 189, 248, 0.34)",
          boxShadow: "0 14px 38px rgba(2, 6, 23, 0.85), 0 0 24px rgba(34, 211, 238, 0.14)",
          maxWidth: "96vw",
          overflowX: "auto",
        }}
      >
        <button
          className={`btn btn-sm ${isUniverseHome ? "btn-primary" : "btn-secondary"}`}
          onClick={() => handleNavigate("dashboard")}
        >
          <Home size={14} /> Home
        </button>
        {allowedTabs.includes("documents") && (
          <button
            className={`btn btn-sm ${!selectedDocument && effectiveTab === "documents" ? "btn-primary" : "btn-secondary"}`}
            onClick={() => handleNavigate("documents")}
          >
            <FileText size={14} />{" "}
            {activeUser.role === "viewer"
              ? `Approved Library (${roleVisibleDocuments.length})`
              : `Documents (${roleVisibleDocuments.length})`}
          </button>
        )}
        {allowedTabs.includes("upload") && (
          <button
            className={`btn btn-sm ${!selectedDocument && effectiveTab === "upload" ? "btn-primary" : "btn-secondary"}`}
            onClick={() => handleNavigate("upload")}
          >
            <Upload size={14} /> Upload
          </button>
        )}
        {allowedTabs.includes("approvals") && (
          <button
            className={`btn btn-sm ${!selectedDocument && effectiveTab === "approvals" ? "btn-primary" : "btn-secondary"}`}
            onClick={() => handleNavigate("approvals")}
          >
            <CheckSquare size={14} /> Approvals ({pendingApprovalsCount})
          </button>
        )}
        {allowedTabs.includes("assistant") && (
          <button
            className={`btn btn-sm ${!selectedDocument && effectiveTab === "assistant" ? "btn-primary" : "btn-secondary"}`}
            onClick={() => handleNavigate("assistant")}
          >
            <MessageSquareText size={14} /> Knowledge Assistant
          </button>
        )}
        {allowedTabs.includes("audit") && (
          <button
            className={`btn btn-sm ${!selectedDocument && effectiveTab === "audit" ? "btn-primary" : "btn-secondary"}`}
            onClick={() => handleNavigate("audit")}
          >
            <History size={14} /> Audit Logs
          </button>
        )}
        {allowedTabs.includes("settings") && (
          <button
            className={`btn btn-sm ${!selectedDocument && effectiveTab === "settings" ? "btn-primary" : "btn-secondary"}`}
            onClick={() => handleNavigate("settings")}
          >
            <Settings size={14} /> Settings
          </button>
        )}
      </nav>

      {/* Supabase Auth Sign-In Modal */}
      {showSignInModal && (
        <div
          role="dialog"
          aria-label="Supabase Authentication"
          style={{
            position: "fixed",
            inset: 0,
            zIndex: 80,
            background: "rgba(2, 6, 23, 0.78)",
            backdropFilter: "blur(8px)",
            display: "flex",
            alignItems: "center",
            justifyContent: "center",
            padding: 20,
          }}
        >
          <form
            onSubmit={handleSignInSubmit}
            className="card"
            style={{ width: "100%", maxWidth: 400, padding: 24, display: "flex", flexDirection: "column", gap: 14 }}
          >
            <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
              <h2 style={{ margin: 0, fontSize: 16 }}>Sign In with Supabase Auth</h2>
              <button type="button" className="btn btn-secondary btn-sm" onClick={() => setShowSignInModal(false)}>
                Close
              </button>
            </div>
            <p style={{ margin: 0, fontSize: 12.5, color: "var(--text-secondary)" }}>
              Your workspace role (Contributor, Approver, or Viewer) is verified server-side via <code>/api/auth/me</code>.
            </p>
            {signInError && <div className="banner banner-danger">{signInError}</div>}
            <input
              type="email"
              className="input"
              placeholder="Email address"
              value={signInEmail}
              onChange={(e) => setSignInEmail(e.target.value)}
              required
            />
            <input
              type="password"
              className="input"
              placeholder="Password"
              value={signInPassword}
              onChange={(e) => setSignInPassword(e.target.value)}
              required
            />
            <button type="submit" className="btn btn-primary" disabled={signingIn}>
              {signingIn ? "Signing in..." : "Sign In"}
            </button>
          </form>
        </div>
      )}
    </div>
  );
}
export default App;
