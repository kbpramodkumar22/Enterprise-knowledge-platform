import type { EnterpriseDocument, NavTab, UserPersona } from "../types/platform";

export function canUserAccessDocument(
  doc: EnterpriseDocument,
  user: UserPersona
): boolean {
  if (doc.reviewStatus === "approved") {
    return true;
  }
  if (user.role === "viewer") {
    return false;
  }
  const isOwner = doc.uploaderId === user.id || doc.ownerName === user.name;
  if (user.role === "approver") {
    return (
      isOwner ||
      doc.reviewStatus === "in_review" ||
      doc.reviewStatus === "rejected"
    );
  }
  return isOwner;
}

export function filterDocumentsForRole(
  documents: EnterpriseDocument[],
  user: UserPersona
): EnterpriseDocument[] {
  return documents.filter((doc) => canUserAccessDocument(doc, user));
}

export function getAllowedTabsForRole(role: UserPersona["role"]): NavTab[] {
  if (role === "approver") {
    return ["dashboard", "approvals", "documents", "assistant", "audit", "settings"];
  }
  if (role === "viewer") {
    return ["dashboard", "documents", "assistant", "settings"];
  }
  return ["dashboard", "documents", "upload", "assistant", "audit", "settings"];
}

export function getWorkspaceLabel(role: UserPersona["role"]): string {
  if (role === "approver") return "Approver Workspace";
  if (role === "viewer") return "Viewer Workspace";
  return "Contributor Workspace";
}
