import { expect, test } from "@playwright/test";
import {
  buildSyntheticPdfBuffer,
  cleanupTempAuthUsersAndFiles,
  findDocumentIdByStoredFilename,
  provisionTempAuthUsers,
  type ProvisionedTestUsers,
} from "./helpers/supabaseAuthHelper";

test.describe("Live Vite Proxy -> FastAPI -> Supabase Auth & Governance API", () => {
  let users: ProvisionedTestUsers;
  const createdFiles: string[] = [];

  test.beforeAll(() => {
    users = provisionTempAuthUsers();
  });

  test.afterAll(() => {
    if (users) {
      cleanupTempAuthUsersAndFiles(
        [users.uploaderId, users.reviewerId],
        createdFiles
      );
    }
  });

  test("enforces real JWT auth, upload, 409 duplicate, 403 self-approval block, 422 reject validation, and 200 approval", async ({
    request,
  }) => {
    test.setTimeout(60_000);
    // 1. Health check via Vite proxy
    const healthRes = await request.get("/api/health");
    expect(healthRes.status()).toBe(200);
    expect(await healthRes.json()).toEqual({
      status: "healthy",
      application: "Enterprise AI Knowledge Platform",
    });

    // 2. Unauthenticated requests rejected (401)
    const unauthApproved = await request.get("/api/documents/approved");
    expect(unauthApproved.status()).toBe(401);

    const pdfBytes = buildSyntheticPdfBuffer(`pw-${Date.now()}`);

    const unauthUpload = await request.post("/api/documents/upload", {
      multipart: {
        file: {
          name: "unauth.pdf",
          mimeType: "application/pdf",
          buffer: pdfBytes,
        },
      },
    });
    expect(unauthUpload.status()).toBe(401);

    // 3. Authenticated upload as Uploader -> 200
    const uploadRes = await request.post("/api/documents/upload", {
      headers: { Authorization: `Bearer ${users.uploaderToken}` },
      multipart: {
        file: {
          name: "playwright-e2e.pdf",
          mimeType: "application/pdf",
          buffer: pdfBytes,
        },
      },
    });
    expect(uploadRes.status()).toBe(200);
    const uploadBody = await uploadRes.json();
    createdFiles.push(uploadBody.stored_filename);

    const docId = findDocumentIdByStoredFilename(uploadBody.stored_filename);
    expect(docId).toBeTruthy();

    // 4. Duplicate upload of identical PDF -> 409 Conflict
    const dupRes = await request.post("/api/documents/upload", {
      headers: { Authorization: `Bearer ${users.uploaderToken}` },
      multipart: {
        file: {
          name: "playwright-e2e-dup.pdf",
          mimeType: "application/pdf",
          buffer: pdfBytes,
        },
      },
    });
    expect(dupRes.status()).toBe(409);
    const dupBody = await dupRes.json();
    expect(dupBody.detail.existing_document_id).toBe(docId);

    // 5. Metadata endpoint returns 404 before enrichment (confirms real DB check)
    const preMetaRes = await request.get(`/api/documents/${docId}/metadata`, {
      headers: { Authorization: `Bearer ${users.uploaderToken}` },
    });
    expect(preMetaRes.status()).toBe(404);

    // 6. Submit for review -> 200
    const submitRes = await request.post(`/api/documents/${docId}/submit-review`, {
      headers: { Authorization: `Bearer ${users.uploaderToken}` },
      data: { notes: "Playwright E2E review submission" },
    });
    expect(submitRes.status()).toBe(200);
    expect((await submitRes.json()).review_status).toBe("in_review");

    // 7. Uploader attempting self-approval -> 403 Forbidden
    const selfApproveRes = await request.post(`/api/documents/${docId}/approve`, {
      headers: { Authorization: `Bearer ${users.uploaderToken}` },
      data: { review_notes: "Self approve attempt" },
    });
    expect(selfApproveRes.status()).toBe(403);

    // 8. Reviewer rejecting with empty comments -> 422
    const emptyRejectRes = await request.post(`/api/documents/${docId}/reject`, {
      headers: { Authorization: `Bearer ${users.reviewerToken}` },
      data: { review_notes: "   " },
    });
    expect(emptyRejectRes.status()).toBe(422);

    // 9. Distinct authorized reviewer approves -> 200
    const approveRes = await request.post(`/api/documents/${docId}/approve`, {
      headers: { Authorization: `Bearer ${users.reviewerToken}` },
      data: { review_notes: "Approved in Playwright E2E" },
    });
    expect(approveRes.status()).toBe(200);
    const approveBody = await approveRes.json();
    expect(approveBody.review_status).toBe("approved");
    expect(approveBody.is_approved_knowledge).toBe(true);
    expect(approveBody.reviewed_by).toBe(users.reviewerId);
    expect(approveBody.uploader_id).toBe(users.uploaderId);

    // 10. Approved list includes document
    const approvedListRes = await request.get("/api/documents/approved", {
      headers: { Authorization: `Bearer ${users.uploaderToken}` },
    });
    expect(approvedListRes.status()).toBe(200);
    const approvedIds = (await approvedListRes.json()).documents.map(
      (d: { document_id: string }) => d.document_id
    );
    expect(approvedIds).toContain(docId);
  });
});
