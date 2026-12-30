import { useMemo, useState } from "react";
import { BookOpen, Compass, Network, Send, ShieldCheck, Sparkles } from "lucide-react";
import type { AssistantMessage, EnterpriseDocument, KnowledgeCitation } from "../types/platform";

interface KnowledgeAssistantPageProps {
  documents: EnterpriseDocument[];
  onOpenDocument: (docId: string) => void;
}

const SUGGESTED_PROMPTS = [
  "What is the GOOSE messaging latency budget in IEC 61850?",
  "Summarize Q4 fleet availability and MTTD metrics.",
  "What cyber-physical isolation rules apply to IED configuration?",
];

export function KnowledgeAssistantPage({
  documents,
  onOpenDocument,
}: KnowledgeAssistantPageProps) {
  const approvedDocs = useMemo(
    () => documents.filter((d) => d.reviewStatus === "approved"),
    [documents]
  );

  const allTopics = useMemo(
    () =>
      Array.from(
        new Set(
          approvedDocs.flatMap((d) => [
            ...(d.aiMetadata?.topics ?? []),
            ...(d.aiMetadata?.keywords ?? []),
          ])
        )
      ).slice(0, 14),
    [approvedDocs]
  );

  const [selectedTopic, setSelectedTopic] = useState<string | null>(null);
  const [input, setInput] = useState("");
  const [messages, setMessages] = useState<AssistantMessage[]>([
    {
      id: "msg-welcome",
      role: "assistant",
      content: `Exploring ${approvedDocs.length} approved enterprise document(s). Select a topic in the Knowledge Graph or ask a question below to inspect page-level citations.`,
      timestamp: new Date().toISOString(),
    },
  ]);

  const topicFilteredDocs = useMemo(() => {
    if (!selectedTopic) return approvedDocs;
    const t = selectedTopic.toLowerCase();
    return approvedDocs.filter(
      (d) =>
        (d.aiMetadata?.topics.some((x) => x.toLowerCase() === t) ?? false) ||
        (d.aiMetadata?.keywords.some((x) => x.toLowerCase() === t) ?? false)
    );
  }, [approvedDocs, selectedTopic]);

  const latestCitations = useMemo(() => {
    for (let i = messages.length - 1; i >= 0; i--) {
      if (messages[i].citations && messages[i].citations!.length > 0) {
        return messages[i].citations!;
      }
    }
    return approvedDocs.map((d) => ({
      documentId: d.id,
      documentTitle: d.title,
      pageLabel: d.extractedPreview[0]?.label || `v${d.currentVersion}`,
      excerpt: d.extractedPreview[0]?.text.slice(0, 160) || d.aiMetadata?.shortSummary || "",
    }));
  }, [messages, approvedDocs]);

  function answerQuestion(questionText: string) {
    const trimmed = questionText.trim();
    if (!trimmed) return;

    const userMsg: AssistantMessage = {
      id: `u-${Date.now()}`,
      role: "user",
      content: trimmed,
      timestamp: new Date().toISOString(),
    };

    const q = trimmed.toLowerCase();
    const citations: KnowledgeCitation[] = [];
    for (const doc of approvedDocs) {
      const hay = `${doc.title} ${doc.aiMetadata?.detailedSummary ?? ""} ${doc.extractedPreview.map((p) => p.text).join(" ")}`.toLowerCase();
      const words = q.split(/\s+/).filter((w) => w.length > 3);
      if (words.some((w) => hay.includes(w))) {
        const preview = doc.extractedPreview[0];
        citations.push({
          documentId: doc.id,
          documentTitle: doc.title,
          pageLabel: preview?.label || `v${doc.currentVersion}`,
          excerpt: preview?.text.slice(0, 180) || doc.aiMetadata?.shortSummary || "",
        });
      }
    }

    const answerContent =
      citations.length > 0
        ? `Based on ${citations.length} approved enterprise source(s): ${citations
            .map((c) => `${c.documentTitle} (${c.pageLabel}) states: "${c.excerpt}..."`)
            .join(" ")}`
        : "No matching passages were found in currently approved knowledge documents. Rejected and unapproved documents are excluded by governance policy.";

    const assistantMsg: AssistantMessage = {
      id: `a-${Date.now() + 1}`,
      role: "assistant",
      content: answerContent,
      citations,
      timestamp: new Date().toISOString(),
    };

    setMessages((prev) => [...prev, userMsg, assistantMsg]);
    setInput("");
  }

  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 16 }}>
      <div className="banner banner-info">
        <ShieldCheck size={17} style={{ flexShrink: 0, marginTop: 1 }} />
        <div>
          <strong>Demo / Mock Q&amp;A Mode (RAG Not Yet Implemented):</strong>{" "}
          Simulated client-side retrieval over{" "}
          <strong>{approvedDocs.length} approved document(s)</strong> (
          {documents.length - approvedDocs.length} unapproved/rejected document(s) excluded).
          Live vector search (<span className="mono">pgvector</span>) will power this workspace in the RAG milestone.
        </div>
      </div>

      {/* 3-Panel Knowledge Discovery Workspace */}
      <div className="discovery-grid">
        {/* Left: Topic & Concept Explorer + Relevant Docs */}
        <div className="card card-3d" style={{ display: "flex", flexDirection: "column" }}>
          <div className="card-header">
            <div>
              <h2 className="card-title" style={{ display: "flex", alignItems: "center", gap: 7 }}>
                <Compass size={15} color="var(--accent-cyan)" /> Topic &amp; Concept Explorer
              </h2>
              <p className="card-subtitle">Extracted from approved knowledge</p>
            </div>
          </div>
          <div className="card-body" style={{ display: "flex", flexDirection: "column", gap: 14 }}>
            <div style={{ display: "flex", flexWrap: "wrap", gap: 6 }}>
              <button
                className={`btn btn-sm ${selectedTopic === null ? "btn-primary" : "btn-secondary"}`}
                onClick={() => setSelectedTopic(null)}
              >
                All ({approvedDocs.length})
              </button>
              {allTopics.map((topic) => (
                <button
                  key={topic}
                  className={`btn btn-sm ${selectedTopic === topic ? "btn-primary" : "btn-secondary"}`}
                  onClick={() => setSelectedTopic(topic === selectedTopic ? null : topic)}
                >
                  {topic}
                </button>
              ))}
            </div>

            <div style={{ borderTop: "1px solid var(--border-hairline)", paddingTop: 12 }}>
              <div style={{ fontSize: 11.5, fontWeight: 600, color: "var(--text-muted)", marginBottom: 8 }}>
                Relevant Approved Documents ({topicFilteredDocs.length})
              </div>
              <div style={{ display: "flex", flexDirection: "column", gap: 7 }}>
                {topicFilteredDocs.map((doc) => (
                  <button
                    key={doc.id}
                    type="button"
                    onClick={() => onOpenDocument(doc.id)}
                    style={{
                      padding: "8px 10px",
                      borderRadius: 10,
                      background: "rgba(6, 13, 31, 0.72)",
                      border: "1px solid rgba(56, 189, 248, 0.2)",
                      color: "#f8fafc",
                      cursor: "pointer",
                      textAlign: "left",
                    }}
                  >
                    <div style={{ fontSize: 12.5, fontWeight: 600 }}>{doc.title}</div>
                    <div className="mono" style={{ fontSize: 11, color: "var(--accent-cyan)", marginTop: 2 }}>
                      {doc.fileFormat} · v{doc.currentVersion} · {doc.department}
                    </div>
                  </button>
                ))}
              </div>
            </div>
          </div>
        </div>

        {/* Center: Interactive Knowledge Graph + Q&A */}
        <div style={{ display: "flex", flexDirection: "column", gap: 16 }}>
          {/* Interactive Spatial Knowledge Graph */}
          <div className="card card-3d">
            <div className="card-header">
              <div>
                <h2 className="card-title" style={{ display: "flex", alignItems: "center", gap: 7 }}>
                  <Network size={15} color="var(--accent-cyan)" /> Interactive Knowledge Graph
                </h2>
                <p className="card-subtitle">
                  Approved documents connected to AI-extracted concepts
                </p>
              </div>
              <span className="badge badge-success mono">{approvedDocs.length} Verified Nodes</span>
            </div>
            <div className="card-body" style={{ padding: 12 }}>
              <svg
                viewBox="0 0 560 210"
                width="100%"
                height="200"
                role="img"
                aria-label="Interactive Knowledge Graph"
                style={{
                  background: "radial-gradient(circle at 50% 50%, rgba(37,99,235,0.16), rgba(4,8,20,0.85))",
                  borderRadius: 12,
                  border: "1px solid rgba(56,189,248,0.2)",
                }}
              >
                {/* Center Approved Hub */}
                <circle cx="280" cy="105" r="32" fill="rgba(34,211,238,0.18)" stroke="#22d3ee" strokeWidth="2" />
                <text x="280" y="102" textAnchor="middle" fill="#ffffff" fontSize="10" fontWeight="700">
                  APPROVED
                </text>
                <text x="280" y="115" textAnchor="middle" fill="#22d3ee" fontSize="9">
                  CORE
                </text>

                {/* Document & Topic Nodes */}
                {topicFilteredDocs.map((doc, idx) => {
                  const angle = (idx / Math.max(topicFilteredDocs.length, 1)) * Math.PI * 2 - Math.PI / 2;
                  const dx = 280 + Math.cos(angle) * 165;
                  const dy = 105 + Math.sin(angle) * 68;
                  return (
                    <g
                      key={doc.id}
                      style={{ cursor: "pointer" }}
                      onClick={() => onOpenDocument(doc.id)}
                    >
                      <line x1="280" y1="105" x2={dx} y2={dy} stroke="rgba(56,189,248,0.45)" strokeWidth="1.5" />
                      <circle cx={dx} cy={dy} r="18" fill="rgba(15,29,58,0.95)" stroke="#38bdf8" strokeWidth="1.8" />
                      <text x={dx} y={dy + 3} textAnchor="middle" fill="#f8fafc" fontSize="8.5" fontWeight="600">
                        {doc.fileFormat}
                      </text>
                      <text x={dx} y={dy + 30} textAnchor="middle" fill="#cbd5e1" fontSize="9.5">
                        {doc.title.slice(0, 24)}…
                      </text>
                    </g>
                  );
                })}
              </svg>
            </div>
          </div>

          {/* Conversational Q&A Explorer */}
          <div className="card card-3d" style={{ display: "flex", flexDirection: "column" }}>
            <div className="card-header">
              <div>
                <h2 className="card-title" style={{ display: "flex", alignItems: "center", gap: 7 }}>
                  <Sparkles size={15} color="var(--accent-cyan)" /> Knowledge Discovery Q&amp;A
                </h2>
              </div>
            </div>

            <div
              className="card-body"
              style={{
                display: "flex",
                flexDirection: "column",
                gap: 12,
                overflowY: "auto",
                maxHeight: 260,
              }}
            >
              {messages.map((msg) => (
                <div
                  key={msg.id}
                  style={{
                    alignSelf: msg.role === "user" ? "flex-end" : "flex-start",
                    maxWidth: "88%",
                    background: msg.role === "user" ? "var(--accent-primary)" : "rgba(6, 13, 31, 0.8)",
                    color: "#ffffff",
                    border: msg.role === "user" ? "none" : "1px solid var(--border-hairline)",
                    borderRadius: "var(--radius-md)",
                    padding: "10px 13px",
                    fontSize: 13,
                  }}
                >
                  {msg.content}
                </div>
              ))}
            </div>

            <div
              style={{
                padding: "12px 16px",
                borderTop: "1px solid var(--border-hairline)",
                background: "rgba(6, 13, 31, 0.65)",
                display: "flex",
                flexDirection: "column",
                gap: 8,
              }}
            >
              <div style={{ display: "flex", flexWrap: "wrap", gap: 6 }}>
                {SUGGESTED_PROMPTS.map((prompt) => (
                  <button
                    key={prompt}
                    className="btn btn-secondary btn-sm"
                    onClick={() => answerQuestion(prompt)}
                  >
                    {prompt}
                  </button>
                ))}
              </div>
              <form
                onSubmit={(e) => {
                  e.preventDefault();
                  answerQuestion(input);
                }}
                style={{ display: "flex", gap: 8 }}
              >
                <input
                  className="input"
                  placeholder="Ask a question across approved enterprise documents..."
                  value={input}
                  onChange={(e) => setInput(e.target.value)}
                />
                <button type="submit" className="btn btn-primary">
                  <Send size={14} /> Ask
                </button>
              </form>
            </div>
          </div>
        </div>

        {/* Right: Source & Page Citation Inspector */}
        <div className="card card-3d" style={{ display: "flex", flexDirection: "column" }}>
          <div className="card-header">
            <div>
              <h2 className="card-title">Source Citations</h2>
              <p className="card-subtitle">Verified page &amp; sheet references</p>
            </div>
          </div>
          <div className="card-body" style={{ display: "flex", flexDirection: "column", gap: 10 }}>
            {latestCitations.map((cit, idx) => (
              <button
                key={idx}
                type="button"
                onClick={() => onOpenDocument(cit.documentId)}
                style={{
                  display: "flex",
                  flexDirection: "column",
                  gap: 6,
                  textAlign: "left",
                  padding: "10px 12px",
                  borderRadius: 10,
                  border: "1px solid var(--border-strong)",
                  background: "rgba(10, 20, 48, 0.92)",
                  cursor: "pointer",
                }}
              >
                <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between", gap: 6, width: "100%" }}>
                  <span style={{ display: "flex", alignItems: "center", gap: 6, fontWeight: 600, fontSize: 12.5, color: "#f8fafc" }}>
                    <BookOpen size={14} color="var(--accent-cyan)" />
                    {cit.documentTitle}
                  </span>
                  <span className="badge badge-info mono">{cit.pageLabel}</span>
                </div>
                <div style={{ fontSize: 12, color: "var(--text-muted)", lineHeight: 1.45 }}>
                  “{cit.excerpt}…”
                </div>
              </button>
            ))}
          </div>
        </div>
      </div>
    </div>
  );
}
