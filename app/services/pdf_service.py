from pathlib import Path
import pymupdf


def extract_pdf_text(file_path: str) -> dict:

    pdf_path = Path(file_path)

    if not pdf_path.exists():
        raise FileNotFoundError(f"PDF not found: {pdf_path}")

    if pdf_path.suffix.lower() != ".pdf":
        raise ValueError("Only PDF files are supported.")

    extracted_pages = []
    empty_pages = []

    with pymupdf.open(pdf_path) as document:

        metadata = document.metadata

        for page_number, page in enumerate(document, start=1):

            page_text = page.get_text("text").strip()

            if not page_text:
                empty_pages.append(page_number)

            extracted_pages.append({
                "page_number": page_number,
                "text": page_text,
                "character_count": len(page_text)
            })

    full_text = "\n\n".join(
        page["text"] for page in extracted_pages
    )

    total_pages = len(extracted_pages)
    pages_with_text = total_pages - len(empty_pages)

    quality_percentage = (
        round((pages_with_text / total_pages) * 100, 2)
        if total_pages > 0 else 0
    )

    return {
        "filename": pdf_path.name,
        "metadata": metadata,
        "total_pages": total_pages,
        "pages_with_text": pages_with_text,
        "empty_pages": empty_pages,
        "total_characters": len(full_text),
        "text_found": bool(full_text.strip()),
        "extraction_quality_percentage": quality_percentage,
        "pages": extracted_pages
    }
