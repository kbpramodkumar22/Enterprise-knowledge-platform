import { expect, test } from "@playwright/test";
import { AppShellPage } from "./pages/AppShellPage";

test.describe("Enterprise AI Knowledge Platform — Full 3D Spatial & Role-Based UX", () => {
  test("verifies 3D Command Centre, Contributor/Approver/Viewer RBAC, and Knowledge Discovery Workspace", async ({
    page,
  }) => {
    const shell = new AppShellPage(page);
    await shell.goto();

    // 1. Full-screen 3D AI Knowledge Universe Home + PK Branding
    await expect(page.locator(".topbar-title")).toHaveText("AI Knowledge Universe");
    await expect(page.getByLabel("PK Monogram").first()).toBeVisible();
    await expect(page.getByText(/PRAMOD KUMAR/i).first()).toBeVisible();
    await expect(page.getByTestId("knowledge-universe-prototype")).toBeVisible();
    await expect(page.locator(".kpi-grid .card")).toHaveCount(4);

    // 2. Viewer Workspace: strictly approved knowledge ONLY + no Upload/Approvals/Audit tabs
    await shell.selectPersona("Aria Chen");
    await expect(page.getByText(/VIEWER WORKSPACE/i)).toBeVisible();
    await expect(page.getByText(/Viewer Knowledge Scope/i)).toBeVisible();
    const dock = page.locator("nav.spatial-dock");
    await expect(dock.getByRole("button", { name: /Upload/i })).toHaveCount(0);
    await expect(dock.getByRole("button", { name: /Approvals/i })).toHaveCount(0);
    await expect(dock.getByRole("button", { name: /Audit Logs/i })).toHaveCount(0);
    await dock.getByRole("button", { name: /Approved Library/i }).click();
    await expect(page.getByText(/Viewer Access Scope/i)).toBeVisible();
    await expect(page.getByText("Legacy Scanned Commissioning Certificate")).toHaveCount(0);

    // 3. Contributor Workspace: no Approvals tab, sees own rejected doc + approved docs
    await shell.selectPersona("Elena Rostova");
    await expect(page.getByText(/CONTRIBUTOR WORKSPACE/i)).toBeVisible();
    await expect(dock.getByRole("button", { name: /Approvals/i })).toHaveCount(0);
    await expect(dock.getByRole("button", { name: /Upload/i })).toBeVisible();
    await page.getByText("Legacy Scanned Commissioning Certificate").click();
    await expect(page.getByText(/Rejected by Reviewer/i)).toBeVisible();
    await expect(
      page.getByRole("button", { name: /Resubmit Corrected Document/i })
    ).toBeVisible();
    await page.getByRole("button", { name: "Back" }).click();

    // 4. Document Upload (validation error + duplicate detection + successful upload)
    await shell.navigateTo("Upload");
    const fileInput = page.locator('input[type="file"]');

    await fileInput.setInputFiles({
      name: "invalid-notes.txt",
      mimeType: "text/plain",
      buffer: Buffer.from("not supported"),
    });
    await expect(page.getByText(/Unsupported file format/i)).toBeVisible();

    await fileInput.setInputFiles({
      name: "IEC-61850-Substation-Protection-v2.pdf",
      mimeType: "application/pdf",
      buffer: Buffer.from("%PDF-1.4 duplicate"),
    });
    await expect(page.getByText(/HTTP 409 Conflict/i)).toBeVisible();

    await fileInput.setInputFiles({
      name: "Grid-Protection-New-Spec.pdf",
      mimeType: "application/pdf",
      buffer: Buffer.from("%PDF-1.4 valid new document"),
    });
    await expect(page.getByText(/Uploaded, extracted, and AI-enriched/i)).toBeVisible({
      timeout: 5000,
    });

    // 5. Approver Workspace: no Upload tab, has Approvals queue + rejection validation
    await shell.selectPersona("Marcus Vance");
    await expect(page.getByText(/APPROVER WORKSPACE/i)).toBeVisible();
    await expect(dock.getByRole("button", { name: /Upload/i })).toHaveCount(0);
    await shell.navigateTo("Approvals");
    await expect(page.locator(".topbar-title")).toHaveText("Governance Centre");
    const rejectBtn = page.locator("button:has-text('Reject'):not([disabled])").first();
    await rejectBtn.click();
    await expect(page.getByText(/Rejection requires non-empty review comments/i)).toBeVisible();

    // 6. Knowledge Discovery Workspace (3D Knowledge Graph + Topics + Citations + Demo banner)
    await shell.navigateTo("Knowledge Assistant");
    await expect(page.locator(".topbar-title")).toHaveText("Knowledge Assistant");
    await expect(
      page.getByText(/Demo \/ Mock Q&A Mode \(RAG Not Yet Implemented\)/i)
    ).toBeVisible();
    await expect(page.getByLabel("Interactive Knowledge Graph")).toBeVisible();
    await expect(page.getByText("Topic & Concept Explorer")).toBeVisible();
    await page.getByRole("button", { name: /^What is the GOOSE messaging latency/i }).click();
    await expect(page.getByText("Source Citations").first()).toBeVisible();

    // 7. Audit Logs & Settings
    await shell.navigateTo("Audit Logs");
    await expect(page.locator(".topbar-title")).toHaveText("Audit History");
    await expect(page.locator("tbody tr").first()).toBeVisible();

    await shell.navigateTo("Settings");
    await expect(page.locator(".topbar-title")).toHaveText("Settings");
    await page.getByRole("button", { name: /Check FastAPI Health/i }).click();
    await expect(
      page.getByText(/Connected \(healthy — Enterprise AI Knowledge Platform\)/i)
    ).toBeVisible();

    // 8. Return Home & verify responsive viewport
    await page.setViewportSize({ width: 900, height: 800 });
    await shell.navigateTo("Home");
    await expect(page.getByTestId("knowledge-universe-prototype")).toBeVisible();
  });
});
