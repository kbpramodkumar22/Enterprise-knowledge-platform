from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4

from fastapi import Depends, FastAPI, File, HTTPException, UploadFile

from app.api.enrichment_routes import router as enrichment_router
from app.api.review_routes import router as review_router
from app.core.auth import AuthenticatedUser, get_current_user, require_contributor
from app.services.document_lifecycle_service import DuplicateDocumentError
from app.services.extraction_service import (
    SUPPORTED_EXTRACTION_EXTENSIONS,
    extract_document_content,
)
from app.services.supabase_sync_service import (
    try_fetch_from_supabase_storage,
    try_persist_upload_to_supabase,
)
from app.schemas.document_metadata import DocumentMetadata


app = FastAPI(
    title="Enterprise AI Knowledge Platform",
    description="AI-powered enterprise knowledge management system",
    version="0.1.0"
)

app.include_router(review_router)
app.include_router(enrichment_router)

# Document storage location
UPLOAD_DIR = Path(__file__).resolve().parent.parent / "storage" / "uploads"
UPLOAD_DIR.mkdir(parents=True, exist_ok=True)

# Upload restrictions
ALLOWED_EXTENSIONS = {".pdf", ".docx", ".xlsx", ".pptx"}
MAX_FILE_SIZE = 10 * 1024 * 1024


@app.get("/")
async def root():
    return {
        "message": "Welcome to Enterprise AI Knowledge Platform",
        "status": "running"
    }


@app.get("/health")
async def health_check():
    return {
        "status": "healthy",
        "application": "Enterprise AI Knowledge Platform"
    }


@app.get("/auth/me")
async def get_authenticated_profile(
    current_user: AuthenticatedUser = Depends(get_current_user),
):
    """Return the verified user identity and backend-enforced product role."""
    return {
        "user_id": str(current_user.user_id),
        "email": current_user.email,
        "raw_role": current_user.role,
        "product_role": current_user.product_role,
        "can_contribute": current_user.can_contribute,
        "can_approve": current_user.is_reviewer,
        "is_viewer": current_user.is_viewer,
    }


@app.post("/documents/upload")
async def upload_document(
    file: UploadFile = File(...),
    current_user: AuthenticatedUser = Depends(require_contributor),
):

    extension = Path(file.filename or "").suffix.lower()

    if extension not in ALLOWED_EXTENSIONS:
        raise HTTPException(
            status_code=400,
            detail="Unsupported file format"
        )

    stored_name = f"{uuid4().hex}{extension}"
    destination = UPLOAD_DIR / stored_name

    total_size = 0

    try:
        with destination.open("wb") as output_file:
            while True:
                chunk = await file.read(1024 * 1024)

                if not chunk:
                    break

                total_size += len(chunk)

                if total_size > MAX_FILE_SIZE:
                    raise HTTPException(
                        status_code=413,
                        detail="File exceeds the 10 MB upload limit"
                    )

                output_file.write(chunk)

    except Exception:
        destination.unlink(missing_ok=True)
        raise

    finally:
        await file.close()

    try:
        try_persist_upload_to_supabase(
            local_file_path=destination,
            original_filename=file.filename or stored_name,
            stored_filename=stored_name,
            file_format=extension[1:].upper(),
            mime_type=file.content_type,
            size_bytes=total_size,
            uploader_id=current_user.user_id,
            uploader_email=current_user.email,
        )
    except DuplicateDocumentError as dup_err:
        destination.unlink(missing_ok=True)
        raise HTTPException(
            status_code=409,
            detail={
                "message": "Duplicate document detected",
                "existing_document_id": str(dup_err.existing_version.document_id),
                "existing_version_id": str(dup_err.existing_version.id),
                "existing_version_number": dup_err.existing_version.version_number,
                "sha256_checksum": dup_err.existing_version.sha256_checksum,
            },
        )

    return {
        "status": "uploaded",
        "original_filename": file.filename,
        "stored_filename": stored_name,
        "size_bytes": total_size
    }


# Multi-format document extraction endpoint
@app.get("/documents/{filename}/extract")
async def extract_document(filename: str):

    # Prevent directory traversal
    if Path(filename).name != filename:
        raise HTTPException(
            status_code=400,
            detail="Invalid filename"
        )

    extension = Path(filename).suffix.lower()

    if extension not in SUPPORTED_EXTRACTION_EXTENSIONS:
        raise HTTPException(
            status_code=400,
            detail="Unsupported file format for extraction"
        )

    file_path = UPLOAD_DIR / filename
    file_extension = extension[1:].upper()

    if file_path.is_file():
        try:
            result = extract_document_content(file_path)
        except Exception as error:
            raise HTTPException(
                status_code=422,
                detail=f"{file_extension} extraction failed: {str(error)}"
            )
    else:
        with TemporaryDirectory() as tmp_dir:
            temp_path = Path(tmp_dir) / filename
            if not try_fetch_from_supabase_storage(filename, temp_path):
                raise HTTPException(
                    status_code=404,
                    detail="Document not found"
                )
            try:
                result = extract_document_content(temp_path)
            except Exception as error:
                raise HTTPException(
                    status_code=422,
                    detail=f"{file_extension} extraction failed: {str(error)}"
                )

    # Build document metadata
    metadata_obj = DocumentMetadata(
        file_format=file_extension,
        page_count=result.get("total_pages")
    )

    # Return combined response
    return {
        "document_metadata": metadata_obj.model_dump(mode="json"),
        "extraction": result
    }
