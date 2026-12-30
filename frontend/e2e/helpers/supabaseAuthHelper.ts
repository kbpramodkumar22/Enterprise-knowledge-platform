import { execFileSync } from "node:child_process";
import path from "node:path";

export interface ProvisionedTestUsers {
  uploaderId: string;
  uploaderEmail: string;
  uploaderToken: string;
  reviewerId: string;
  reviewerEmail: string;
  reviewerToken: string;
}

const REPO_ROOT = path.resolve(process.cwd(), "..");
const VENV_PYTHON = path.join(REPO_ROOT, ".venv", "Scripts", "python.exe");

export function provisionTempAuthUsers(): ProvisionedTestUsers {
  const script = `
import json, secrets
from uuid import uuid4
from app.core.supabase_client import get_supabase_client

admin = get_supabase_client()
tag = uuid4().hex[:10]
u_email = f"pw-uploader-{tag}@example.com"
r_email = f"pw-reviewer-{tag}@example.com"
u_pwd = secrets.token_urlsafe(24)
r_pwd = secrets.token_urlsafe(24)

u_res = admin.auth.admin.create_user({"email": u_email, "password": u_pwd, "email_confirm": True, "app_metadata": {"role": "uploader"}})
r_res = admin.auth.admin.create_user({"email": r_email, "password": r_pwd, "email_confirm": True, "app_metadata": {"role": "reviewer"}})

u_tok = get_supabase_client().auth.sign_in_with_password({"email": u_email, "password": u_pwd}).session.access_token
r_tok = get_supabase_client().auth.sign_in_with_password({"email": r_email, "password": r_pwd}).session.access_token

print(json.dumps({
    "uploaderId": str(u_res.user.id),
    "uploaderEmail": u_email,
    "uploaderToken": u_tok,
    "reviewerId": str(r_res.user.id),
    "reviewerEmail": r_email,
    "reviewerToken": r_tok,
}))
`;
  const stdout = execFileSync(VENV_PYTHON, ["-c", script], {
    cwd: REPO_ROOT,
    encoding: "utf-8",
  });
  return JSON.parse(stdout.trim()) as ProvisionedTestUsers;
}

export function cleanupTempAuthUsersAndFiles(
  userIds: string[],
  storedFilenames: string[]
): void {
  const script = `
import json, sys
from pathlib import Path
from app.core.supabase_client import get_supabase_client
from app.main import UPLOAD_DIR
from app.repositories.supabase_storage_repository import SupabaseStorageRepository

payload = json.loads(sys.argv[1])
admin = get_supabase_client()
srepo = SupabaseStorageRepository(admin)

for fn in payload["files"]:
    (UPLOAD_DIR / fn).unlink(missing_ok=True)
    try:
        srepo.delete_object("documents", f"uploads/{fn}")
    except Exception:
        pass

for uid in payload["users"]:
    try:
        admin.auth.admin.delete_user(uid)
    except Exception:
        pass
`;
  execFileSync(
    VENV_PYTHON,
    ["-c", script, JSON.stringify({ users: userIds, files: storedFilenames })],
    { cwd: REPO_ROOT, encoding: "utf-8" }
  );
}

export function buildSyntheticPdfBuffer(marker: string): Buffer {
  const script = `
import sys, pymupdf
doc = pymupdf.open()
p = doc.new_page()
p.insert_text((72, 72), f"Playwright E2E Test Document {sys.argv[1]}")
sys.stdout.buffer.write(doc.tobytes())
doc.close()
`;
  return execFileSync(VENV_PYTHON, ["-c", script, marker], {
    cwd: REPO_ROOT,
  });
}

export function findDocumentIdByStoredFilename(storedFilename: string): string {
  const script = `
import sys
from app.core.supabase_client import get_supabase_client
c = get_supabase_client()
res = c.table("document_versions").select("document_id").eq("stored_filename", sys.argv[1]).limit(1).execute()
print(res.data[0]["document_id"] if res.data else "")
`;
  return execFileSync(VENV_PYTHON, ["-c", script, storedFilename], {
    cwd: REPO_ROOT,
    encoding: "utf-8",
  }).trim();
}
